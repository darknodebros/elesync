"""Local vault maintenance. Use the existing vault and portable archive formats."""

from __future__ import annotations

import base64
import contextlib
import hmac
import os
import shutil
import sqlite3
from pathlib import Path

from . import crypto

LEASE_FILE = ".vault-use.db"


class MaintenanceError(ValueError):
    """Safe message for the local administrator."""


def lease(root: Path) -> sqlite3.Connection:
    # A SQLite read transaction is a shared lifetime lease, including on Windows.
    # No vault data is stored in this database.
    conn = sqlite3.connect(root / LEASE_FILE, timeout=0, check_same_thread=False)
    try:
        conn.execute("BEGIN")
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        if (root / ".vault-transition").exists():
            raise MaintenanceError("Interrupted vault change. Follow the vault recovery guide.")
        return conn
    except BaseException:
        conn.close()
        raise


@contextlib.contextmanager
def exclusive(store):
    # The project lock serializes simultaneous upgrade attempts.
    with store.project_write_lock(), store._lock:
        guard = store._use_lease
        guard.rollback()
        try:
            try:
                guard.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError:
                raise MaintenanceError("Close other EleSync windows and MCP servers first.")
            yield
        finally:
            guard.rollback()
            if not store._closed_for_security:
                guard.execute("BEGIN")
                guard.execute("SELECT count(*) FROM sqlite_master").fetchone()


