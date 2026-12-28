"""Small provider-independent OAuth 2.1/PKCE store for project connections.

Tokens are stored only as SHA-256 hashes with project and permission metadata.
Provider passwords never enter EleSync.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .file_lock import exclusive_file_lock

OAUTH_FILE = ".oauth.json"
_log = logging.getLogger("elesync.oauth")


class OAuthStoreCorrupt(RuntimeError):
    """The on-disk OAuth store could not be parsed and was preserved."""


CODE_TTL = 300
TOKEN_TTL = 3600
REFRESH_TOKEN_TTL = 30 * 24 * 3600
MAX_REGISTERED_CLIENTS = 128
MAX_REGISTRATIONS_PER_MINUTE = 30
MAX_REDIRECT_URIS = 8
MAX_REDIRECT_URI_CHARS = 2048


class ClientRegistrationRateLimit(ValueError):
    """The vault's public registration endpoint has received too many requests."""


_OAUTH_LOCK = threading.RLock()


@contextlib.contextmanager
def _locked(vault_dir: str | Path):
    """Serialize token-store transactions across threads and processes."""
    with _OAUTH_LOCK, exclusive_file_lock(Path(vault_dir).expanduser() / ".oauth.lock"):
        yield


def configured_resource() -> str:
    """Return the explicitly configured HTTPS MCP audience, or fail closed."""
    resource = os.environ.get("ELESYNC_MCP_RESOURCE", "")
    try:
        parts = urlsplit(resource)
        _ = parts.port
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or parts.path != "/mcp"
            or parts.query
            or parts.fragment
            or resource != resource.strip()
        ):
            return ""
    except ValueError:
        return ""
    return resource


def _path(vault_dir: str | Path) -> Path:
    return Path(vault_dir).expanduser() / OAUTH_FILE


def _empty_store() -> dict:
    return {
        "clients": {},
        "codes": {},
        "tokens": {},
        "refresh_tokens": {},
        "rotated_refresh_tokens": {},
    }


def _normalise(data: object) -> dict:
    if not isinstance(data, dict):
        return _empty_store()
    for key in ("clients", "codes", "tokens", "refresh_tokens", "rotated_refresh_tokens"):
        if not isinstance(data.get(key), dict):
            data[key] = {}
    return data


def _read_store_text(path: Path) -> str:
    """Read the OAuth store, retrying Windows sharing violations."""
    delay = 0.01
    last_error: OSError | None = None
    for _ in range(8):
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise
        except OSError as exc:
            last_error = exc
            time.sleep(delay)
            delay = min(delay * 2, 0.25)
    assert last_error is not None
    raise last_error


def _replace_with_retry(source: Path, destination: Path) -> None:
    """Replace ``destination`` with ``source``, retrying Windows sharing violations."""
    delay = 0.01
    for attempt in range(8):
        try:
            os.replace(source, destination)
            return
        except OSError:
            if attempt == 7:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 0.25)


def _load_unlocked(vault_dir: str | Path) -> dict:
    path = _path(vault_dir)
    if not path.exists():
        return _empty_store()
    try:
        return _normalise(json.loads(_read_store_text(path)))
    except FileNotFoundError:
        return _empty_store()
    except json.JSONDecodeError as exc:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        backup = path.with_name(f"{path.name}.corrupt.{stamp}")
        try:
            path.replace(backup)
        except OSError:
            backup = path
        _log.error("OAuth store %s is corrupt; preserved as %s", path, backup)
        raise OAuthStoreCorrupt(
            "OAuth store is corrupt; a timestamped backup was preserved"
        ) from exc


def _load(vault_dir: str | Path) -> dict:
    with _locked(vault_dir):
        return _load_unlocked(vault_dir)


