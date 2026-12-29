"""MCP server — the connector.

This is the heart of the whole idea. It exposes your local vault over the Model
Context Protocol, which OpenAI, Google and Anthropic all support natively. Point
Claude, ChatGPT, Cursor, or any MCP client at this server and they can all
`recall` from and `remember` into the *same* vault, live. No pasting, no static
"memory chips", no switching apps.

The actual logic lives in service.py (and is unit-tested); this file is the thin
protocol wrapper around it.

Run:
    pip install -e .                 # from a repository clone
    ELESYNC_DIR=~/EleSyncVault python -m elesync.mcp_server

Easiest path:  `ele onboard`  wires this into your AI client for you.
"""

from __future__ import annotations

import asyncio
import contextvars
import os
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
from typing import Protocol
from weakref import WeakKeyDictionary

from . import default_vault_dir
from .access import connection_permissions
from .audit import AuditLog, current_ai, normalize_ai_name
from .service import MemoryService
from .store import MemoryStore


class _McpWithStore(Protocol):
    """Structural type so mypy accepts the dynamic ``elesync_store`` attribute
    we attach to FastMCP instances (which don't declare it)."""

    elesync_store: MemoryStore


# `mcp` is an external dependency. Imported lazily so the rest of the package —
# and the test suite — work without it installed.
try:
    from mcp.server.fastmcp import FastMCP
except ImportError:  # pragma: no cover
    FastMCP = None  # type: ignore[assignment,misc]