def _write(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def _check_current(store, phrase):
    meta = crypto.read_meta(store.vault_dir)
    if not meta or not phrase:
        raise MaintenanceError("Enter the current vault passphrase.")
    salt = meta["salt"]
    key = crypto.derive_key(
        phrase,
        bytes.fromhex(salt) if len(salt) == 64 else base64.b64decode(salt),
        meta["opslimit"],
        meta["memlimit"],
    )
    if not hmac.compare_digest(key, store.key):
        raise MaintenanceError("Incorrect vault passphrase.")


def _publish(root, staged, old, names):
    moved = []
    installed = []
    try:
        for name in names:
            if (root / name).exists():
                (root / name).rename(old / name)
                moved.append(name)
        for name in names:
            if (staged / name).exists():
                (staged / name).rename(root / name)
                installed.append(name)
    except BaseException:
        for name in reversed(installed):
            (root / name).rename(staged / name)
        for name in reversed(moved):
            (old / name).rename(root / name)
        raise


def last_verified(root: Path) -> str | None:
    folder = root / "backups"
    if folder.is_symlink():
        return None
    stamps = []
    for path in folder.glob("elesync-backup-*.eleb.verified"):
        if path.is_symlink() or not path.with_suffix("").is_file():
            continue
        with contextlib.suppress(OSError, ValueError):
            if path.stat().st_size <= 48:
                from datetime import datetime

                stamps.append(datetime.fromisoformat(path.read_text(encoding="ascii")).isoformat())
    return max(stamps, default=None)


def change(store, action, current="", new="", confirmation=""):
    from . import usb
    from .commands.backup import _export_payload
    from .store import PROJECTS_ENCRYPTED_FILE, PROJECTS_FILE, MemoryStore

    if not crypto.available():
        raise MaintenanceError("Install EleSync with encryption support first.")
    if action not in ("backup", "encrypt", "decrypt", "rotate", "lock"):
        raise MaintenanceError("Unknown security action.")
    if (
        action == "encrypt"
        and store.encrypted
        or action in ("decrypt", "rotate", "lock")
        and not store.encrypted
    ):
        raise MaintenanceError("Vault status changed. Refresh this page.")
    if action not in ("decrypt", "lock"):
        if not isinstance(new, str) or len(new) < 12 or not new.strip() or new != confirmation:
            raise MaintenanceError("Use matching passphrases of at least 12 characters.")
    root = store.vault_dir.resolve()
    with exclusive(store):
        if action == "lock":
            return {"locked": True}, None
        if store.encrypted and action != "backup":
            _check_current(store, current)
            if action == "rotate" and current == new:
                raise MaintenanceError("Choose a different new passphrase.")
        if store.recovery_required:
            raise MaintenanceError("Resolve the interrupted project save first.")
        names = [
            "notes",
            PROJECTS_FILE,
            PROJECTS_ENCRYPTED_FILE,
            crypto.META_FILE,
            "index.db",
            "index.db-wal",
            "index.db-shm",
            "index.db-journal",
        ]
        if any((root / name).is_symlink() for name in names):
            raise MaintenanceError("Linked vault files cannot be converted.")
        notes = list(store._note_paths())
        if set(notes) != set(store.notes_dir.iterdir()) or any(
            p.is_symlink() or not p.is_file() or p.stat().st_nlink != 1 for p in notes
        ):
            raise MaintenanceError(
                "Check notes for extra files, mixed formats or links before changing protection."
            )
        if (root / (PROJECTS_FILE if store.encrypted else PROJECTS_ENCRYPTED_FILE)).exists() or (
            not store.encrypted and (root / crypto.META_FILE).exists()
        ):
            raise MaintenanceError(
                "Inconsistent encryption metadata. Check this vault before continuing."
            )
        memories = store.all(include_superseded=True)
        if len(memories) != len(notes):
            raise MaintenanceError("The note count differs from the index. Sync before converting.")
        # Encrypted vaults keep their custom templates behind the vault key.
        payload = _export_payload(
            memories, root, store.project_snapshot(), key=store.key if store.encrypted else None
        )
        destination = root / "backups"
        if destination.is_symlink():
            raise MaintenanceError("The backups folder must be local to the vault.")
        destination.mkdir(mode=0o700, exist_ok=True)
        result = usb.export_backup(destination, current if action == "decrypt" else new, payload)
        # Only record successful read-back verification, distinct from a normal backup.
        from datetime import UTC, datetime

        stamp = datetime.now(UTC).isoformat(timespec="seconds")
        receipt = destination / (Path(result["backup_path"]).name + ".verified")
        _write(receipt, stamp.encode("ascii"))
        if action == "backup":
            return result, None
        work = root / ".vault-transition"
        work.mkdir(mode=0o700)
        staged = work / "next"
        old = work / "previous"
        committed = False
        key = None
        try:
            old.mkdir()
            (staged / "notes").mkdir(parents=True)
            if action != "decrypt":
                salt = crypto.new_salt()
                ops, mem = crypto.default_limits()
                key = crypto.derive_key(new, salt, ops, mem)
                crypto.write_meta(staged, salt, ops, mem)
            for src in [*notes, store._projects_path()]:
                raw = src.read_bytes()
                if store.encrypted:
                    raw = crypto.decrypt(store.key, raw)
                name = src.name.removesuffix(".enc")
                dest = (staged if src.parent == store.vault_dir else staged / "notes") / (
                    name + (".enc" if key else "")
                )
                _write(dest, crypto.encrypt(key, raw) if key else raw)
                check = dest.read_bytes()
                if (crypto.decrypt(key, check) if key else check) != raw:
                    raise MaintenanceError("File verification failed.")
            with MemoryStore(staged, key=key) as candidate:
                if not key:
                    candidate.reindex()
                restored = candidate.all(include_superseded=True)
                if {m.id: m.to_dict() for m in restored} != {
                    m.id: m.to_dict() for m in memories
                } or candidate.project_snapshot() != payload["projects"]:
                    raise MaintenanceError(
                        "Reopened data differs from the vault. No change applied."
                    )
            store.db.close()
            store._closed_for_security = True
            _publish(root, staged, old, names)
            committed = True
        finally:
            # Never erase recovery material after a partial rollback.
            if committed or not old.exists() or not any(old.iterdir()):
                shutil.rmtree(work)
        return {**result, "encrypted": bool(key)}, key