def _save_unlocked(vault_dir: str | Path, data: dict) -> None:
    path = _path(vault_dir)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        payload = json.dumps(_normalise(data), indent=2) + "\n"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _replace_with_retry(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _save(vault_dir: str | Path, data: dict) -> None:
    with _locked(vault_dir):
        _save_unlocked(vault_dir, data)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _prune(data: dict, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    changed = False
    for bucket in ("codes", "tokens", "refresh_tokens", "rotated_refresh_tokens"):
        records = data.setdefault(bucket, {})
        expired = [key for key, value in records.items() if value.get("expires_at", 0) < now]
        for key in expired:
            records.pop(key, None)
            changed = True
    return changed


def _client_ids_in_use(data: dict) -> set[str]:
    used: set[str] = set()
    for bucket in ("codes", "tokens", "refresh_tokens"):
        for record in data.get(bucket, {}).values():
            client_id = record.get("client_id")
            if isinstance(client_id, str) and client_id:
                used.add(client_id)
    return used


def _prune_idle_clients(data: dict) -> bool:
    """Drop registered clients that hold no active codes or tokens."""
    used = _client_ids_in_use(data)
    idle = [client_id for client_id in data["clients"] if client_id not in used]
    for client_id in idle:
        data["clients"].pop(client_id, None)
    return bool(idle)


def register_client(vault_dir: str | Path, name: str, redirect_uris: list[str]) -> dict:
    if not isinstance(redirect_uris, list) or not 1 <= len(redirect_uris) <= MAX_REDIRECT_URIS:
        raise ValueError(f"provide between 1 and {MAX_REDIRECT_URIS} redirect URIs")
    # RFC 6819 §5.2.4: a redirect_uri with a fragment lets an attacker append
    # code/state after the callback and slip past strict-equality matching by
    # exploiting how browsers merge fragments. Reject them at registration so
    # the equality check in _oauth_validate_client_request is enough.
    for uri in redirect_uris:
        if not isinstance(uri, str) or not uri or len(uri) > MAX_REDIRECT_URI_CHARS:
            raise ValueError("redirect URI is empty, invalid, or too long")
        if "#" in uri:
            raise ValueError("redirect_uri must not contain a fragment (#…)")
        try:
            parsed = urlsplit(uri)
            hostname = parsed.hostname
            _ = parsed.port
        except ValueError as exc:
            raise ValueError("invalid redirect URI") from exc
        if not hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError("invalid redirect URI")
        if parsed.scheme != "https":
            try:
                is_loopback = ipaddress.ip_address(hostname).is_loopback
            except ValueError:
                is_loopback = hostname.lower() == "localhost"
            if parsed.scheme != "http" or not is_loopback:
                raise ValueError("redirect URI must use HTTPS or a loopback HTTP address")
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        _prune(data)
        if len(data["clients"]) >= MAX_REGISTERED_CLIENTS:
            _prune_idle_clients(data)
        if len(data["clients"]) >= MAX_REGISTERED_CLIENTS:
            raise ValueError("OAuth client registration capacity reached")
        now = time.time()
        recent = sum(record.get("created_at", 0) > now - 60 for record in data["clients"].values())
        if recent >= MAX_REGISTRATIONS_PER_MINUTE:
            raise ClientRegistrationRateLimit("Too many client registrations. Retry in 60 seconds.")
        client_id = "elesync_" + secrets.token_urlsafe(18)
        data["clients"][client_id] = {
            "name": str(name or "MCP client")[:160],
            "redirect_uris": redirect_uris,
            "created_at": int(now),
        }
        _save_unlocked(vault_dir, data)
    return {
        "client_id": client_id,
        "client_name": name or "MCP client",
        "redirect_uris": redirect_uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }


def redirect_matches(registered: str, requested: str) -> bool:
    """Match exactly except the port of a native loopback HTTP redirect."""
    try:
        reg, req = urlsplit(registered), urlsplit(requested)
        if (
            not reg.hostname
            or reg.username is not None
            or reg.password is not None
            or reg.fragment
            or not req.hostname
            or req.username is not None
            or req.password is not None
            or req.fragment
        ):
            return False
        _ = reg.port
        _ = req.port
        if reg.scheme != "http" or req.scheme != "http":
            return reg.scheme == "https" and registered == requested
        if reg.username is not None or req.username is not None:
            return False
        if reg.password is not None or req.password is not None:
            return False
        host = reg.hostname
        if not host or host != req.hostname or req.port is None or req.port == 0:
            return False
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host.lower() == "localhost"
        return bool(
            loopback and reg.path == req.path and reg.query == req.query and not req.fragment
        )
    except ValueError:
        return False


def get_client(vault_dir: str | Path, client_id: str) -> dict | None:
    with _locked(vault_dir):
        return _load_unlocked(vault_dir)["clients"].get(client_id)


def create_code(
    vault_dir: str | Path,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    project_id: str,
    permissions: dict,
    provider: str = "",
    resource: str = "",
) -> str:
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        _prune(data)
        code = secrets.token_urlsafe(32)
        data["codes"][_hash(code)] = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "project_id": project_id,
            "provider": provider,
            "resource": resource,
            "permissions": permissions,
            "expires_at": time.time() + CODE_TTL,
        }
        _save_unlocked(vault_dir, data)
        return code


def _issue_tokens(data: dict, record: dict) -> dict:
    now = time.time()
    authorization_id = record.get("authorization_id") or secrets.token_urlsafe(18)
    access_token = secrets.token_urlsafe(32)
    refresh_token = secrets.token_urlsafe(40)
    common = {
        "authorization_id": authorization_id,
        "client_id": record["client_id"],
        "project_id": record["project_id"],
        "provider": record.get("provider", ""),
        "resource": record.get("resource", ""),
        "permissions": record["permissions"],
        "created_at": int(now),
    }
    data["tokens"][_hash(access_token)] = {**common, "expires_at": now + TOKEN_TTL}
    data["refresh_tokens"][_hash(refresh_token)] = {
        **common,
        "expires_at": now + REFRESH_TOKEN_TTL,
    }
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": TOKEN_TTL,
        "refresh_token_expires_in": REFRESH_TOKEN_TTL,
        "scope": " ".join(key for key, value in record["permissions"].items() if value),
    }


