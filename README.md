[![EleSync MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/darknodebros/EleSync/badges/card.svg)](https://glama.ai/mcp/servers/darknodebros/EleSync)
[![CI](https://github.com/darknodebros/elesync/actions/workflows/ci.yml/badge.svg)](https://github.com/darknodebros/elesync/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/darknodebros/elesync)](https://github.com/darknodebros/elesync/releases/latest)
[![PyPI](https://img.shields.io/pypi/v/elesync)](https://pypi.org/project/elesync/)
[![License](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

# EleSync

<!-- mcp-name: io.github.darknodebros/elesync -->

## Your AI changes. Your memory shouldn't.

> **Free & open-source (Apache-2.0).** EleSync is free to download and use,
> personally or commercially. Back up your vault, and please
> [report problems](https://github.com/darknodebros/elesync/issues).

EleSync is a private, local-first workspace your AI tools can share. Durable context lives in a folder you control, as plain Markdown files. Approved assistants can read and update that context with explicit project and scope boundaries.

![EleSync dashboard: ChatGPT finds a fact Claude saved, then EleSync flags a contradiction](docs/media/elesync-workflow.gif)

[![Watch the 90-second EleSync demo](docs/media/elesync-demo-thumb.jpg)](https://elesync.dev/#demo)

**[▶ Watch the 90-second demo](https://elesync.dev/#demo)**: import your history, let Claude save a fact, catch a contradiction and hand the project to Grok. ([Video file on GitHub](docs/media/elesync-demo.mp4).)

![EleSync Home: active project, connected assistants, and vault stats](docs/screenshots/dashboard-home.png)

![Project AI Access: choose which assistants can see each project](docs/screenshots/dashboard-project-access.png)

![Contradiction detection when two assistants disagree](docs/screenshots/dashboard-contradiction.png)

![Revoke one assistant and connect another without losing the project](docs/screenshots/dashboard-assistant-handoff.png)

When every AI assistant keeps a separate history, you repeat the same background,
preferences, decisions, and project details over and over. Start a project with one
assistant, continue it with another, and keep the context in a folder you control.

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

How the pieces fit together is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Why EleSync / How it compares

Built-in assistant memory stays inside one product. Most MCP memory servers store notes
for a single client. EleSync is the workspace those assistants share.

| | Built-in assistant memory | Typical MCP memory tools | EleSync |
| --- | --- | --- | --- |
| Where it lives | Vendor cloud, one assistant | Usually one local store for one client | Local encrypted notes and an in-memory search index |
| Switching assistants | Start over, or paste context by hand | Often tied to the client that wrote the notes | Start in Claude, continue in ChatGPT or Grok from the same project |
| Access control | Product-wide memory settings | Often all-or-nothing | Per-project read/write grants, with instant revoke |
| Conflicting facts | Easy to miss | Rarely surfaced | Contradiction detection across assistants |
| AI-proposed decisions | Written immediately | Usually written immediately | Human approval on the dashboard before a proposal becomes durable |

Start with `ele web` in an interactive terminal or open the desktop app. For a new empty
vault, create one owner username and a master password of at least 12 characters.
Unlock with that password and use the same credentials for dashboard sign-in.
Save and confirm the offline recovery key during setup. In the desktop app, choose **Copy recovery key**, save it separately in a password manager, then paste the saved key into the confirmation field. Clipboard history may retain a copy. Notes and project records are
encrypted at rest. The search index stays in memory. Usernames, file names and
operational metadata remain visible. Explicit exports may contain plaintext.
Custom templates in encrypted vaults use encrypted files with opaque filenames.
Dashboard uploads are parsed in memory. Private responses instruct browsers not to
store them. Old browser caches and audit logs may still contain prior data.
USB credential setup requires secure OS storage to save a password. The previous
plaintext opt-in is ignored. Use project boundaries, scopes and read-only grants to limit assistant access.

### Linux CLI sessions

In a private terminal, run `ele unlock session` and enter the master password once.
The default lifetime is 900 seconds. Use `ele unlock session --timeout 300` for five
minutes. Use `ele lock` to revoke the selected vault's CLI key early. For a custom
location, use the same `ele --vault PATH` prefix on every command.

This is opt-in for encrypted owner vaults on Linux with libkeyutils and a usable
kernel session keyring. Processes running as your user with access to that keyring
can use the unlocked key. Normal vault commands and local `ele web` startup can
reuse it. The timer never extends on use. Lock and expiry prevent future reuse.
Close running dashboards and connectors separately. Recovery, password changes
and separate archive passwords still require credentials. Unset
`ELESYNC_PASSPHRASE` before using sessions. No password is saved by this feature.

Terminal setup prints a copyable recovery key. Save it privately and clear your
terminal scrollback and clipboard history, including after interrupted setup.

### Upgrading an existing plaintext vault

Version 1.27.0 leaves old vaults in plaintext. Starting with 1.27.1, the dashboard
and interactive CLI require conversion before normal use. MCP and unattended
clients refuse plaintext vaults. Open the desktop app or run `ele web` locally.
Stop other copies of EleSync, pause file sync and allow space for several copies.
Authenticate as an existing administrator if prompted. Choose your new owner
password, save the offline recovery key and confirm it. Cancelling leaves the
vault unavailable to the new clients. Old software and separate copies remain readable.

EleSync encrypts an inventory of supported files and opens a separate restore
copy before replacing originals. It checks every source digest, note count,
project manifest and custom template. If interrupted after verification, reopen
the same vault with the migration password. Leave `.migration-pending` intact.
If a file changed, a link is present or the layout is unfamiliar, stop and preserve
the whole directory. Do not delete the vault or the pending backup.

After success, copy `.migration-backup` to secure offline storage. To restore,
copy that folder to another private location and open the copy as a vault with
the original migration credentials. The backup retains the original unlock
information after a later password reset. Sessions, prior accounts, tokens,
audit records, local settings and older managed archives are retired into
encrypted files under `legacy/`. They are not automatically reactivated.
Reconnect clients and review project access. Backups on the same drive cannot
protect against disk failure.

Cleanup removes supported plaintext files by name. It cannot erase old exports,
sync history, filesystem snapshots, browser caches or recoverable disk blocks.
Use full-disk encryption and review external copies separately.

### Recover an encrypted owner vault

Store the recovery key separately from the vault. Anyone with both can open it.
Use a private terminal without session recording. Close EleSync and its connectors first.

- Forgot the password? Run `ele recover` or choose recovery after a failed desktop unlock.
  Enter your recovery key, choose a new password, and save and confirm the replacement key.
- Lost the recovery key? Run `ele recovery-key` with your current password to replace it.
  This command also enrolls a pre-recovery encrypted owner vault.
- Restart EleSync, sign in with the same username and new password, and update any
  saved connector credentials. Dashboard sessions expire on reset. Revoke external
  grants separately if needed.

A reset changes the credentials protecting the vault key. It does not re-encrypt the
notes, revoke previously copied keys, or change historical backups. Old credentials
can still open matching old copies. Keep a complete backup including vault.json and
hidden files. A recovery key alone cannot reconstruct a lost vault or open a standalone
archive. With neither credential there is no remote reset.

## Try it in 60 seconds

These commands use the sample vault in this repository. Copy it first so the demo files stay unchanged.

```bash
git clone https://github.com/darknodebros/elesync.git
cd elesync
pipx install .
SAMPLE_VAULT="$PWD/ele-sample-vault"
cp -R examples/sample_vault "$SAMPLE_VAULT"
ele --vault "$SAMPLE_VAULT" reindex
ele --vault "$SAMPLE_VAULT" search "Python"
ele --vault "$SAMPLE_VAULT" web
```

`reindex` rebuilds search from the Markdown notes. The dashboard then opens at
`http://127.0.0.1:7477` with the five sample memories loaded. `--vault` is a global
flag, so it comes before the subcommand.

If EleSync is already installed from PyPI, skip the clone and `pipx install .` steps
and copy `examples/sample_vault` from a checkout, or point `--vault` at any folder of
EleSync notes.

## The five-minute path

1. Install EleSync and choose a local vault.
2. Import or add memories, then create a project to organize them.
3. Connect an assistant and ask it to retrieve your project context.

Only a directly accessed loopback dashboard can run without a login.
Integrated phone tunnels require dashboard authentication and close if it is disabled.
HTTP and SSE MCP require project-scoped OAuth or a bearer token bound to an active
project and provider, even on loopback. HTTPS protects traffic but cannot grant access.
See [SETUP.md](SETUP.md) and [SECURITY.md](SECURITY.md) for details.

## Install

Every release on the [releases page](https://github.com/darknodebros/elesync/releases/latest)
has a Windows installer, Linux and macOS executables, and a Python package. Pick the path for your system.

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

### macOS (Apple Silicon)

Download `ele-macos` and `EleSync-macos.zip` from the
[latest release](https://github.com/darknodebros/elesync/releases/latest).
These standalone builds target Apple Silicon. Intel Macs should use the Python install below.
No Python installation is required for the standalone binaries.

```bash
chmod +x ele-macos
./ele-macos --version
./ele-macos web
```

The GUI app is inside the zip:

```bash
unzip EleSync-macos.zip
open EleSync.app
```

The macOS builds are not notarized unless a release note says otherwise. If Gatekeeper
blocks the download, clear the quarantine flag after verifying `SHA256SUMS`:

```bash
xattr -d com.apple.quarantine ele-macos EleSync.app
```

Verify with `shasum -a 256` (macOS does not ship GNU `sha256sum`):

```bash
grep -E '  (ele-macos|EleSync-macos.zip)$' SHA256SUMS | shasum -a 256 --check
```

A Homebrew tap formula lives in `packaging/homebrew/elesync.rb`. After a maintainer
publishes the tap, install with `brew install elesync`. Until then, use the release
binaries or pipx.

### Other systems and Python users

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

### Docker Compose (self-host)

From a clone, set a dashboard password and start the stack. The vault is stored in a
named volume, and port 7477 is published on `127.0.0.1` only:

```bash
git clone https://github.com/darknodebros/elesync.git
cd elesync
ELESYNC_WEB_PASSWORD='choose-a-strong-password' docker compose up --build
```

Open `http://127.0.0.1:7477` and sign in as `admin` with that password. Keep the
Compose bind on loopback. Publishing `0.0.0.0:7477` would expose the dashboard on
the network; use TLS and a reverse proxy if you need remote access. See
[SETUP.md](SETUP.md) for bind, volume, and login details.

## First AI connection: local MCP

The first win is a local assistant on the same computer: Claude Desktop, Claude Code,
Cursor, Windsurf, or another MCP client that can launch a stdio server.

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

For Cursor, Claude Code, Windsurf, or Claude Desktop:

```bash
ele --vault ~/EleSyncVault connect cursor
ele --vault ~/EleSyncVault connect claude-code
ele --vault ~/EleSyncVault connect windsurf
ele --vault ~/EleSyncVault connect claude
```

Each command detects that client's MCP config on Linux, macOS, or Windows, backs up
any existing file, merges the EleSync server without removing other MCP servers, and
prints the restart step. Preview the change with `--dry-run`. Local stdio needs no
public URL, tunnel, or OAuth. `ele onboard` remains available for Claude Desktop
project-scoped entries.

## Remote assistants (HTTPS / OAuth)

[Set up ChatGPT and Claude login](docs/managed-connectors.md). Desktop packages include the connector runtime. Start it from AI collaborators and point your HTTPS proxy to the restricted gateway.

[Set up ChatGPT and Claude OAuth login](docs/managed-connectors.md) with one encrypted vault and separate project grants.

ChatGPT, Gemini, Grok, Perplexity, Copilot, DeepSeek, and other remote assistants are a
separate path. They require a public HTTPS origin and provider authorization. Use the
**Connect AI** page to generate the current setup instructions. EleSync will show:

- MCP server URL
- Secure authentication details
- Local server command
- Tunnel/reverse-proxy target
- Connection verification result

Do not use `127.0.0.1`, a private LAN address, or the dashboard port as a public provider URL.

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
- [Contributing](CONTRIBUTING.md)
- [Release process](RELEASING.md)
- [Changelog](CHANGELOG.md)

## Project status

For ChatGPT and Claude, open **Connect**, select an assistant and choose **Start with Tailscale Funnel**. This requires a signed-in Tailscale installation with Funnel permission. The gateway is public over HTTPS. The dashboard stays local. Authorize each assistant for its project once. To restart the gateway after unlocking this vault on this computer, select the restart checkbox before starting Funnel. Closing EleSync stops the gateway. **Stop connector** also clears the restart preference. Expired or revoked permissions may require a new sign-in.

EleSync is at **1.27.3** (1387 tests in the development suite). EleSync is free and open-source under Apache-2.0. The current product focus is stabilization:
bug fixing, UX polish, documentation, first-run completion, privacy clarity, and reliability.

## License

EleSync is licensed under the [Apache License 2.0](LICENSE).

Historical versions of EleSync that were previously released under the MIT License remain governed by the licenses attached to those specific releases. Earlier builds released under a previous EleSync license remain governed by the license attached to those specific releases.
