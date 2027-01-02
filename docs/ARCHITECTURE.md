# EleSync Architecture Diagram

## High-Level Architecture

```mermaid
graph TB
    subgraph "Clients"
        CLI["CLI (ele command)"]
        LocalMCP["Local MCP<br/>Claude Desktop, Claude Code,<br/>Cursor, Windsurf"]
        RemoteMCP["Remote MCP over HTTPS<br/>ChatGPT, Grok, Gemini,<br/>Perplexity, Copilot, DeepSeek"]
        WebUI["Web UI / PWA (ele web)"]
        Rest["REST API clients"]
    end

    subgraph "Entry Points"
        MCP["MCP Server<br/>(mcp_server.py)"]
        CLI_ENTRY["CLI Entry<br/>(cli.py)"]
        WEB["Web Server<br/>(web.py)"]
        API["REST API<br/>(rest_api.py)"]
    end

    subgraph "Service Layer"
        Service["MemoryService<br/>(service.py)"]
        Projects["ProjectService<br/>(project_service.py)"]
    end

    subgraph "Storage Layer"
        Store["MemoryStore<br/>(store.py, store_projects.py)"]
        Models["MemoryItem<br/>(models.py)"]
    end

    subgraph "On-Disk Storage"
        Markdown["notes/*.md<br/>(Markdown files)"]
        ProjectManifest["projects.json<br/>(projects, grants, handoffs)"]
        SQLite["index.db<br/>(SQLite FTS5)"]
        Vectors["vectors<br/>(Optional embeddings)"]
        Meta["meta.json<br/>(Vault metadata)"]
    end

    subgraph "Access and Optional Features"
        Crypto["Encryption<br/>(crypto.py)"]
        Embeddings["Semantic Search<br/>(embeddings.py)"]
        Scopes["Scoped Sharing<br/>(scopes.py)"]
        Access["Project grants / OAuth<br/>(access.py, oauth.py)"]
        Audit["Audit Logging<br/>(audit.py)"]
        Conflicts["Conflict Detection<br/>(conflicts.py)"]
        Archive["Backup/Archive<br/>(archive.py, backups.py)"]
    end

    CLI --> CLI_ENTRY
    LocalMCP --> MCP
    RemoteMCP --> MCP
    WebUI --> WEB
    Rest --> API

    MCP --> Service
    CLI_ENTRY --> Service
    WEB --> Service
    WEB --> Projects
    API --> Service
    API --> Projects

    Service --> Store
    Projects --> Store
    Store --> Models

    Store --> Markdown
    Store --> ProjectManifest
    Store --> SQLite
    Store --> Vectors
    Store --> Meta

    Service -.-> Crypto
    Service -.-> Embeddings
    Service -.-> Scopes
    Service -.-> Audit
    Service -.-> Conflicts
    Service -.-> Archive
    MCP -.-> Access
    WEB -.-> Access

    Crypto --> Markdown
    Embeddings --> Vectors
    Audit --> SQLite
```

## Component Details

### 1. Entry Points

#### CLI (`cli.py`)
- Main command-line interface with `ele` command
- Main commands (partial list; `ele --help` has all): `add`, `search`, `forget`, `supersede`, `history`, `link`, `related`, `scope`, `sync`, `import`, `export`, `web`, `serve`, `onboard`, `doctor`
- `--vault` is a global flag and must appear before the subcommand
- Handles vault resolution, encryption unlocking, and user interaction
- Delegates to Service layer for core operations

#### MCP Server (`mcp_server.py`)
- Exposes vault over Model Context Protocol
- Supports stdio (local) and Streamable HTTP / SSE (remote) transports
- Wraps Service layer methods as MCP tools, including project bootstrap, handoffs, and decision proposals
- Local clients: Claude Desktop, Claude Code, Cursor, Windsurf, and other stdio MCP clients
- Remote clients: ChatGPT, Grok, Gemini, Perplexity, Copilot, DeepSeek, and other HTTPS MCP connectors
- HTTP and SSE require project-scoped OAuth or a bearer token bound to an active project and provider
- About 900+ lines: still a protocol wrapper, no longer a ~600 LOC stub

#### Web Server (`web.py`)
- Local web UI at `http://127.0.0.1:7477`
- Python stdlib `ThreadingHTTPServer`, plus runtime dependencies used by the rest of the product (`segno` for pairing codes, `bcrypt` / `cryptography` for auth and encryption)
- Optional password authentication via `web_auth.py`
- Dashboard covers memories, projects, import, Connect AI, Project Brain approvals, and the phone PWA
- Serves the REST API under `/api/v1`

### 2. Service Layer (`service.py`, `project_service.py`)

Core business logic methods:
- **recall**: Search memories with filters (query, source, type, scopes)
- **remember**: Add new memories with auto-supersession
- **forget**: Remove memories with conflict detection
- **scope**: Change memory scope tags
- **status**: Vault statistics and conflict reports
- **conflicts**: Find and manage contradictory facts
- **projects**: Create projects, grant or revoke assistant access, store handoffs, and hold AI-proposed decisions for human approval

