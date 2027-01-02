"""Local owner recovery. Only authenticated envelopes go to disk."""

import base64
import getpass
import os
import secrets
import sys
from pathlib import Path

from nacl.exceptions import CryptoError

from . import crypto, web_auth
from .file_lock import exclusive_file_lock


def _seal(key, value):
    return base64.b64encode(crypto.encrypt(key, value)).decode("ascii")


def _open(key, wrapped):
    try:
        value = crypto.decrypt(key, base64.b64decode(wrapped, validate=True))
        if len(value) == 32:
            return value
    except (ValueError, TypeError, CryptoError):
        pass
    raise PermissionError("Invalid credential or damaged key envelope.")


def unwrap(meta, derived):
    return _open(derived, meta["wrapped_key"]) if "wrapped_key" in meta else derived


DAMAGE = (
    "Vault data or encryption settings appear damaged. Keep the original vault intact. "
    "Restore a verified backup to a separate folder. See docs/vault-recovery.md."
)


def unlock_owner(root, meta, password):
    """Distinguish malformed metadata from failed authentication on the local device."""
    try:
        owner_name = meta.get("owner")
        if not isinstance(owner_name, str) or not owner_name:
            raise ValueError
        from nacl.secret import SecretBox

        overhead = SecretBox.NONCE_SIZE + SecretBox.MACBYTES
        if len(base64.b64decode(meta["key_check"], validate=True)) != overhead + len(
            owner_name.encode()
        ):
            raise ValueError
        if "wrapped_key" in meta:
            if (
                len(base64.b64decode(meta["wrapped_key"], validate=True))
                != overhead + SecretBox.KEY_SIZE
            ):
                raise ValueError
        elif "recovery" in meta:
            raise ValueError
        salt = base64.b64decode(meta["salt"], validate=True)
        derived = crypto.derive_key(password, salt, meta["opslimit"], meta["memlimit"])
        key = unwrap(meta, derived)
        crypto.check_owner_key(root, key)
        return key
    except (ValueError, KeyError, TypeError):
        raise ValueError(DAMAGE) from None
    except PermissionError:
        users = meta.get("users")
        owner = meta.get("owner")
        row = users.get(owner) if isinstance(users, dict) and isinstance(owner, str) else None
        hashed = row.get("password_hash") if isinstance(row, dict) else None
        if isinstance(hashed, str) and web_auth.verify_password(password, hashed):
            raise ValueError(DAMAGE) from None
        raise PermissionError(
            "Password not accepted. Check your password or use your recovery key. "
            "If the password is correct, preserve the vault and check your backup."
        ) from None


def _decode(code):
    try:
        raw = base64.b32decode("".join(code.split()).replace("-", "").upper() + "====")
        if len(raw) == 32:
            return raw
    except ValueError:
        pass
    raise ValueError("Invalid recovery key format.")


def issue(confirm):
    raw = secrets.token_bytes(32)
    text = base64.b32encode(raw).decode().rstrip("=")
    code = "-".join(text[i : i + 4] for i in range(0, len(text), 4))
    if not secrets.compare_digest(raw, _decode(confirm(code))):
        raise ValueError("Recovery key confirmation did not match.")
    return raw


def _save(root, meta):
    web_auth._atomic_write_json(root / crypto.META_FILE, meta)
    if os.name == "posix":
        fd = os.open(root, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _wrap_password(meta, key, password):
    salt = crypto.new_salt()
    ops, mem = crypto.default_limits()
    wrapping = crypto.derive_key(password, salt, ops, mem)
    meta.update(
        salt=base64.b64encode(salt).decode(),
        opslimit=ops,
        memlimit=mem,
        wrapped_key=_seal(wrapping, key),
    )
    if not secrets.compare_digest(unwrap(meta, wrapping), key):
        raise ValueError("Unable to verify password envelope.")


def provision(root, key, password, account, confirm):
    meta = crypto.read_meta(root)
    _wrap_password(meta, key, password)
    meta["users"] = account
    meta["recovery"] = _seal(issue(confirm), key)
    _save(root, meta)


def change(root, credential, confirm, *, new_password=None, repeat=None):
    """Replace the recovery key with the password, or reset both with the recovery key."""
    root = Path(root)
    if not (root / ".owner-vault").is_file():
        raise ValueError("This operation requires an encrypted owner vault.")
    with exclusive_file_lock(root / ".web_auth" / "web_users.lock"):
        meta = crypto.read_meta(root)
        if not meta or not meta.get("owner"):
            raise ValueError("Missing owner metadata.")
        if new_password is None:
            derived = crypto.derive_key(
                credential, base64.b64decode(meta["salt"]), meta["opslimit"], meta["memlimit"]
            )
            key = unwrap(meta, derived)
        else:
            if "recovery" not in meta:
                raise ValueError("No recovery key has been enrolled.")
            key = _open(_decode(credential), meta["recovery"])
        crypto.check_owner_key(root, key)
        if new_password is not None:
            if new_password != repeat or len(new_password.strip()) < 12:
                raise ValueError("Enter matching passwords of at least 12 characters.")
            _wrap_password(meta, key, new_password)
            meta["users"] = {
                meta["owner"]: {
                    "role": "admin",
                    "guest": False,
                    "generation": secrets.token_hex(16),
                    "password_hash": web_auth.hash_password(new_password),
                    "created_at": meta.get("users", {}).get(meta["owner"], {}).get("created_at"),
                }
            }
        meta["recovery"] = _seal(issue(confirm), key)
        _save(root, meta)
        return key


def terminal_confirm(code):
    if not sys.stderr.isatty() or not sys.stdin.isatty():
        raise ValueError("Use a private interactive terminal for recovery.")
    print(
        "Save this recovery key separately from the vault. Anyone with it can unlock the vault.",
        code,
        sep="\n",
        file=sys.stderr,
    )
    try:
        return getpass.getpass("Paste or type the saved recovery key: ")
    finally:
        print(
            "Your recovery key is still visible in terminal scrollback. After saving it, "
            "clear the terminal history and scrollback, plus any clipboard history.",
            file=sys.stderr,
        )


def command(args):
    from .cli import _resolve_vault

    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError("Use a private interactive terminal for recovery.")
    root = _resolve_vault(args)
    print("Close EleSync and its connectors first. This replaces the current recovery key.")
    if args.cmd == "recover":
        change(
            root,
            getpass.getpass("Recovery key: "),
            terminal_confirm,
            new_password=getpass.getpass("New master password: "),
            repeat=getpass.getpass("Confirm new master password: "),
        )
    else:
        change(root, getpass.getpass("Master password: "), terminal_confirm)
    print("Recovery key saved. Restart EleSync.")
    return 0