def exchange_code(
    vault_dir: str | Path,
    code: str,
    client_id: str,
    redirect_uri: str,
    verifier: str,
    expected_resource: str | None = None,
) -> dict:
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        _prune(data)
        key = _hash(code)
        record = data["codes"].get(key)
        if not record:
            raise ValueError("authorization code expired or invalid")
        if record["client_id"] != client_id or record["redirect_uri"] != redirect_uri:
            raise ValueError("authorization request does not match")
        if expected_resource is not None and (
            not expected_resource or record.get("resource") != expected_resource
        ):
            raise ValueError("authorization resource does not match")
        if (
            not re.fullmatch(r"[A-Za-z0-9._~-]{43,128}", verifier)
            or _pkce_challenge(verifier) != record["code_challenge"]
        ):
            raise ValueError("PKCE verification failed")
        data["codes"].pop(key, None)
        response = _issue_tokens(data, record)
        _save_unlocked(vault_dir, data)
        return response


def refresh_access_token(
    vault_dir: str | Path, refresh_token: str, client_id: str, expected_resource: str | None = None
) -> dict:
    """Rotate one refresh token and issue a fresh access/refresh token pair."""
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        _prune(data)
        key = _hash(refresh_token)
        reused = data.get("rotated_refresh_tokens", {}).get(key)
        if reused:
            authorization_id = reused.get("authorization_id")
            if authorization_id:
                for bucket in ("tokens", "refresh_tokens"):
                    for stored_key, stored in list(data[bucket].items()):
                        if stored.get("authorization_id") == authorization_id:
                            data[bucket].pop(stored_key, None)
            data["rotated_refresh_tokens"].pop(key, None)
            _save_unlocked(vault_dir, data)
            raise ValueError("refresh token reuse detected")
        record = data["refresh_tokens"].get(key)
        if not record:
            raise ValueError("refresh token expired or invalid")
        if record["client_id"] != client_id:
            raise ValueError("refresh token does not match this client")
        if expected_resource is not None and (
            not expected_resource or record.get("resource") != expected_resource
        ):
            raise ValueError("refresh token resource does not match")
        data["refresh_tokens"].pop(key, None)
        data.setdefault("rotated_refresh_tokens", {})[key] = {
            "authorization_id": record.get("authorization_id"),
            "client_id": record.get("client_id"),
            "expires_at": record.get("expires_at", time.time() + REFRESH_TOKEN_TTL),
        }
        response = _issue_tokens(data, record)
        _save_unlocked(vault_dir, data)
        return response


