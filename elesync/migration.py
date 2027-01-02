"""Offline, forward-only conversion. The verified backup becomes the restart journal."""

import base64
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from . import crypto, recovery, templates
from .file_lock import exclusive_file_lock
from .store import _LEGACY_JOURNALS, _WRITER_FENCE, MemoryStore
from .vault_security import LEASE_FILE
from .web_auth import UserManager

PENDING = ".migration-pending"
BACKUP = ".migration-backup"
LOCK = ".project-write.lock"
MANIFEST = "inventory.enc"
# The vault-use lease database only records which local processes have the vault
# open. It holds no vault data and is recreated on demand, so it is neither
# migrated nor allowed to block the upgrade.
TRANSIENT = {LEASE_FILE, *(LEASE_FILE + suffix for suffix in ("-journal", "-wal", "-shm"))}
WARNING = (
    "Encryption required. Close other EleSync processes and pause sync. "
    "EleSync will verify an encrypted backup before replacing plaintext. "
    "Sessions, tokens, logs and managed backups will be retired into the encrypted "
    ".migration-backup folder. Reconnect your clients after upgrading. "
    "Store the recovery key separately. External exports stay unchanged."
)


def _sync(directory):
    if os.name == "posix":
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _write(path, data, staging=None):
    with tempfile.NamedTemporaryFile(dir=staging or path.parent, delete=False) as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)
    _sync(path.parent)


