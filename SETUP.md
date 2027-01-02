# EleSync — Setup Guide
### Your AI changes. Your memory shouldn't.

---

EleSync is a private workspace for the projects, knowledge, and memories you want
your AI tools to share. Everything lives in a folder on your computer (or a USB
drive). No EleSync account. No hosted cloud database. No subscription.

**This guide works even if you've never used a terminal before.**
Windows, Linux, and Apple Silicon Macs can start from a downloaded app. Other
systems use Python. Most people finish the first project in under 10 minutes.

The product site is [https://elesync.dev/](https://elesync.dev/). Source and
releases live at [github.com/darknodebros/elesync](https://github.com/darknodebros/elesync).

---

## Before you start — what you need

| What | Where to get it | Free? |
|------|-----------------|-------|
| A Windows, Mac, or Linux computer | — | — |
| EleSync for your system | See **Install** below | ✅ |
| Optional: chat export files | From each AI app | ✅ |

> **Do I need an AI client?** No. EleSync works as a local workspace on its own.
> Connecting Claude Desktop or another assistant is the next step, when you want
> that assistant to use the same project context.

---

## How to open a terminal (the command box)

You'll type a few commands here. Don't worry — they're all copy-paste.

**Windows**
Press the **Windows key**, type **PowerShell**, click it.

**Mac**
Press **Cmd + Space**, type **Terminal**, press Enter.

**Linux**
Right-click the desktop → "Open Terminal", or press **Ctrl + Alt + T**.

A window with a blinking cursor appears. You're ready.

> **Pasting into the terminal:**
> Windows → right-click to paste.
> Mac / Linux → Cmd+V or Ctrl+Shift+V.

---

## PART 1 — Install and open your workspace

### Step 1 — Install EleSync

Pick the path for your system. Full download notes are also in the
[README](README.md#install).

**Windows: installer (easiest)**

1. Download `EleSync-Setup.exe` from the
   [latest release](https://github.com/darknodebros/elesync/releases/latest).
2. Run it and choose where to keep the vault.
3. Open EleSync. The dashboard is the workspace: memories, projects, import, and
   Connect AI.

The installer is not code-signed yet, so Windows SmartScreen may say
"Windows protected your PC". Choose **More info**, then **Run anyway**.

Portable zips (`EleSync-windows.zip` and `ele-windows.zip`) are on the same
release if you prefer not to run an installer.

**Linux x86-64: standalone binary**

Download `EleSync-linux` from the
[latest release](https://github.com/darknodebros/elesync/releases/latest).
No Python installation is required. ARM64 and musl-based distributions such as
Alpine are not supported by this binary.

```bash
chmod +x EleSync-linux
./EleSync-linux
```

For terminal use, download `ele-linux`:

```bash
chmod +x ele-linux
./ele-linux --version
./ele-linux web
```

Verify downloads against the release `SHA256SUMS` file before running them.

**macOS (Apple Silicon): standalone binary**

Download `ele-macos` from the
[latest release](https://github.com/darknodebros/elesync/releases/latest).
No Python installation is required. Intel Macs should use pipx below.

```bash
chmod +x ele-macos
./ele-macos --version
./ele-macos web
```

For the GUI app, download `EleSync-macos.zip`, unzip it, and open `EleSync.app`.
If Gatekeeper blocks an unsigned build, verify `SHA256SUMS` with
`shasum -a 256 --check`, then run `xattr -d com.apple.quarantine` on the files.

**Other systems and Python users**

Requires Python 3.11 or newer. Install from [PyPI](https://pypi.org/project/elesync/)
with [pipx](https://pipx.pypa.io/):

```bash
pipx install elesync
ele --version
ele web
```

If you prefer pip inside a virtual environment:

```
pip install elesync
```

A source checkout also works:

```bash
git clone https://github.com/darknodebros/elesync.git
cd elesync
pipx install .
```

> **See "ele is not recognized"?**
> Use `python -m elesync.cli` in place of `ele`. On macOS, `python3 -m elesync.cli`.

**Docker Compose (about 30 seconds)**

Self-host the dashboard with a persistent vault volume:

```bash
git clone https://github.com/darknodebros/elesync.git
cd elesync
ELESYNC_WEB_PASSWORD='choose-a-strong-password' docker compose up --build
```

The container creates the `admin` dashboard user from `ELESYNC_WEB_PASSWORD` on first start. Changing `ELESYNC_WEB_PASSWORD` later does not update an existing vault login; use `ele web adduser` to rotate it.
Open `http://127.0.0.1:7477` and sign in. Compose binds port 7477 to host
loopback only (`127.0.0.1:7477:7477`). The process inside the container listens
on `0.0.0.0` so Docker can forward traffic; EleSync therefore requires the
dashboard login. Do not publish the port on all interfaces unless TLS and a
proxy sit in front.

The vault lives in the `elesync-vault` volume. To keep it in a host folder
instead, replace the volume line in `docker-compose.yml` with
`./EleSyncVault:/vault`. Optional: set `ELESYNC_WEB_USER` or `ELESYNC_PORT`.

---

### Step 2 — Open the workspace

If the installer or Linux launcher did not already open it:

```
ele web
```

Your browser opens at **http://127.0.0.1:7477**. That address means "this
machine only". The dashboard is the workspace:

- **Home** — vault overview
- **Projects** — the unit of work assistants share
- **Memories** — searchable notes stored as Markdown
- **Import** — bring in AI exports and conversations
- **Connect AI** — local assistants first, remote assistants separately

Press **Ctrl + C** in the terminal to stop the dashboard.

> If port 7477 is busy, pick another: `ele web --port 8080`
> Don't want it to open a browser automatically? `ele web --no-browser`

`--vault` is a global flag and comes **before** the subcommand:

```
ele --vault /path/to/vault web
```

---

### Step 3 — Try the sample vault (optional, about a minute)

From a source checkout:

```bash
SAMPLE_VAULT="$PWD/ele-sample-vault"
cp -R examples/sample_vault "$SAMPLE_VAULT"
ele --vault "$SAMPLE_VAULT" reindex
ele --vault "$SAMPLE_VAULT" search "Python"
ele --vault "$SAMPLE_VAULT" web
```

The sample vault ships as Markdown notes only, so `reindex` builds the search
index before the first search.

---

### Step 4 — Create a project

Open **Projects**, create a project, and give it a short purpose such as
"Japan trip planning" or "Product launch".

Inside a project you can add memories, save knowledge sheets, track tasks,
record decisions, leave AI handoffs, and set which assistants may read or write.

Only a signed-in dashboard admin can approve an AI-proposed decision or
procedure. See [docs/project-brain.md](docs/project-brain.md).

---

### Step 5 — Import history (optional)

EleSync reads files you export from each AI. It accepts JSON, CSV, TXT, Markdown,
and ZIP archives. ZIP files are containers: EleSync safely imports only recognized
files inside them and skips account, billing, media, and unrelated files.

From the dashboard, open **Import**, drop the file, review the detected format,
and save only what you want to keep.

**ChatGPT**

1. Go to [chat.openai.com](https://chat.openai.com) → click your profile picture (top right)
2. **Settings** → **Data controls** → **Export data** → click **Export**
3. Wait for an email from OpenAI (usually a few minutes)
4. Download the ZIP file in the email → open it
5. Find the file called **`memory.json`** — that's what you need

**Claude**

1. Go to [claude.ai](https://claude.ai) → click your name (bottom left)
2. **Settings** → **Privacy** → **Export data**
3. Download the ZIP → open it
4. Find the file ending in **`_memory.json`**

**Grok**

1. Request your data export from Grok/xAI account settings or X data settings
2. Download and extract the ZIP archive
3. Find `prod-grok-backend.json` — this is the conversation export EleSync can read
4. Keep the other account, billing, and media files private; EleSync only needs the conversation JSON

**Gemini**

1. Go to [takeout.google.com](https://takeout.google.com)
2. Click **Deselect all** → then tick only **Gemini**
3. Click **Next step** → **Create export**
4. Wait for the email → download the ZIP → open it
5. Find the `.json` file inside the Gemini folder

**WhatsApp**

1. Open the WhatsApp chat you want to keep
2. Choose **More → Export chat → Without media**
3. Save the `.txt` file somewhere easy, such as Downloads
4. EleSync will show a privacy review before saving anything

WhatsApp exports may contain private messages from other people. EleSync does not upload them. You can save the full conversation or approve selected messages, with options to redact phone numbers, remove links, remove media-only messages, and limit the import to one sender.

CLI examples (replace the path with your file):

```
ele import "C:\Users\YourName\Downloads\memory.json" --source chatgpt
ele import "C:\Users\YourName\Downloads\claude_memory.json" --source claude
ele import "C:\Users\YourName\Downloads\gemini_memory.json" --source gemini
ele import "C:\Users\YourName\Downloads\prod-grok-backend.json" --source grok
```

Re-importing the same file is safe. EleSync skips duplicates.

Check the vault:

```
ele summary
ele search "project"
```

Your default vault is `EleSyncVault` in your home directory. Notes are plain
Markdown files.

---

### Vault encryption and encrypted backups

On the computer running EleSync, open **Vault → Vault security**. If needed,
choose **Set up dashboard sign-in**, create an administrator and sign in.
The Home encryption indicator opens the same controls. Phones and remote
sessions cannot change vault protection.

1. Pause folder sync. Close all other writers, including MCP servers, command
   line tools, older releases and external note editors. Current EleSync stores
   hold a shared lease. Older programs and other machines cannot be detected
   reliably. Keep a separate offline backup.
2. Choose **Encrypt this vault**. Confirm your dashboard password and save a
   unique vault passphrase of at least 12 characters in a password manager.
   EleSync cannot recover it. The app verifies an encrypted backup in the vault's
   backups folder, stages the conversion and checks a full reopen before swapping files.
3. **Lock vault** ends dashboard sessions and stops this dashboard. Reopen
   EleSync and enter the vault passphrase. Other devices and external copies
   must be secured separately. **Change passphrase** requires the old phrase.
   The new backup and vault use the new phrase. Earlier backups keep theirs.
4. **Create encrypted backup** makes a separate copy. **Decrypt vault** requires
   the current phrase and restores plaintext notes, projects and a disk index.
   CLI alternatives remain available with `ele encrypt` and `ele decrypt`.

Protection covers notes and the project manifest. Search uses a memory-only index
while encrypted. Templates, metadata, previous exports, backups, sync history
and deleted disk blocks can still contain plaintext. Use device encryption too.
The verification date records the last successful read-back at creation.
Copy the backup off the device for disaster recovery.

If maintenance is interrupted, stop all clients and preserve the entire directory,
including hidden files. A remaining `.vault-transition` blocks reopening.
Do not delete the marker or merge folders manually. Restore the verified
`.eleb` archive into a fresh vault with `ele --vault NEW_FOLDER restore BACKUP_FILE`.
Check counts and project permissions before reconnecting clients. Protect the
destination before use and retain the original until recovery is verified.

> Using an encrypted vault? `ele web` will ask for your passphrase before
> it starts, then decrypts on the fly — your memories are never written unencrypted.

---

### Password-protect the dashboard

If you're on a shared computer or exposing the dashboard to your local network,
add a login:

```
ele web adduser yourname
```

You'll be asked to set a password. From now on, the web UI requires login.

Want a read-only account for someone who should browse but not edit?

```
ele web adduser viewer_name --role viewer
```

To manage accounts:

```
ele web listusers
ele web removeuser viewer_name
```

Direct loopback use can omit dashboard login. Create a user before enabling a
phone tunnel.

---

### Phone PWA notes

EleSync can be installed on a phone without a separate mobile app:

1. Start EleSync on your computer with `ele web`.
2. Open **Use on another device** in the dashboard.
3. Put your phone and computer on the same Wi-Fi network.
4. Open the displayed address on your phone.
5. Choose **Add to Home Screen** or **Install app**.

- The computer hosting EleSync must be running for live data.
- If you save a memory while the phone is temporarily disconnected, EleSync keeps an encrypted offline draft in that browser and retries it when the connection returns.
- Use the command menu (`Ctrl+K`) and choose **Clear offline drafts** if you want to remove drafts from that phone.
- Shared text, links, and titles open in EleSync's Save Something screen for review before saving.
- Do not use an unprotected public URL. Use a dashboard passcode and HTTPS for access outside your private network.

Open **Use on another device** after adding a user with `ele web adduser yourname`. Use its HTTPS phone-pairing tunnel, or supply `--tls-cert` and `--tls-key` when starting `ele web --host 0.0.0.0`. Direct network access requires TLS by default.

---

## PART 2 — Connect a local assistant (first win)

Local MCP is the first connection to make. Claude Desktop, Claude Code, Cursor,
Windsurf, and other clients on the same computer can launch EleSync as a stdio
server. No public URL, tunnel, or OAuth is required.

### Claude Desktop

From a project page, choose Claude and select **Generate project connection**.
EleSync creates a command like:

```powershell
ele --vault "D:\notes" onboard --target claude-desktop --project PROJECT_ID --name elesync-project-a1b2c3d4
```

Run the command, **fully quit and restart Claude Desktop**, and use the named
`elesync-project-…` entry.

A general one-command setup is also available:

```
ele onboard
```

Then restart the AI client so it picks up the new MCP server.

For a local coding assistant, wire the client in one command:

```
ele --vault ~/EleSyncVault connect claude
ele --vault ~/EleSyncVault connect claude-code
ele --vault ~/EleSyncVault connect cursor
ele --vault ~/EleSyncVault connect windsurf
```

EleSync finds the client's MCP config file, writes a timestamped backup if the
file already exists, and merges the EleSync server without removing other MCP
servers. Use `--dry-run` to preview the change. `--vault` is a global flag, so
it comes before `connect`. Restart the client afterwards.

Ask the assistant to retrieve the project context. Local stdio clients stay
unchanged when you later add remote connectors.

---

## PART 3 — Remote assistants (HTTPS / OAuth)

ChatGPT, Grok, Gemini, Perplexity, Copilot, and DeepSeek are a separate path.
They need a reachable HTTPS address and provider authorization. Do this after
the local workspace and local MCP connection already work.

Use **Connect AI** in the dashboard, or the connector helper:

```
ele connect chatgpt --allowed-host your-tunnel-or-domain.example
ele connect grok --allowed-host your-tunnel-or-domain.example
ele connect gemini --allowed-host your-tunnel-or-domain.example
```

EleSync will print:

- the server URL to paste into the AI client;
- the Bearer token the AI client must use;
- the `ele serve --transport http ...` command to keep running on your computer.

Before running the generated server command, set `ELESYNC_PROJECT_ID` to the project ID
and `ELESYNC_PROJECT_PROVIDER` to the provider with an active grant in Projects → AI Access.
For instance, in PowerShell, replace the placeholder with your full project ID.

```powershell
$env:ELESYNC_PROJECT_ID = "<project-id>"
$env:ELESYNC_PROJECT_PROVIDER = "chatgpt"
```

A generated bearer token is displayed once. Save it in your password manager.
EleSync stores only a SHA-256 verifier for generated high-entropy tokens.
Connecting another client shows the server URL and asks you to reuse the saved
token. If you lose it, select **Replace token** or use `ele auth generate-token --force`.
Update each client that used the old token. Rotate older plaintext configuration
tokens before relying on verifier-only storage.

A static token is shared by clients using the same configuration. Use project-scoped
OAuth for independent client grants. Removing or rotating a static token requires
reconnecting MCP sessions. Neither mTLS nor `--insecure` waives authorization.

Do not use `127.0.0.1`, a private LAN address, or the dashboard port as a public
provider URL. Use a tunnel or reverse proxy that points back to the local EleSync
server.

---

## PART 4 — Install on a USB drive (take the vault anywhere)

Want the workspace on a USB stick so you can plug it into another computer?
This is for you.

### What you need

- A USB drive (any size — even a 1 GB drive is more than enough)
- EleSync installed (encryption is included in the base install)

### USB Step 1 — Plug in your USB drive

Plug in the drive. Note its path:

| System | What to look for | Example |
|--------|-----------------|---------|
| **Windows** | The letter shown in File Explorer | `E:\` or `F:\` |
| **Mac** | The name under /Volumes | `/Volumes/MyUSB` |
| **Linux** | Usually under /media or /mnt | `/media/yourname/MyUSB` |

Not sure? Run this to see all connected drives:

```
ele usb list
```

### USB Step 2 — Set up the encrypted vault on the drive

Run this (replace the path with your actual drive path):

```
ele usb install /Volumes/MyUSB
```

```
ele usb install E:\
```

You'll be asked to **choose a passphrase**. This encrypts everything on the drive —
**if the drive is ever lost or stolen, nobody can read your memories without this passphrase.**

> **Don't forget this passphrase.** There is no recovery — that's what makes it secure.
> Write it down somewhere safe if you need to.

When it finishes you'll see:

```
✅  Vault created:   /Volumes/MyUSB/EleSyncVault
   Encrypted:      yes (XSalsa20-Poly1305 + argon2id)
   Launcher:       /Volumes/MyUSB/RUN_ME.py
   README:         /Volumes/MyUSB/ELESYNC_README.txt
```

Two files are now on your drive:
- **`RUN_ME.py`** — run this on any new machine (see USB Step 4)
- **`ELESYNC_README.txt`** — plain-English reminder of all commands

### USB Step 3 — Import onto the drive

Same as Part 1, but with `--vault` pointing at the USB:

```
ele --vault /Volumes/MyUSB/EleSyncVault import "~/Downloads/memory.json" --source chatgpt
ele --vault /Volumes/MyUSB/EleSyncVault summary
```

### USB Step 4 — Connect to your AI client on this machine

```
ele usb attach /Volumes/MyUSB
```

Enter your passphrase. Then restart your AI client. Done.

### USB Step 5 — Before unplugging

**Always run this before removing the drive** — it disconnects Claude
so it doesn't show an error when the drive is gone:

```
ele usb detach /Volumes/MyUSB
```

Or detach and eject in one go:

```
ele usb detach /Volumes/MyUSB --eject
```

### USB Step 6 — Using the drive on a different computer

On any computer with EleSync installed:

1. Plug in the drive
2. Open a terminal
3. Run:

```
python /Volumes/MyUSB/RUN_ME.py
```

(Replace the path with your drive's actual path — on Windows: `python E:\RUN_ME.py`)

---

## Quick reference — all the commands

### Everyday commands

| What you want to do | Command |
|---------------------|---------|
| Open the workspace | `ele web` |
| See the vault summary | `ele summary` |
| Search | `ele search "keyword"` |
| Add a memory manually | `ele add "I prefer dark mode" --type preference` |
| Import a new export file | `ele import ~/Downloads/memory.json --source chatgpt` |
| Rebuild search from Markdown | `ele reindex` |
| Check everything is working | `ele doctor` |

`--vault` always comes before the subcommand: `ele --vault /path/to/vault search "keyword"`.

### USB commands

| What you want to do | Command |
|---------------------|---------|
| See connected drives | `ele usb list` |
| Set up a USB vault | `ele usb install /path/to/drive` |
| Connect USB to Claude | `ele usb attach /path/to/drive` |
| Disconnect before unplugging | `ele usb detach /path/to/drive` |
| Check USB vault status | `ele usb status /path/to/drive` |
| Safe-eject | `ele usb eject /path/to/drive` |
| Set up on a new machine | `python /path/to/drive/RUN_ME.py` |

---

## Something's not working?

**"ele is not recognized" / "command not found"**
→ Use `python -m elesync.cli` instead of `ele` for every command.

**Claude says it doesn't know anything**
→ You probably just closed the window. **Fully quit Claude** (Cmd+Q on Mac,
or tray icon → Quit on Windows) then reopen it.

**Wrong passphrase / can't unlock USB vault**
→ Make sure you're typing the exact passphrase you set during `ele usb install`.
There is no reset — that's what keeps it secure.

**Saving says "vault requires recovery"**
→ A project save was interrupted and the files changed before EleSync could
finish it. Nothing was deleted, and searching, browsing and backups still work,
but saves are blocked until you follow the
[vault recovery guide](docs/vault-recovery.md) to keep or drop that memory.

**Not sure what's wrong**
→ Run `ele doctor` — it checks everything and tells you in plain words what to fix.

**Still stuck?**
→ Open an issue at [github.com/darknodebros/elesync/issues](https://github.com/darknodebros/elesync/issues)
and paste the output of `ele doctor`.

---

## Your data — what's where

```
~/EleSyncVault/            ← your local vault (home computer)
  notes/                   ← one .md file per memory — plain text, readable in any editor
  projects.json            ← project manifest
  index.db                 ← search index (auto-rebuilt, safe to delete)
  vault.json               ← only present if encrypted

/Volumes/MyUSB/            ← your USB drive
  EleSyncVault/            ← same layout as above, always encrypted
  RUN_ME.py                ← one-command setup for new machines
  ELESYNC_README.txt       ← plain-English reference
```

Everything durable is plain Markdown (plus the project manifest). You can open,
read, and edit notes in any text editor. Nothing is sent anywhere unless you
connect an assistant or turn on an optional external feature.

---

*EleSync is licensed under the [Apache License 2.0](LICENSE).*

### Remote MCP credentials and mTLS certificates

`ele auth revoke` removes the configured verifier or legacy bearer token.
A running server that was started with bearer authentication rechecks that
configuration for each request and protected tool call. An `ELESYNC_TOKEN`
environment variable takes precedence; removing the stored token does not revoke
a token held in a running process's environment. Likewise, an `auth_token`
passed directly to `build_server` remains valid for that server's lifetime.
Stop the affected server and remove or rotate these credentials in its launch
environment or application configuration. HTTP and SSE refuse startup without scoped credentials or an OAuth resource. mTLS and
OAuth grant revocation are independent of the stored bearer token.

For a new mTLS certificate, use `ele auth setup-mtls --host NAME` and repeat
`--host` for every DNS name or IP address clients actually use. Without `--host`,
the certificate covers `localhost`, `127.0.0.1`, and `::1`. Distribute the CA
certificate and client certificate and key securely to each authorized client.
Clients must validate the server name and CA.

### Remote OAuth sign-in (`ELESYNC_MCP_RESOURCE`)

OAuth sign-in for remote AI clients only works when `ELESYNC_MCP_RESOURCE` is
set to the public HTTPS address of your MCP endpoint, ending in `/mcp` (for
example `https://my-machine.example.ts.net:8443/mcp`). Set it in the
environment of both `ele web` and `ele serve --transport http`, then restart
them. Without it, OAuth is switched off: sign-in fails with "OAuth is not
configured on this server" and existing OAuth tokens are refused.

Upgrading from 1.24.81 or earlier? Tokens issued before 1.24.82 must be
replaced: reconnect each client after setting the variable. See
[docs/oauth-private-migration.md](docs/oauth-private-migration.md) for every
step and a troubleshooting table.


### Dashboard access

Direct loopback use can omit dashboard login. Create a user with
`ele web adduser <username>` before enabling a phone tunnel. Removing the last
account stops the integrated tunnel even when idle. A password reset invalidates
existing dashboard sessions for that account. The network override only affects TLS.

For a separate reverse proxy, configure dashboard login first and preserve the
external Host or set forwarding headers. A proxy that strips all forwarding
headers and rewrites Host to localhost is indistinguishable from a local client.
EleSync cannot stop independently launched proxies.