def validate_token(
    vault_dir: str | Path, token: str, expected_resource: str | None = None
) -> dict | None:
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        changed = _prune(data)
        record = data["tokens"].get(_hash(token))
        if changed:
            _save_unlocked(vault_dir, data)
        if expected_resource is not None and (
            not expected_resource or not record or record.get("resource") != expected_resource
        ):
            return None
        return record


def authorized_providers(vault_dir: str | Path) -> set[str]:
    """Providers that currently hold a live access or refresh token."""
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        changed = _prune(data)
        if changed:
            _save_unlocked(vault_dir, data)
        return {
            str(record.get("provider") or "").strip().lower()
            for bucket in ("tokens", "refresh_tokens")
            for record in data[bucket].values()
            if record.get("provider")
        }


def has_active_authorization(vault_dir: str | Path) -> bool:
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        changed = _prune(data)
        if changed:
            _save_unlocked(vault_dir, data)
        return bool(data["tokens"] or data["refresh_tokens"])


def revoke_token(vault_dir: str | Path, token: str) -> bool:
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        key = _hash(token)
        record = data["tokens"].pop(key, None)
        if record is None:
            record = data["refresh_tokens"].pop(key, None)
        if record is None:
            return False
        authorization_id = record.get("authorization_id")
        if authorization_id:
            for bucket in ("tokens", "refresh_tokens", "rotated_refresh_tokens"):
                for stored_key, stored in list(data[bucket].items()):
                    if stored.get("authorization_id") == authorization_id:
                        data[bucket].pop(stored_key, None)
        _save_unlocked(vault_dir, data)
        return True


def revoke_project_authorizations(vault_dir: str | Path, project_id: str, provider: str) -> int:
    """Invalidate pending and issued authorization for one project provider."""
    project_id = project_id.strip()
    provider = provider.strip().lower()
    removed = 0
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        for bucket in ("codes", "tokens", "refresh_tokens"):
            for key, record in list(data[bucket].items()):
                if (
                    record.get("project_id") == project_id
                    and str(record.get("provider", "")).strip().lower() == provider
                ):
                    data[bucket].pop(key, None)
                    removed += 1
        if removed:
            _save_unlocked(vault_dir, data)
    return removed


def restrict_project_authorizations(
    vault_dir: str | Path, project_id: str, provider: str, permissions: dict
) -> None:
    """Apply grant reductions to pending codes and existing token families.

    Never expand a previous delegation when a dashboard grant is increased.
    Updating refresh records also prevents rotation from restoring old rights.
    """
    provider = provider.strip().lower()
    with _locked(vault_dir):
        data = _load_unlocked(vault_dir)
        changed = False
        for bucket in ("codes", "tokens", "refresh_tokens"):
            for record in data[bucket].values():
                if (
                    record.get("project_id") != project_id
                    or str(record.get("provider", "")).strip().lower() != provider
                ):
                    continue
                previous = record.get("permissions", {})
                reduced = {
                    name: bool(previous.get(name, False)) and bool(allowed)
                    for name, allowed in permissions.items()
                }
                if previous != reduced:
                    record["permissions"] = reduced
                    changed = True
        if changed:
            _save_unlocked(vault_dir, data)
