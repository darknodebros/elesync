

[![EleSync MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/darknodebros/EleSync/badges/card.svg)](https://glama.ai/mcp/servers/darknodebros/EleSync)

# EleSync

<!-- mcp-name: io.github.darknodebros/elesync -->

## Your AI changes. Your memory shouldn't.

> **Free public beta.** EleSync is free to download and use while it is in beta.
> Expect rough edges, back up your vault, and please
> [report problems](https://github.com/darknodebros/elesync/issues).

EleSync gives you a private workspace that your AI tools can share.

[![Watch the 90-second EleSync demo](docs/media/elesync-demo-thumb.jpg)](https://elesync.dev/#demo)

**[▶ Watch the 90-second demo](https://elesync.dev/#demo)**: import your history, let Claude save a fact, catch a contradiction and hand the project to Grok. ([Video file on GitHub](docs/media/elesync-demo.mp4).)

When every AI assistant keeps a separate history, you repeat the same background,
preferences, decisions, and project details over and over. EleSync keeps the durable
context you choose in a local vault, then lets approved assistants use that context
with explicit project and scope boundaries.

Start a project with one assistant, continue it with another, and keep the context in
a folder you control.

```text
Your local vault
      ↓
Memories and imported history
      ↓
Projects, knowledge, tasks, decisions, and handoffs
      ↓
Approved AI assistants
```

No EleSync account, hosted cloud database, e-mail registration, telemetry, subscription,
or mandatory cloud sync is required.

Optional features can contact external services: connected assistants receive the context
you grant them, cloud summarization sends selected content to its provider, and optional
semantic search may download a model. Review the provider's privacy terms before use.

## The five-minute path

1. Install EleSync and choose a local vault.
2. Import or add memories, then create a project to organize them.
3. Connect an assistant and ask it to retrieve your project context.

EleSync stores notes and the search index locally. **Vaults are plaintext by default**;
optional at-rest encryption is available. Back up your vault, and use project boundaries,
scopes and read-only grants to limit assistant access. A connected assistant can read the
context you make available to it. Only a directly accessed loopback dashboard can run without a login.
Integrated phone tunnels require dashboard authentication and close if it is disabled.
HTTP and SSE MCP require project-scoped OAuth or a bearer token bound to an active
project and provider, even on loopback. HTTPS protects traffic but cannot grant access.
See [SETUP.md](SETUP.md) and [SECURITY.md](SECURITY.md) for details.

## Install

Every release on the [releases page](https://github.com/darknodebros/elesync/releases/latest)
has a Windows installer, Linux executables, and a Python package. Pick the path for your system.

### Windows: easiest path

Download `EleSync-Setup.exe` from the
[latest release](https://github.com/darknodebros/elesync/releases/latest), run it, and open EleSync.

The installer is not code-signed yet, so Windows SmartScreen may say "Windows protected
your PC". Choose **More info**, then **Run anyway**.

The installer asks where to keep the vault and visibly lists the AI assistants available
from **Connect AI** after installation:

```text
ChatGPT · Claude · Gemini · Grok · Perplexity · Copilot · DeepSeek
```

Claude Desktop is the optional local connection that can be pre-wired during installation.
Remote assistants require your authorization and a secure HTTPS connection, so the installer
does not silently configure them.

Portable zips of the app (`EleSync-windows.zip`) and the `ele` command (`ele-windows.zip`)
are attached to the same release if you prefer not to run an installer.

### Linux x86-64

Download `EleSync-linux` from the [latest release](https://github.com/darknodebros/elesync/releases/latest).
It is a standalone executable for Linux x86-64 with glibc 2.35 or newer (Ubuntu 22.04+, including compatible distributions).
No Python installation is required. ARM64 and musl-based distributions such as Alpine are not supported by this binary.

```bash
chmod +x EleSync-linux
./EleSync-linux
```

The launcher opens the local dashboard in your browser. For terminal use, download `ele-linux`:

```bash
chmod +x ele-linux
./ele-linux --version
./ele-linux web
```

Verify downloads against the release's `SHA256SUMS` before running them. For example, in a folder containing both Linux executables and `SHA256SUMS`:

```bash
grep -E '  (ele-linux|EleSync-linux)$' SHA256SUMS | sha256sum --check
```

### macOS, other systems, and Python users

Requires Python 3.11 or newer. Install from [PyPI](https://pypi.org/project/elesync/) with
[pipx](https://pipx.pypa.io/):

```bash
pipx install elesync
ele web
```

`python -m pip install elesync` works inside a virtual environment.
For a local MCP client, the installed `elesync` command starts the stdio server.
With uv, use `uvx --from elesync elesync`. EleSync is listed in the MCP Registry as
`io.github.darknodebros/elesync`.

### From source

```bash
git clone https://github.com/darknodebros/elesync.git
cd elesync
pipx install .
ele web
```

You can also use `pip install .` inside the clone.

## First import

From the dashboard:

1. Open **Import**.
2. Choose a supported file or drop it into the import area.
3. Review the detected format and privacy information.
4. For WhatsApp, filter by sender and approve only the messages you want to keep.
5. Save the full conversation or selected durable memories.
6. Open **Memories** to search what was imported.

Supported formats include:

```text
JSON · CSV · TXT · Markdown · ZIP · WhatsApp exports · Grok exports
```

Imports are local. Nothing becomes durable project knowledge until the user saves or approves it.

## First project

Open **Projects**, create a project, and give it a short purpose such as:

```text
Japan trip planning
Product launch
Biology assignment
EleSync workspace
```

Inside a project you can:

- Add existing memories
- Save knowledge sheets
- Track tasks
- Record decisions
- Leave AI handoffs
- Set AI read/write/conversation permissions
- Generate a project-specific local Claude connection

## Project Brain

**Before upgrading a shared vault**, back up the entire folder and update every writer. Opening existing reviews or structured handoffs with 1.24.93 upgrades the project manifest. Keep both hidden compatibility markers. [Read the migration and rollback guidance](docs/project-brain.md#upgrading-a-shared-vault).

Open **Projects → Project briefing** to see active handoffs, pending proposals, open tasks and approved procedures. **Project health** links directly to the records that need attention. Only a signed-in dashboard admin can approve a proposal or mark a checkpoint handled.

Try this in a connected assistant with project access.

> Start with project_bootstrap. Resume the active handoff using handoff_resume and check what changed. Show me the next open task and the evidence before continuing.

[Project Brain guide and local release-readiness pilot](docs/project-brain.md)

## First AI connection

### Claude Desktop: local project connection

From a project page, choose the Claude provider and select **Generate project connection**.
EleSync creates a command like:

```powershell
ele --vault "D:\notes" onboard --target claude-desktop --project PROJECT_ID --name elesync-project-a1b2c3d4
```

Run the command, restart Claude Desktop, and use the entry named:

```text
elesync-project-a1b2c3d4
```

This entry is project-bound. Memories saved through it are attached to the selected project.
It can coexist with a general `elesync` entry; remove or disable the general entry when you
need strict project-only visibility.

### ChatGPT, Gemini, Grok, and other remote assistants

Remote assistants require a public HTTPS origin and provider authorization. Use the **Connect AI**
page to generate the current setup instructions. EleSync will show:

- MCP server URL
- Secure authentication details
- Local server command
- Tunnel/reverse-proxy target
- Connection verification result

Do not use `127.0.0.1`, a private LAN address, or the dashboard port as a public provider URL.

## Mobile companion (PWA)

EleSync can be installed on a phone without a separate mobile app:

1. Start EleSync on your computer with `ele web`.
2. Open **Use on another device** in the dashboard.
3. Put your phone and computer on the same Wi-Fi network.
4. Open the displayed address on your phone.
5. Choose **Add to Home Screen** or **Install app**.

The computer must be running for live vault access. The PWA supports shared text and link capture,
encrypted offline drafts, automatic retry, and mobile imports. Do not expose the dashboard publicly
without HTTPS and a passcode.

## Common commands

```bash
ele web                         # open the local dashboard
ele doctor                      # check installation health
ele import memories.json        # import exported memories or notes
echo "I prefer dark mode" | ele import -
ele add "Prefer short answers with examples"
ele search "short answers"
ele sync                        # reconcile the local search index
ele summary                     # show a vault summary
```

Advanced commands cover encryption, backups, USB vaults, scopes, conflict resolution, HTTP serving,
and client wiring. See [SETUP.md](SETUP.md) for the full walkthrough.

## Troubleshooting

Run:

```bash
ele doctor
```

Common fixes:

- If the dashboard does not open, run `ele web` and copy the error.
- If an AI assistant cannot see memories, restart it after setup.
- If search looks stale, run `ele sync`; use `ele reindex` to rebuild the index.
- If an import looks wrong, keep the original export and check its source format.
- If a remote connector is rejected, verify HTTPS, the public `/mcp` URL, the tunnel target,
  and the authentication state in Connection Health.

## Documentation

- [Setup guide](SETUP.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Security policy](SECURITY.md)
- [Release process](RELEASING.md)
- [Changelog](CHANGELOG.md)

## Project status

EleSync is at **1.24.97** (1300 tests in the development suite). EleSync is in free public beta. The current product focus is stabilization:
bug fixing, UX polish, documentation, first-run completion, privacy clarity, and reliability.

## License

EleSync is proprietary software, free to use during the public beta. The
[EleSync Public Beta License](LICENSE) lets anyone download, install and run it
for personal or commercial use, read the source, and change their own copy.
Redistributing it, or publishing modified versions, needs written permission.

Historical versions of EleSync that were previously released under the MIT License remain governed by the licenses attached to those specific releases.