def _regular(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Migration requires regular files without links.")


ROOT_FILES = {
    "projects.json",
    "meta.json",
    "index.db",
    "index.db-wal",
    "index.db-shm",
    "index.db-journal",
    "audit.jsonl",
    ".gitignore",
    ".oauth.lock",
    ".oauth.json",
    "api_keys.json",
}
DIRECTORIES = {"notes", ".web_auth", ".obsidian", "backups", "templates"}


def _allowed(name):
    parts = Path(name).parts
    if len(parts) == 1:
        return name in ROOT_FILES
    if len(parts) != 2 or parts[0] not in DIRECTORIES:
        return False
    return (parts[0] != "notes" or parts[1].endswith(".md")) and (
        parts[0] != "templates" or parts[1].endswith(".json")
    )


def _source(root, installed=()):
    # Never recursively delete a user-selected folder. Reject mixed or unknown layouts.
    for p in root.iterdir():
        if p.is_symlink():
            raise ValueError("Move links outside the vault before migration.")
        if p.name in _LEGACY_JOURNALS and p.is_file() and p.read_bytes() == _WRITER_FENCE:
            continue
        if p.name == LOCK and p.stat().st_size > 1:
            raise ValueError("Invalid vault lock file.")
        if p.name in (LOCK, PENDING) or p.name in installed or p.name in TRANSIENT:
            continue
        if p.name in DIRECTORIES and p.is_dir():
            for child in p.iterdir():
                _regular(child)
                name = child.relative_to(root).as_posix()
                if name in installed:
                    continue
                if not _allowed(name):
                    raise ValueError("Resolve unexpected note or template files before migration.")
                yield child
        elif p.name in ROOT_FILES:
            _regular(p)
            yield p
        else:
            raise ValueError(
                "Unsupported vault contents. Preserve extra files separately and resolve pending writes before upgrading."
            )


def _unlock(folder, password):
    meta = crypto.read_meta(folder)
    if not meta:
        raise ValueError("Missing backup metadata.")
    key = recovery.unwrap(
        meta,
        crypto.derive_key(
            password, base64.b64decode(meta["salt"]), meta["opslimit"], meta["memlimit"]
        ),
    )
    crypto.check_owner_key(folder, key)
    return key


def _target(name):
    if name.startswith("notes/") or name == "projects.json":
        return name + ".enc"
    return "legacy/" + hashlib.sha256(name.encode()).hexdigest() + ".enc"


def _prepare(root, stage, password, username, confirm, previous):
    from .first_run import initialize

    if len(password.strip()) < 12:
        raise ValueError("Use a password of at least 12 characters.")
    files = list(_source(root))
    if not (root / "index.db").is_file() and not any((root / "notes").glob("*.md")):
        raise ValueError("No recognizable plaintext vault.")
    if not (root / "notes").is_dir():
        raise ValueError("Missing notes directory. Restore the original vault first.")
    if (root / ".web_auth" / "web_users.json").exists():
        users = UserManager(root / ".web_auth")
        if (
            not username
            or not users.authenticate(username, previous if previous is not None else password)
            or not users.is_admin(username)
        ):
            raise PermissionError("Use the existing dashboard administrator credentials.")
    if username is not None:
        if not confirm:
            raise ValueError("Confirm the offline recovery key first.")
        key = initialize(stage, username, password, password, confirm_key=confirm)
    else:
        stage.mkdir(mode=0o700)
        (stage / "notes").mkdir()
        salt = crypto.new_salt()
        ops, mem = crypto.default_limits()
        key = crypto.derive_key(password, salt, ops, mem)
        crypto.write_meta(stage, salt, ops, mem)
    (stage / "legacy").mkdir()
    inventory = {}
    for path in files:
        name = path.relative_to(root).as_posix()
        data = path.read_bytes()
        inventory[name] = hashlib.sha256(data).hexdigest()
        _write(stage / _target(name), crypto.encrypt(key, data))
    for template in templates.user_defined(root).values():
        templates.save(stage, template, key=key)
    _write(stage / MANIFEST, crypto.encrypt(key, json.dumps(inventory).encode()))
    for directory in stage.iterdir():
        if directory.is_dir():
            _sync(directory)
    _sync(stage)
    return inventory


def _check_index(root, restored):
    """Refuse to retire a database containing material absent from durable files."""
    index = root / "index.db"
    if not index.is_file() or not index.stat().st_size:
        return
    for suffix in ("-wal", "-journal"):
        sidecar = root / ("index.db" + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise ValueError(
                "Unsettled database. Close the previous version cleanly before upgrading."
            )
    # Read-only immutable mode avoids creating journals, shared memory or new sidecars.
    with closing(
        sqlite3.connect(index.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, columns in (
            ("memories", "id,content"),
            ("projects", "id"),
            ("project_documents", "id"),
            ("project_memories", "project_id,memory_id"),
        ):
            if table not in tables:
                continue
            query = f"SELECT {columns} FROM {table}"
            records = {tuple(row) for row in restored.db.execute(query)}
            if any(row not in records for row in db.execute(query)):
                raise ValueError(
                    "The index contains data missing from the restored vault. Repair the source before migration."
                )


def _verify(folder, password, source=None):
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("Unsafe link in migration backup.")
        if not path.is_dir():
            _regular(path)
    key = _unlock(folder, password)
    inventory = json.loads(crypto.decrypt(key, (folder / MANIFEST).read_bytes()))
    for name, digest in inventory.items():
        path = Path(name)
        if (
            not _allowed(name)
            or path.anchor
            or ".." in path.parts
            or path.as_posix() != name
            or "\\" in name
        ):
            raise ValueError("Invalid archive path.")
        saved = folder / _target(name)
        _regular(saved)
        data = crypto.decrypt(key, saved.read_bytes())
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Backup verification failed.")
    if len(templates.user_defined(folder, key=key)) != sum(
        n.startswith("templates/") for n in inventory
    ):
        raise ValueError("Incomplete encrypted templates.")
    # Exercise restore on a copy. Opening a store can upgrade older manifests.
    with tempfile.TemporaryDirectory(dir=folder.parent.parent, prefix=".restore-") as work:
        clone = Path(work) / "vault"
        shutil.copytree(folder, clone)
        with MemoryStore(clone, key=key) as restored:
            if restored.recovery_required or restored.count() != sum(
                n.startswith("notes/") for n in inventory
            ):
                raise ValueError("Backup failed to restore all notes and projects.")
            if source is not None:
                _check_index(source, restored)
            if "projects.json" not in inventory:
                if not (folder / "projects.json.enc").exists():
                    _write(folder / "projects.json.enc", (clone / "projects.json.enc").read_bytes())
            elif (
                json.loads(crypto.decrypt(key, (folder / "projects.json.enc").read_bytes()))
                != restored.project_snapshot()
            ):
                raise ValueError(
                    "Project manifest would change during restore. Resolve project recovery first."
                )
    return key, inventory


def _finish(root, pending, key, inventory):
    # Verify every surviving source before deleting any. A restart can encounter
    # already-published ciphertext and a subset of the original plaintext.
    remaining = []
    outputs = ["projects.json.enc"]
    if (pending / ".owner-vault").exists():
        outputs.append(".owner-vault")
    outputs.extend(_target(n) for n in inventory if n.startswith("notes/"))
    outputs.extend(
        p.relative_to(pending).as_posix() for p in (pending / "templates").glob("*.json.enc")
    )
    outputs.append(crypto.META_FILE)
    if any(p.relative_to(root).as_posix() not in inventory for p in _source(root, outputs)):
        raise ValueError("Additional source files appeared. Stop writers and review the backup.")
    for name, digest in inventory.items():
        original = root / name
        if original.exists():
            _regular(original)
            if hashlib.sha256(original.read_bytes()).hexdigest() != digest:
                raise ValueError(
                    "Vault changed during migration. Preserve the backup and stop other writers."
                )
            remaining.append(original)
    for name in outputs:
        src = pending / name
        dst = root / name
        _regular(src)
        if dst.exists():
            _regular(dst)
            if dst.read_bytes() != src.read_bytes():
                raise ValueError("Conflicting encrypted files. No overwrite attempted.")
        else:
            _write(dst, src.read_bytes(), pending)
        if dst.read_bytes() != src.read_bytes():
            raise ValueError("Cannot verify installed ciphertext.")
    for original in remaining:
        _regular(original)
        if (
            hashlib.sha256(original.read_bytes()).hexdigest()
            != inventory[original.relative_to(root).as_posix()]
        ):
            raise ValueError("Source changed during cleanup.")
        original.unlink()
        _sync(original.parent)
    if (
        any((root / "notes").glob("*.md"))
        or any(root.glob("index.db*"))
        or (root / "projects.json").exists()
    ):
        raise ValueError("Plaintext cleanup incomplete.")
    if any(_source(root, outputs)):
        raise ValueError("Plaintext cleanup incomplete.")
    crypto.check_owner_key(root, key)
    pending.rename(root / BACKUP)
    _sync(root)
    return key


def migrate(root, password, username=None, confirm=None, previous=None):
    root = Path(root)
    pending = root / PENDING
    if root.is_symlink() or not root.is_dir() or (root / LOCK).is_symlink():
        raise ValueError("Use a local vault directory without links.")
    if (root / LOCK).exists():
        _regular(root / LOCK)
    with exclusive_file_lock(root / LOCK):
        if (root / BACKUP).exists() or pending.is_symlink():
            raise ValueError("Existing migration backup or unsafe path. Refusing to overwrite.")
        if not pending.exists():
            with tempfile.TemporaryDirectory(dir=root.parent, prefix=".elesync-upgrade-") as tmp:
                stage = Path(tmp) / "backup"
                expected = _prepare(root, stage, password, username, confirm, previous)
                key, inventory = _verify(stage, password, root)
                if inventory != expected or {
                    p.relative_to(root).as_posix() for p in _source(root)
                } != set(expected):
                    raise ValueError("Source inventory changed.")
                stage.rename(pending)
                _sync(root)
        else:
            key, inventory = _verify(pending, password)
        for directory in {root, *(root / Path(n).parent for n in inventory)}:
            if directory.is_symlink() or not directory.is_dir():
                raise ValueError("Source directory changed.")
        return _finish(root, pending, key, inventory)