Features:
- Scoped sharing enforcement (per-client visibility)
- Per-project assistant grants with instant revoke
- Auto-supersession of conflicting facts
- Read-only mode for restricted clients
- Audit logging integration

### 3. Storage Layer (`store.py`)

**MemoryStore** - Local-first storage with dual representation:

1. **Markdown files** (`notes/<id>.md`)
   - Source of truth, human-readable
   - YAML front-matter + body
   - Git-friendly, Obsidian-compatible
   - Optional encryption: `.md.enc` files

2. **Project manifest** (`projects.json`)
   - Projects, membership, assistant grants, handoffs, and review state
   - Encrypted vaults store `projects.json.enc`

3. **SQLite index** (`index.db`)
   - FTS5 full-text search
   - Fast queries for MCP server
   - Derived cache (rebuildable from markdown)
   - Optional: In-memory only for encrypted vaults

**Operations**:
- `add()`: Write markdown + update index
- `search()`: Query SQLite with optional semantic similarity
- `reindex()`: Rebuild index from markdown files
- `get()`, `update()`, `delete()`: CRUD operations

### 4. Data Model (`models.py`)

**MemoryItem** dataclass:
```python
@dataclass
class MemoryItem:
    content: str           # The memory text
    source: str            # claude, chatgpt, manual, etc.
    type: str              # fact, preference, project, etc.
    tags: list[str]        # User-defined tags
    scopes: list[str]      # Visibility compartments
    confidence: float      # 0.0-1.0
    created_at: str        # ISO-8601 timestamp
    source_ref: str        # Original conversation/export ID
    id: str                # Stable UUID
    content_hash: str      # For deduplication
    superseded_by: str     # ID of replacement memory
    superseded_at: str     # When superseded
```

### 5. Access control and optional features

#### Project grants and OAuth (`access.py`, `oauth.py`)
- Per-project read / write / conversation permissions for each assistant
- Instant revoke from the dashboard
- Remote HTTP MCP uses project-scoped OAuth or a bound bearer token
- Local stdio clients are wired through onboarding config

#### Encryption (`crypto.py`)
- **Threat model**: Protection at rest (stolen disk, leaked backup)
- **Algorithm**: XSalsa20-Poly1305 (libsodium SecretBox)
- **Key derivation**: argon2id with salt + params in `vault.json`
- **Behavior**: Encrypts markdown to `.md.enc`, removes plaintext index
- **Locked mode**: In-memory index with live decryption
- **Dependency**: `pynacl` (required)

#### Semantic Search (`embeddings.py`)
- **Model**: BAAI/bge-small-en-v1.5 (ONNX, ~30MB)
- **Storage**: Float32 vectors in SQLite index
- **Search**: Hybrid keyword (FTS) + vector similarity
- **Dependency**: Optional `fastembed` extra

#### Scoped Sharing (`scopes.py`)
- **Purpose**: Per-client memory compartments
- **Model**:
  - Memories have scope labels (empty = general)
  - Clients have grants (env var `ELESYNC_SCOPES`)
  - Visibility = intersection of memory scopes & client grant
- **Use cases**: Legal, health, personal vs. work compartments

#### Conflict Detection (`conflicts.py`)
- **Purpose**: Detect contradictory facts
- **Method**: Jaccard word overlap similarity (threshold-based)
- **Scope**: Flags `fact` types with high overlap but different values
- **Limitations**: Heuristic, not semantic understanding
- **Integration**: Auto-supersession for isolated pairs; dashboard review when assistants disagree

#### Audit Logging (`audit.py`)
- **Format**: JSON-lines (`audit.jsonl`)
- **Operations**: REMEMBER, RECALL, FORGET, SCOPE, STATUS, CONFLICTS
- **Properties**: Append-only, thread-safe, fail-open
- **Activation**: `ELESYNC_AUDIT=1` or `--audit` flag

#### Backup/Archive (`archive.py`, `backups.py`)
- **Format**: Versioned envelope with magic header
- **Structure**:
  - Header: plaintext metadata (count, encryption state)
  - Body: gzip + optional encryption
- **Features**: Self-describing, listable without passphrase
- **Commands**: `ele backup`, `ele restore`, `ele backup list`

### 6. Supporting Modules

#### Normalization (`normalize.py`)
- Import adapters for ChatGPT, Claude, Gemini, Grok, Copilot, Perplexity, DeepSeek, WhatsApp, and related exports
- Maps diverse export formats to MemoryItem schema
- Deduplication by content hash

#### Internationalization (`i18n.py`)
- English-only message catalog for user-facing strings
- `set_language` and `get_language` are no-op stubs kept for call-site compatibility; English is always used

