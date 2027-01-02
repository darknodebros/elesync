"""Opt-in Linux login session. Store only a vault-bound data key in kernel memory."""

import ctypes
import errno
import getpass
import hashlib
import os
import sys
import time
from pathlib import Path

from . import crypto

_SESSION = -3  # KEY_SPEC_SESSION_KEYRING
_MISSING = (getattr(errno, "ENOKEY", 126), 127, 128)


def _kernel():
    if not sys.platform.startswith("linux"):
        raise OSError("CLI sessions require a Linux login keyring. Use the normal prompt here.")
    try:
        lib = ctypes.CDLL("libkeyutils.so.1", use_errno=True)
    except OSError:
        raise OSError("Install libkeyutils to enable CLI sessions.") from None
    return lib


def _check(result):
    if result < 0:
        number = ctypes.get_errno()
        raise OSError(number, "Linux login keyring unavailable or access denied")
    return result


def _name(root):
    return b"elesync:v1:" + hashlib.sha256(os.fsencode(Path(root).resolve())).hexdigest().encode()


def _binding(root):
    return hashlib.sha256((Path(root) / crypto.META_FILE).read_bytes()).digest()


def _find(lib, root):
    try:
        return _check(lib.keyctl_search(_SESSION, b"user", _name(root), 0))
    except OSError as exc:
        if exc.errno not in _MISSING:
            raise
        return None


def clear(root):
    lib = _kernel()
    serial = _find(lib, root)
    if serial is not None:
        _check(lib.keyctl_revoke(serial))


def _save(root, key, seconds):
    if not 1 <= seconds <= 86400:
        raise ValueError("Session timeout must be between 1 and 86400 seconds.")
    lib = _kernel()
    deadline = time.clock_gettime_ns(time.CLOCK_BOOTTIME) + seconds * 1_000_000_000
    payload = deadline.to_bytes(8, "big") + _binding(root) + key
    clear(root)
    # Resolve the inherited login ring before adding a key. Using -3 directly
    # can create a private ring that disappears when this command exits.
    serial = _check(
        lib.add_key(
            b"user",
            _name(root),
            b"-",
            ctypes.c_size_t(1),
            _check(lib.keyctl_get_keyring_ID(_SESSION, 0)),
        )
    )
    try:
        _check(lib.keyctl_setperm(serial, 0x003F0000))  # owner only
        _check(lib.keyctl_update(serial, payload, ctypes.c_size_t(len(payload))))
        # An update resets kernel expiry. Set it last and enforce the embedded deadline too.
        _check(lib.keyctl_set_timeout(serial, seconds))
        if cached(root) != key:
            raise OSError("Session could not be verified.")
    except BaseException:
        lib.keyctl_revoke(serial)
        raise


def cached(root):
    if os.environ.get("ELESYNC_PASSPHRASE") or not (Path(root) / ".owner-vault").is_file():
        return None
    try:
        lib = _kernel()
        serial = _find(lib, root)
        if serial is None:
            return None
        buf = ctypes.create_string_buffer(72)
        if _check(lib.keyctl_read(serial, buf, ctypes.c_size_t(72))) != 72:
            return None
        if time.clock_gettime_ns(time.CLOCK_BOOTTIME) >= int.from_bytes(buf.raw[:8], "big"):
            lib.keyctl_revoke(serial)
            return None
        if buf.raw[8:40] != _binding(root):
            return None
        key = buf.raw[40:]
        crypto.check_owner_key(root, key)
        return key
    except OSError:
        return None


def command(args):
    from .cli import _resolve_vault
    from .recovery import unlock_owner

    root = _resolve_vault(args)
    if args.cmd == "lock":
        clear(root)
        if os.environ.get("ELESYNC_PASSPHRASE"):
            print("Unset ELESYNC_PASSPHRASE separately in your shell.", file=sys.stderr)
        print("CLI session cleared. Already running services are separate.")
        return 0
    if not 1 <= args.timeout <= 86400:
        raise ValueError("Use --timeout 1 to 86400 seconds.")
    _kernel()
    if os.environ.get("ELESYNC_PASSPHRASE"):
        raise ValueError("Unset ELESYNC_PASSPHRASE before starting a session.")
    if not sys.stdin or not sys.stdin.isatty():
        raise ValueError("Start the session from a private terminal.")
    if (root / ".migration-pending").exists():
        raise ValueError("Finish the pending migration with ele web first.")
    meta = crypto.read_meta(root)
    if not meta or not meta.get("owner") or not (root / ".owner-vault").is_file():
        raise ValueError("Set up an encrypted owner vault with ele web first.")
    key = unlock_owner(root, meta, getpass.getpass("Vault password: "))
    _save(root, key, args.timeout)
    print(f"Unlocked for {args.timeout} seconds in this Linux login. Run ele lock to end early.")
    return 0