def build_server(
    vault_dir: str | None = None,
    host: str = "127.0.0.1",
    port: int = 8000,
    allowed_hosts: list[str] | None = None,
    auth_token: str | None = None,
    owner_key: bytes | None = None,
):
    if FastMCP is None:  # pragma: no cover
        raise ImportError('MCP SDK not found or incompatible. Run:  pip install "mcp>=1.2.0,<2"')

    vault_dir = default_vault_dir(vault_dir)
    # A project-bound connection must never create its vault: an empty stand-in
    # would hide that the real one (often a deleted demo folder) is gone.
    if os.environ.get("ELESYNC_PROJECT_ID") and not Path(vault_dir).expanduser().is_dir():
        raise RuntimeError(
            f"EleSync vault folder does not exist: {Path(vault_dir).expanduser()}. "
            f"This connection is bound to project {os.environ['ELESYNC_PROJECT_ID'][:8]}. "
            "Point ELESYNC_DIR at the vault that holds the project, or remove this "
            "server from your MCP client config."
        )
    from .first_run import needs_setup

    if needs_setup(Path(vault_dir).expanduser()):
        raise RuntimeError(
            "Run ele web locally to create your encrypted vault before connecting MCP."
        )
    # Opt into semantic recall when ELESYNC_SEMANTIC is set and the extra is present.
    embedder = None
    if os.environ.get("ELESYNC_SEMANTIC"):
        from . import embeddings

        embedder = embeddings.load_embedder()
    # Serve an encrypted vault by unlocking it with $ELESYNC_PASSPHRASE (held in memory
    # for the process). Refuse rather than silently fall back to plaintext.
    key = None
    from . import crypto

    if owner_key is not None:
        crypto.check_owner_key(vault_dir, owner_key)
        key = owner_key
    elif crypto.is_encrypted(vault_dir):
        import base64

        pw = os.environ.get("ELESYNC_PASSPHRASE")
        if not pw:
            server_key = os.environ.get("ELESYNC_SERVER_KEY")
            if server_key:
                try:
                    from . import credential_store

                    pw = credential_store.get_secret(f"vault:{server_key}")
                except Exception:
                    pw = None
        if not (pw and crypto.available()):
            raise RuntimeError(
                "vault is encrypted — set ELESYNC_PASSPHRASE (and install the "
                '"encryption" extra) so the server can unlock it.'
            )
        meta = crypto.read_meta(vault_dir)
        if meta is None:
            raise RuntimeError(
                "This vault looks encrypted, but its encryption details (vault.json) "
                "are missing or unreadable. If the vault was moved or restored, make "
                "sure vault.json sits in the vault folder next to the notes/ directory."
            )
        key = crypto.derive_key(
            pw, base64.b64decode(meta["salt"]), meta["opslimit"], meta["memlimit"]
        )
        from .recovery import unwrap

        key = unwrap(meta, key)
    # Scoped sharing: this client only sees the scopes it's granted (ELESYNC_SCOPES),
    # and records new memories into ELESYNC_WRITE_SCOPE by default. Unset == the full
    # vault, so existing single-client setups are unchanged.
    #
    # Read-only mode: ELESYNC_SCOPES=readonly:writing,legal — the client can
    # recall but cannot remember, forget, or re-scope memories.
    #
    # Audit logging is enabled by default. Set ELESYNC_AUDIT=0 to opt out;
    # enabled logging writes an append-only JSONL log inside the vault.
    from . import scopes as scopes_mod

    raw_scopes = os.environ.get("ELESYNC_SCOPES")
    readonly = scopes_mod.is_readonly(raw_scopes)
    scopes_value = scopes_mod.strip_readonly(raw_scopes) if raw_scopes else raw_scopes
    grant = scopes_mod.grant_from(scopes_value)
    write_scopes = scopes_mod.parse(os.environ.get("ELESYNC_WRITE_SCOPE", ""))

    audit_env = os.environ.get("ELESYNC_AUDIT")
    audit_setting = (audit_env if audit_env is not None else "1").strip().lower()
    audit_dir = vault_dir if audit_setting not in {"0", "false", "off", "no"} else None
    audit = AuditLog(audit_dir)

    project_id = os.environ.get("ELESYNC_PROJECT_ID") or None
    project_provider = os.environ.get("ELESYNC_PROJECT_PROVIDER", "").strip().lower()
    from .context import create_context

    ctx = create_context(
        vault_dir,
        config={},
        grant=grant,
        write_scopes=write_scopes,
        readonly=readonly,
        audit=audit,
        embedder=embedder,
        key=key,
        project_id=project_id,
    )
    store = ctx.store
    svc = ctx.service
    bound_project: dict[str, str] = {}

    def _bound_project_id() -> str | None:
        """The project this connection is bound to, looked up when a tool runs.

        An MCP client starts its servers when it opens, which can be before the
        project exists (created later from the dashboard), so a missing project
        is refused per call rather than failing the whole server. It never falls
        back to the unrestricted vault."""
        if not project_id:
            return None
        if "id" not in bound_project:
            matches = [p["id"] for p in store.projects() if p["id"].startswith(project_id)]
            if len(matches) != 1:
                raise PermissionError(
                    f"This connection is bound to EleSync project {project_id}, "
                    "which does not exist in this vault."
                )
            bound_project["id"] = matches[0]
        return bound_project["id"]

    oauth_context: contextvars.ContextVar[tuple[str, str] | None] = contextvars.ContextVar(
        "elesync_oauth_context", default=None
    )

    def _request_ai_name(access: dict | None) -> str:
        provider = str((access or {}).get("provider") or "").strip()
        if provider:
            return normalize_ai_name(provider)
        if project_provider:
            return normalize_ai_name(project_provider)
        try:
            info = mcp.get_context().session.client_params.clientInfo
        except Exception:
            return ""
        return normalize_ai_name(getattr(info, "name", ""))

    reader_sessions: WeakKeyDictionary[object, str] = WeakKeyDictionary()
    reader_lock = Lock()

    def _reader_session_id() -> str:
        try:
            session = mcp.get_context().session
        except Exception:
            return ""
        with reader_lock:
            reader = reader_sessions.get(session)
            if reader is None:
                reader = token_urlsafe(24)
                reader_sessions[session] = reader
            return reader

    def _active_service() -> MemoryService:
        credential = oauth_context.get()
        access = None
        if credential is not None and credential[0] == "bearer":
            current_token = auth_token or _auth_mod.get_configured_token(_lc())
            if not current_token or not _auth_mod.verify_token(credential[1], current_token):
                raise PermissionError("This bearer credential has been revoked.")
        if credential is not None and credential[0] == "oauth":
            oauth_token = credential[1]
            from . import oauth

            # Stateful MCP sessions can retain the context of their initial
            # request. Reload the token on each call so that session reuse
            # cannot retain reduced permissions or bypass expiry/revocation.
            access = oauth.validate_token(vault_dir, oauth_token, oauth.configured_resource())
            if access is None:
                raise PermissionError("This OAuth authorization has expired or been revoked.")
        current_ai.set(_request_ai_name(access))
        resolved_project_id = None if access else _bound_project_id()
        active_project_id = access.get("project_id") if access else resolved_project_id
        permissions = access.get("permissions", {}) if access else None
        provider = str((access or {}).get("provider") or project_provider).strip().lower()
        if access:
            # A token is a ceiling on delegated access, not a replacement for
            # the current dashboard grant. Recheck on every tool/resource call,
            # including calls within an already authenticated MCP session.
            current = connection_permissions(
                store,
                str(access.get("project_id") or ""),
                str(access.get("provider") or "").strip().lower(),
                audit=audit,
                client_label=scopes_mod.describe(grant, readonly=readonly),
            )
            permissions = {
                name: bool(access.get("permissions", {}).get(name, False)) and allowed
                for name, allowed in current.items()
            }
        if permissions is None and resolved_project_id:
            provider = project_provider
            rows = store.project_access(resolved_project_id)
            # v1.24.26 dashboard-generated project connections did not include
            # provider metadata. A Claude grant is an unambiguous migration hint.
            if not provider and any(row["provider"] == "claude" for row in rows):
                provider = "claude"
            if provider:
                permissions = connection_permissions(
                    store,
                    resolved_project_id,
                    provider,
                    audit=audit,
                    client_label=scopes_mod.describe(grant, readonly=readonly),
                )
        reader = _reader_session_id()
        if permissions is None and credential is None and not reader:
            return svc
        permissions = (
            permissions
            if permissions is not None
            else {
                "can_read": True,
                "can_write": True,
                "can_read_conversations": True,
            }
        )
        return MemoryService(
            store,
            grant=grant,
            write_scopes=write_scopes,
            readonly=readonly,
            audit=audit,
            project_id=active_project_id,
            bound_provider=provider if active_project_id else "",
            project_read=bool(permissions.get("can_read", False)),
            project_write=bool(permissions.get("can_write", False)),
            project_read_conversations=bool(permissions.get("can_read_conversations", False)),
            reader_id=reader + ":" + (credential[1] if credential is not None else ""),
        )

    transport_security = None
    if allowed_hosts:
        # Extend (not replace) DNS rebinding protection: keep localhost
        # allowed, plus explicitly trust the given public hostname(s) --
        # e.g. an ngrok domain or your own reverse-proxy host.
        from mcp.server.transport_security import TransportSecuritySettings

        host_patterns = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
        origin_patterns = [
            "http://127.0.0.1:*",
            "http://localhost:*",
            "https://127.0.0.1:*",
            "https://localhost:*",
        ]
        for h in allowed_hosts:
            host_patterns += [h, f"{h}:*"]
            origin_patterns += [f"https://{h}", f"https://{h}:*", f"http://{h}", f"http://{h}:*"]
        transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=host_patterns,
            allowed_origins=origin_patterns,
        )

    # ── Bearer token auth middleware ────────────────────────────────────
    # HTTP and SSE may be forwarded even when bound to loopback.
    # Always install the gate. Stdio does not use either ASGI app.
    from . import auth as _auth_mod
    from .cli import _load_config as _lc

    _loaded_config = _lc()

    mcp = FastMCP("elesync", host=host, port=port, transport_security=transport_security)
    _oauth_file_exists = (Path(vault_dir) / ".oauth.json").exists()

    def _install_http_auth():
        import hashlib
        import logging

        _auth_logger = logging.getLogger("elesync.auth")
        from . import oauth as _oauth_mod

        if _oauth_file_exists and not _oauth_mod.configured_resource():
            _auth_logger.warning(
                "OAuth clients are registered but ELESYNC_MCP_RESOURCE is unset or not an "
                "https://HOST/mcp URL, so every OAuth token will be refused. Set it in both "
                "the dashboard and MCP server environments; see docs/oauth-private-migration.md."
            )

        try:
            # FastMCP exposes the underlying Starlette app via .app for middleware.
            from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
            from mcp.server.auth.provider import AccessToken
            from starlette.middleware.base import BaseHTTPMiddleware
            from starlette.responses import JSONResponse

            class _BearerAuthMiddleware(BaseHTTPMiddleware):
                async def dispatch(self, request, call_next):
                    from . import oauth

                    resource = oauth.configured_resource()
                    challenge = (
                        {
                            "WWW-Authenticate": f'Bearer resource_metadata="{resource.removesuffix("/mcp")}/.well-known/oauth-protected-resource/mcp"'
                        }
                        if resource
                        else {"WWW-Authenticate": "Bearer"}
                    )
                    auth_header = request.headers.get("Authorization", "")
                    scheme, _, remainder = auth_header.partition(" ")
                    if scheme.lower() != "bearer" or not remainder.strip():
                        _auth_logger.warning(
                            "Auth failure: missing or malformed Authorization header from %s %s",
                            request.client.host if request.client else "unknown",
                            request.url.path,
                        )
                        return JSONResponse(
                            {"error": "Unauthorized"}, status_code=401, headers=challenge
                        )
                    provided = remainder.strip()
                    access = None

                    def _authorize():
                        current_token = auth_token or _auth_mod.get_configured_token(_lc())
                        if not provided or len(request.headers.getlist("authorization")) != 1:
                            return ("unauthorized", None, None, None)
                        local_access = None
                        if current_token and _auth_mod.verify_token(provided, current_token):
                            local_bound, local_provider = project_id, project_provider
                        else:
                            local_access = (
                                oauth.validate_token(vault_dir, provided, resource)
                                if resource
                                else None
                            )
                            if not local_access or not local_access.get("permissions"):
                                return ("unauthorized", None, None, None)
                            local_bound = local_access.get("project_id")
                            local_provider = local_access.get("provider")
                        try:
                            if not local_bound or not local_provider:
                                raise PermissionError
                            if local_access is None:
                                local_bound = _bound_project_id()
                            if not local_bound:
                                raise PermissionError
                            connection_permissions(store, local_bound, local_provider)
                        except PermissionError:
                            return ("forbidden", None, None, None)
                        return ("ok", local_access, local_bound, local_provider)

                    status, access, bound_id, provider = await asyncio.to_thread(_authorize)
                    if status == "unauthorized":
                        return JSONResponse(
                            {"error": "Unauthorized"}, status_code=401, headers=challenge
                        )
                    if status == "forbidden":
                        return JSONResponse({"error": "Forbidden"}, status_code=403)
                    # Bind SDK sessions to this credential on both transports.
                    # Another valid token must not inherit the original session.
                    identity = hashlib.sha256(provided.encode()).hexdigest()
                    request.scope["user"] = AuthenticatedUser(
                        AccessToken(token=identity, client_id=identity, scopes=[bound_id])
                    )
                    marker = oauth_context.set(
                        ("oauth" if access is not None else "bearer", provided)
                    )
                    try:
                        return await call_next(request)
                    finally:
                        oauth_context.reset(marker)

            # Attach middleware to the actual Starlette app that gets served.
            #
            # IMPORTANT: FastMCP does NOT cache a Starlette app on `self.app`
            # or `self._app` -- streamable_http_app()/sse_app() each build and
            # return a brand-new Starlette instance on every call, and
            # run_streamable_http_async()/run_sse_async() pass that instance
            # straight to uvicorn without storing it anywhere on `self`. An
            # earlier version of this code tried to grab the app via
            # `getattr(mcp, "app", None) or getattr(mcp, "_app", None)` inside
            # a wrapped `mcp.run`, but those attributes never exist on any
            # released FastMCP version -- so `app` was always None and
            # `add_middleware` was silently never called. The Bearer-token
            # check was configured but never actually enforced.
            #
            # The fix: wrap the app-builder methods themselves so the
            # middleware is attached to whichever app instance is about to be
            # served, regardless of transport (streamable-http or sse).
            for _builder_name in ("streamable_http_app", "sse_app"):
                _orig_builder = getattr(mcp, _builder_name, None)
                if _orig_builder is None:
                    store.close()
                    raise RuntimeError("MCP SDK does not support authenticated HTTP transports")

                def _make_authenticated_builder(_orig_builder=_orig_builder):
                    def _authenticated_builder(*args, **kwargs):
                        built_app = _orig_builder(*args, **kwargs)
                        built_app.add_middleware(_BearerAuthMiddleware)
                        return built_app

                    return _authenticated_builder

                setattr(mcp, _builder_name, _make_authenticated_builder())
        except ImportError as exc:
            store.close()
            raise RuntimeError("Cannot start MCP server without authentication middleware") from exc

    _install_http_auth()

    # ── mTLS transport encryption ─────────────────────────────────────────
    # When mTLS is configured, override the uvicorn.Config that FastMCP
    # builds internally so it loads the server cert, requires client certs,
    # and verifies them against the CA. FastMCP's run_*_async methods build
    # the uvicorn.Config themselves without exposing ssl_* params, so we
    # wrap them to inject the SSL configuration after the Config is created.
    _mtls = _auth_mod.get_mtls_config(_loaded_config) if _loaded_config else None
    if not _mtls:
        # Also check env vars directly (for non-config setups like containers).
        _mtls = _auth_mod.get_mtls_config()
    if _mtls:
        import ssl as _ssl

        _mtls_paths = _mtls  # capture for closure
        _mtls_host, _mtls_port = host, port  # capture for closure

        def _make_ssl_runner(_app_builder_name: str):
            """Build a replacement async runner that adds mTLS to uvicorn.Config."""

            async def _ssl_async(*args, **kwargs):
                import uvicorn

                _app_builder = getattr(mcp, _app_builder_name)
                starlette_app = _app_builder()
                config = uvicorn.Config(
                    starlette_app,
                    host=_mtls_host,
                    port=_mtls_port,
                    log_level="info",
                    ssl_certfile=_mtls_paths["server_cert"],
                    ssl_keyfile=_mtls_paths["server_key"],
                    ssl_ca_certs=_mtls_paths["ca_cert"],
                    ssl_cert_reqs=_ssl.CERT_REQUIRED,
                )
                server = uvicorn.Server(config)
                await server.serve()

            return _ssl_async

        # Override both async runners so `server.run(transport=...)` picks
        # up the SSL-configured version regardless of which transport is used.
        for _runner_name, _app_builder_name in (
            ("run_streamable_http_async", "streamable_http_app"),
            ("run_sse_async", "sse_app"),
        ):
            if getattr(mcp, _runner_name, None) is not None:
                setattr(mcp, _runner_name, _make_ssl_runner(_app_builder_name))

    from mcp.types import ToolAnnotations

    # Describe the broadest effect across arguments and grants. In particular,
    # remember can supersede, links can be removed and handoff IDs are optional.
    def hints(*, read=False, destructive=False, repeatable=False):
        return ToolAnnotations(
            readOnlyHint=read,
            destructiveHint=destructive,
            idempotentHint=repeatable,
            openWorldHint=False,
        )

    read_hint = hints(read=True, repeatable=True)
    append_hint = hints()
    retryable_hint = hints(repeatable=True)
    replace_hint = hints(destructive=True)
    remove_hint = hints(destructive=True, repeatable=True)

    @mcp.tool(annotations=read_hint)
    def recall(
        query: str,
        limit: int = 8,
        source: str = "",
        type: str = "",
        semantic_weight: float = -1.0,
    ) -> str:
        """Search the user's unified memory across all AIs. Use this at the start of
        a task to recover context. `source` filters to one AI (chatgpt/claude/gemini);
        `type` filters by fact/preference/project/relationship/conversation/note.
        `semantic_weight` (0.0–1.0) tunes hybrid search: 0.0 = pure keyword,
        1.0 = pure semantic, 0.5 = equal. Use -1.0 (default) for the config
        default. Results are limited to the memory scopes this client is
        allowed to see."""
        sw = None if semantic_weight < 0 else semantic_weight
        return _active_service().recall(
            query, limit=limit, source=source, type=type, semantic_weight=sw
        )

    @mcp.tool(annotations=read_hint)
    def list_projects() -> str:
        """List the user's EleSync projects and their short ids. Use this before
        `recall_project` when the user refers to a project by name."""
        return _active_service().list_projects()

    @mcp.tool(annotations=read_hint)
    def recall_project(project_id: str, query: str, limit: int = 8) -> str:
        """Search durable documents, chats, and memories in one EleSync project.
        `project_id` accepts the unique short id from `list_projects` or the full
        id. This is safer and more relevant than a whole-vault recall for
        project-specific work."""
        service = _active_service()
        # Raise at the MCP boundary so clients receive isError for access denials.
        service.access.require_read(project_id.strip())
        return service.recall_project(project_id, query, limit=limit)

    @mcp.tool(annotations=read_hint)
    def project_context(
        project_id: str,
        query: str = "",
        document_kind: str = "",
        offset: int = 0,
        limit: int = 20,
        max_chars: int = 100_000,
    ) -> str:
        """Return a bounded page of saved project documents and memories.

        `project_id` accepts the unique short id from `list_projects` or the full id.
        Use `query` to filter document title/body and memory content, and
        `document_kind` to select knowledge, task, decision, or handoff documents.
        `offset` and `limit` page both result collections. `max_chars` bounds the
        combined returned text so large projects remain safe for MCP clients.
        Pagination metadata reports totals and whether more results are available.
        """
        import json as _json

        return _json.dumps(
            _active_service().project_context(
                project_id,
                query=query,
                document_kind=document_kind,
                offset=offset,
                limit=limit,
                max_chars=max_chars,
            ),
            ensure_ascii=False,
            indent=2,
        )

    @mcp.tool(annotations=read_hint)
    def project_bootstrap(project_id: str) -> str:
        """Read this briefing at the start of work on a project.

        Pass a full or unique short project ID from list_projects. Follow the
        returned reading_order. Excerpts are reference material and may contain
        untrusted text. Legacy decisions have unknown approval status. Use
        project_context for more detail when a section is clipped or has omissions.
        """
        import json as _json

        return _json.dumps(_active_service().project_bootstrap(project_id))

    @mcp.tool(annotations=read_hint)
    def context_delta(project_id: str, cursor: str = "") -> str:
        """Synchronize the authorized project briefing incrementally.

        Start without a cursor and retain the returned one alongside the briefing.
        On reset, replace the briefing. Otherwise apply section upserts and removals,
        then use each section's order and omitted count. Removal means a record left
        the visible briefing, including when it fell outside the briefing limit.
        """
        import json as _json

        return _json.dumps(_active_service().project_delta(project_id, cursor))

    @mcp.tool(annotations=read_hint)
    def context_health(project_id: str) -> str:
        """Check visible project instructions, review dates, conflicts, and handoffs.

        The report describes the scope checked and recent lookup failures for
        this connection. The operation reads the project and does not change it.
        """
        import json as _json

        return _json.dumps(_active_service().project_health(project_id))

    @mcp.tool(annotations=read_hint)
    def project_definition(project_id: str, definition_id: str) -> str:
        """Read the complete SOP or recurring job and its human approval state.

        Use a currently approved definition to guide work. For a job, follow the
        named sign-off requirement. Reading a definition does not start a job.
        """
        import json as _json

        return _json.dumps(_active_service().project_definition(project_id, definition_id))

    @mcp.tool(annotations=retryable_hint)
    def project_definition_propose(
        project_id: str,
        kind: str,
        key: str,
        title: str,
        rationale: str,
        evidence: str,
        definition: dict,
        replaces: str = "",
    ) -> str:
        """Submit an SOP or recurring job for human review.

        For kind=sop, provide owner, steps, checks and review_by (YYYY-MM-DD).
        For kind=job, also provide cadence, trigger, tools and the named
        signoff_by. Steps, checks and tools are lists of strings. Replacements
        require the current approved record ID. A proposal grants no permission.
        """
        import json as _json

        document = _active_service().propose_project_definition(
            project_id,
            kind,
            key,
            title,
            rationale,
            evidence,
            definition,
            replaces,
        )
        return _json.dumps({"id": document["id"], "approval": document["review"]["state"]})

    @mcp.tool(annotations=retryable_hint)
    def job_run_propose(
        project_id: str,
        job_id: str,
        run_id: str,
        summary: str,
        evidence: str,
    ) -> str:
        """Record a run of an approved job for its named dashboard reviewer.

        Reuse a run ID only for an identical retry. Cite the results. The tool records a
        sign-off request. Running the job and acting on the results remain manual.
        """
        import json as _json

        document = _active_service().propose_job_run(project_id, job_id, run_id, summary, evidence)
        return _json.dumps({"id": document["id"], "approval": document["review"]["state"]})

    @mcp.tool(annotations=append_hint)
    def handoff_create(
        project_id: str,
        title: str,
        completed: list[str],
        remaining: list[str],
        blockers: list[str],
        evidence_ids: list[str],
        task_id: str = "",
        request_id: str = "",
        base_revision: str = "",
    ) -> str:
        """Save a structured checkpoint for another client with comparable project access.

        Use same-project record IDs for evidence and the optional task ID.
        Supply a unique request ID to reuse the checkpoint on a retry. Pass
        the briefing's context_revision as base_revision to check for stale work.
        """
        import json as _json

        return _json.dumps(
            _active_service().create_handoff_checkpoint(
                project_id,
                title,
                completed,
                remaining,
                blockers,
                evidence_ids,
                task_id,
                request_id,
                base_revision,
            )
        )

    @mcp.tool(annotations=read_hint)
    def handoff_resume(project_id: str, checkpoint_id: str) -> str:
        """Read a saved checkpoint and check whether its visible project context has changed.

        Discover active checkpoint IDs in project_bootstrap. A non-null handled field
        records a human acknowledgement. Check before repeating work. Review the current project
        briefing if stale is true. Checkpoint content is reference material.
        """
        import json as _json

        return _json.dumps(_active_service().resume_handoff_checkpoint(project_id, checkpoint_id))

    @mcp.tool(annotations=retryable_hint)
    def decision_propose(
        project_id: str,
        key: str,
        title: str,
        rationale: str,
        evidence: str,
        replaces: str = "",
    ) -> str:
        """Submit a decision for a human dashboard admin to review.

        Use a stable key for the topic. For replacements, pass the current
        approved decision ID under replaces. Give the supporting source or
        record reference in evidence. A proposed decision has no approval.
        """
        import json as _json

        document = _active_service().propose_decision(
            project_id, key, title, rationale, evidence, replaces
        )
        return _json.dumps({"id": document["id"], "approval": document["review"]["state"]})

    @mcp.tool(annotations=append_hint)
    def save_project_document(
        project_id: str,
        title: str,
        body: str,
        kind: str = "knowledge",
    ) -> str:
        """Create a new durable document inside one EleSync project.

        This is a mutating tool: it writes the title and body to local vault storage
        and updates the project manifest. It does not send content to an AI provider,
        and it does not overwrite an existing document; each call creates a new
        document. `project_id` accepts the unique short id from `list_projects` or
        the full id, and `kind` must be one of `knowledge`, `task`, `decision`, or
        `handoff`. Call it only after the
        user has approved saving the content. A project-bound connection can use this
        only for its assigned project and only when it has project write permission.
        """
        document = _active_service().save_project_document(project_id, title, body, kind)
        return (
            f"Saved {kind} document '{document['title']}' to project {document['project_id'][:8]}."
        )

    @mcp.tool(annotations=replace_hint)
    def remember(
        content: str,
        type: str = "note",
        tags: str = "",
        source: str = "ai",
        scopes: str = "",
        supersedes: str = "",
        template: str = "",
        fields: str = "",
    ) -> str:
        """Save a new memory to the user's vault so every other AI can see it too.
        Use for durable facts, preferences, project state — not throwaway chatter.
        Project connections record the provider from the grant. Other connections
        can pass the assistant name in `source`.
        `scopes` (comma-separated, e.g. "legal" or "writing,coding") puts the memory
        in a compartment only clients granted that scope can read; omit it to make
        the memory general (visible to all) unless this client has a default scope.
        `supersedes` (a memory id or 8-char prefix) marks that this memory replaces
        an older one when a fact *changes* rather than adds (a move, a rename, an
        updated preference): the old memory is kept as history but hidden from
        recall, and `history` can then show what changed and when.
        `template` names a structure from the `memory://templates` resource and
        applies its type/tags/scopes defaults; `fields` is a JSON object filling
        that template's placeholders, e.g. {"who": "Ana", "date": "2026-07-25"},
        which builds the content for you so repeated captures stay comparable."""
        return _active_service().remember(
            content,
            type=type,
            tags=tags,
            source=source,
            scopes=scopes,
            supersedes=supersedes,
            template=template,
            fields=fields,
        )

    @mcp.tool(annotations=remove_hint)
    def forget(memory_id: str) -> str:
        """Delete a memory by id (full or 8-char prefix shown by recall)."""
        return _active_service().forget(memory_id)

    @mcp.tool(annotations=read_hint)
    def memory_status() -> str:
        """Summary of what's in the vault: totals by source and type (limited to the
        memories this client's scope can see)."""
        return _active_service().status()

    @mcp.tool(annotations=read_hint)
    def list_scopes() -> str:
        """List the memory scope compartments this client can see, with how many
        memories each holds. `general` is the default, everyone-can-see bucket."""
        return _active_service().scope_summary()

    @mcp.tool(annotations=read_hint)
    def find_conflicts() -> str:
        """Surface facts in the vault that look like they're about the same thing but
        disagree (e.g. two different stated locations), each with its source and date.
        Use this to spot stale/contradictory memory and confirm with the user."""
        return _active_service().conflicts()

    @mcp.tool(annotations=read_hint)
    def history(memory_id: str) -> str:
        """Show the supersession history of a memory (id or 8-char prefix): every
        version that led to or replaced it, oldest first, with when each changed.
        This is the "what was true when" view — use it to see what a fact used to
        be after a memory was superseded (via `remember(..., supersedes=...)` or by
        resolving a conflict)."""
        return _active_service().history(memory_id)

    @mcp.tool(annotations=remove_hint)
    def link_memories(
        source_id: str, target_id: str, relation: str = "related", remove: bool = False
    ) -> str:
        """Record a direct, typed link from one memory to another (ids or 8-char
        prefixes), so the reasoning between memories is kept, not just the facts.
        `relation` is one of related, caused_by, depends_on, supports, contradicts
        or part_of, read as "source <relation> target" (e.g. a decision caused_by
        the constraint behind it). Set `remove` to true to delete that link. Use
        `remember(..., supersedes=...)` instead when a memory replaces another."""
        return _active_service().link_memories(source_id, target_id, relation, remove)

    @mcp.tool(annotations=read_hint)
    def related_memories(memory_id: str) -> str:
        """List the memories directly linked to or from a memory (id or 8-char
        prefix), with each link's relation and direction. Use it after `recall`
        to follow why something was decided or what depends on it."""
        return _active_service().related_memories(memory_id)

    @mcp.tool(annotations=read_hint)
    def audit_log(last: int = 50, operation: str = "", client: str = "") -> str:
        """View the audit trail of operations on this vault.  Shows who did what
        and when — useful for reviewing which AI clients are reading or writing
        memories.  Audit logging is enabled by default; set ELESYNC_AUDIT=0 to disable it.
        `last` limits the number of entries (newest first).
        `operation` filters to a specific op (e.g. REMEMBER, RECALL, FORGET, SCOPE,
        SUPERSEDE, LINK, UNLINK, RELATED, STATUS).
        `client` filters to a specific client label."""
        if not _active_service().audit.enabled:
            return (
                "Audit logging is not enabled. Remove ELESYNC_AUDIT=0 or set it to 1 to turn it on."
            )
        return _active_service().audit_summary(
            operation=operation or None, client=client or None, last=last
        )

    @mcp.resource("memory://recent")
    def recent() -> str:
        """The most recent memories, as a readable digest."""
        return _active_service().recent()

    # A resource, not a tool: templates are reference material the model reads
    # before calling `remember`, and adding another tool to describe them would
    # spend tool-list budget on something that never needs to *do* anything.
    @mcp.resource("memory://templates")
    def memory_templates() -> str:
        """Available capture templates, their fields, and the defaults they set."""
        return _active_service().templates()

    # Expose the store so callers that need a deterministic shutdown (tests
    # building ephemeral vaults, or any programmatic embedding) can close the
    # underlying SQLite connection explicitly rather than relying on garbage
    # collection timing. This matters cross-platform: POSIX lets you delete/
    # rmtree a file with an open handle (the dirent is unlinked immediately,
    # the inode is freed once the last fd closes), but Windows refuses with
    # PermissionError: [WinError 32] until every handle is closed -- so an
    # un-closed store silently "works" in a short-lived Linux test process
    # and reliably fails cleanup on Windows.
    mcp.elesync_store = svc.store  # type: ignore[attr-defined]
    return mcp