#### USB Support (`usb.py`)
- Detect and handle vaults on removable drives
- Vault portability across machines

#### Onboarding (`onboarding.py`)
- Interactive setup wizard
- MCP client configuration (Claude Desktop, Claude Code, Cursor, Windsurf, and generic stdio config)
- Vault initialization

## Data Flow Examples

### Adding a Memory (CLI)
```
ele add "Prefers concise code reviews"
  ↓
cli.py: _resolve_vault() → get vault path
  ↓
cli.py: _store() → open MemoryStore
  ↓
service.py: remember() → normalize, validate
  ↓
store.py: add() → write notes/<id>.md + update index.db
  ↓
crypto.py (if encrypted) → encrypt to .md.enc
  ↓
embeddings.py (if semantic) → generate vector
  ↓
audit.py (if enabled) → log operation
```

### Recall via MCP
```
Claude Desktop: "What do you remember about this project?"
  ↓
MCP: recall / recall_project tool call
  ↓
mcp_server.py: apply project grant and scope filter
  ↓
service.py: recall() → apply scope filter
  ↓
store.py: search() → FTS5 query + optional vector similarity
  ↓
Return filtered MemoryItems as formatted text
```

### Cross-assistant handoff
```
Claude saves a project fact over local MCP
  ↓
EleSync writes notes/<id>.md and updates the project
  ↓
ChatGPT or Grok, if granted that project, recalls the same fact
  ↓
If two assistants write conflicting facts, conflicts.py surfaces both
  ↓
A dashboard admin keeps one version; revoke cuts the other assistant off immediately
```

### Conflict Resolution
```
Two memories: "Lives in Westbrook" vs "Lives in Portland"
  ↓
service.py: conflicts() → find similar facts
  ↓
conflicts.py: find_conflicts() → Jaccard similarity
  ↓
If isolated pair (exactly 2): suggest supersede
  ↓
User: ele supersede <id1> --by <id2>
  ↓
service.py: supersede() → mark old as superseded
  ↓
store.py: update() → write new metadata
```

## Configuration

### Environment Variables
- `ELESYNC_DIR`: Vault path (default: `~/EleSyncVault`)
- `ELESYNC_PASSPHRASE`: Encryption passphrase
- `ELESYNC_SEMANTIC`: Enable semantic search
- `ELESYNC_SCOPES`: Client scope grant
- `ELESYNC_WRITE_SCOPE`: Default write scope
- `ELESYNC_AUDIT`: Enable audit logging
- `ELESYNC_AUTO_SUPERSEDE`: Enable auto-conflict resolution
- `ELESYNC_PROJECT_ID` / `ELESYNC_PROJECT_PROVIDER`: Bind a remote MCP server to one project grant
- `ELESYNC_MCP_RESOURCE`: Public HTTPS `/mcp` URL required for remote OAuth

### Vault Structure
```
~/EleSyncVault/
├── notes/              # Markdown files (source of truth)
│   ├── <id1>.md
│   └── <id2>.md.enc   # Encrypted notes
├── projects.json      # Project manifest, grants, handoffs
├── index.db           # SQLite FTS5 index
├── meta.json          # Vault metadata
├── vault.json         # Encryption metadata
├── audit.jsonl        # Audit log (optional)
└── .obsidian/         # Optional Obsidian config
```

## Size and dependencies

The installable package is a multi-module Python application, not a stdlib-only
script. Current tree size is on the order of 24,000 lines of Python under
`elesync/`, including the dashboard server, project services, MCP tools, import
adapters, encryption, and OAuth.

Required runtime dependencies (`pyproject.toml`):

- `mcp[cli]` — Model Context Protocol server
- `pynacl` — vault encryption
- `bcrypt` — dashboard password hashing
- `cryptography` — TLS and related crypto
- `segno` — local phone-pairing codes

Optional: `fastembed` and `pillow` for semantic search.

## Testing

Comprehensive test suite in `tests/`:
- `test_vault.py`: Core storage operations
- `test_service.py`: Service layer logic
- `test_encryption.py`: Crypto functionality
- `test_scopes.py`: Scoped sharing
- `test_conflicts.py`: Conflict detection
- `test_web.py`: Web UI
- `test_mcp_auth.py`: MCP server auth
- `test_backup_*.py`: Backup/archive functionality
- Integration tests for end-to-end flows

## Design Principles

1. **Local-first**: No EleSync cloud database; the vault stays on disk
2. **Files as source of truth**: Human-readable markdown
3. **Small required dependency set**: MCP, encryption, auth, and pairing; semantic search stays optional
4. **Recoverability**: Index rebuildable from markdown
5. **Privacy**: Encryption at rest, scoped sharing, per-project grants
6. **Portability**: USB vaults, git-friendly notes
7. **MCP-native**: Standard protocol for AI clients
8. **Human approval**: AI-proposed decisions and procedures wait for a dashboard admin
9. **Testability**: Layered modules and a large regression suite