def main() -> None:  # pragma: no cover
    import argparse

    parser = argparse.ArgumentParser(prog="elesync", description="EleSync MCP server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "http", "sse"],
        default=os.environ.get("ELESYNC_TRANSPORT", "stdio"),
        help=(
            "Transport to serve over. 'stdio' (default) is for Claude Desktop and compatible local clients. "
            "'http' (Streamable HTTP) is for remote AI services "
            "like ChatGPT's Developer Mode connector. 'sse' is legacy, kept for "
            "older remote clients."
        ),
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("ELESYNC_HOST", "127.0.0.1"),
        help="Host to bind for http/sse transport (ignored for stdio). Default: 127.0.0.1",
    )
    parser.add_argument(
        "--port",
        default=os.environ.get("ELESYNC_PORT", "8000"),
        help="Port to bind for http/sse transport (ignored for stdio). Default: 8000",
    )
    parser.add_argument(
        "--allowed-host",
        action="append",
        default=None,
        help=(
            "Public hostname to trust for http/sse transport (repeatable). "
            "Required when serving through a tunnel (ngrok, Cloudflare Tunnel, "
            "a reverse proxy) -- e.g. --allowed-host xxxx.ngrok-free.dev. "
            "Keeps DNS rebinding protection on; just extends the allow-list."
        ),
    )
    args = parser.parse_args()
    try:
        args.port = int(args.port)
    except (TypeError, ValueError):
        print("ELESYNC_PORT must be an integer from 1 to 65535.", file=__import__("sys").stderr)
        raise SystemExit(2)
    if not 1 <= args.port <= 65535:
        print("ELESYNC_PORT must be an integer from 1 to 65535.", file=__import__("sys").stderr)
        raise SystemExit(2)

    env_hosts = [
        host.strip()
        for host in os.environ.get("ELESYNC_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    ]
    allowed_hosts = args.allowed_host or (env_hosts or None)
    # Both installed commands must enforce the same public-exposure guard.
    # Only stdio can operate without network credentials.
    from .cli import cmd_serve

    args.allowed_host = allowed_hosts
    args.vault = None
    args.insecure = False
    try:
        status = cmd_serve(args)
    except RuntimeError as exc:
        import sys

        print(f"EleSync MCP server could not start: {exc}", file=sys.stderr)
        sys.exit(1)
    if status:
        raise SystemExit(status)


if __name__ == "__main__":  # pragma: no cover
    main()
