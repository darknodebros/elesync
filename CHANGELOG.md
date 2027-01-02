# Changelog

All notable changes to EleSync are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.27.3] - 2027-01-02

### Added

- Start a shared ChatGPT and Claude gateway from the desktop dashboard with Tailscale Funnel. Optionally restart it after unlocking the same vault on the same computer. Stop connector disables automatic restart.
- On Linux with a session keyring, use `ele unlock session` for time-limited CLI access and `ele lock` to clear it.

### Fixed

- Stop the managed gateway when EleSync closes or a connector worker fails. Show recent assistant activity separately from gateway status.
- Handle dashboard HEAD requests, clarify terminal setup and recovery-key scrollback guidance, and improve local unlock errors for damaged vault metadata.

## [1.27.2] - 2026-12-31

### Fixed

- Desktop setup, vault migration and password recovery now show a selectable recovery key with Copy and Paste buttons. You can retry confirmation without starting over. Save the key separately before confirming. Clipboard history may retain a copy.

## [1.27.1] - 2026-12-29

### Security

- Require local migration of recognized plaintext vaults before dashboard, CLI and MCP use. Verify an encrypted restore before cleanup and resume interrupted conversions. See the [upgrade instructions](README.md#upgrading-an-existing-plaintext-vault).

### Changed

- Updated the Homebrew formula template to the published 1.27.0 macOS and Linux binaries and their SHA-256 digests. The bundled connector runtime is unchanged.

## [1.27.0] - 2026-12-29

### Added

- Encrypted owner setup and offline recovery for new vaults. Existing plaintext vaults are not automatically migrated.
- ChatGPT and Claude project OAuth login with bundled desktop connector workers and an optional POSIX CLI supervisor. See [setup](docs/managed-connectors.md).
- Project grant attribution, scoped recall auditing and consistent project denial errors. The connector uses the provider from the grant when saving memories.

### Fixed

- Pre-launch audit ES-01 through ES-26: Docker dashboard user creation matches exact usernames, bcrypt accepts long passwords without breaking existing hashes, macOS archives keep bundle symlinks and notarize the CLI, ZIP imports stream bounded decompressed bytes, Homebrew hashes match the published 1.26.1 release, dashboard CSP no longer allows inline scripts, MCP proxy/OAuth/rclone/Gemini/tunnel/REST/auth hardening, website favicon/robots/sitemap/version copy, and related packaging metadata.

## [1.26.1] - 2026-12-24

EleSync 1.26.1 is a security and reliability patch for the dashboard, CLI, MCP wiring, packaging, and release workflow.

### Fixed

- `ele web` reports a busy port, missing TLS files, and a file-as-vault path without a raw traceback, and closes the vault store if startup fails.
- Dashboard sign-in throttling is keyed by client IP and username, refuses to evict active lockouts, and rate-limits username flooding from one address.
- `/api/connect/verify` blocks private, loopback, link-local, reserved, and multicast destinations by default, and strips Bearer tokens on non-HTTPS URLs.
- Dashboard and login responses send baseline security headers, a Content-Security-Policy that matches the current HTML/JS/CSS, and a generic `EleSync` Server header.
- `ele web` handles `SIGTERM` through the normal shutdown path, prints bracketed IPv6 URLs, and cancels the browser-open timer on exit.
- `ele doctor` checks `index.db` with `PRAGMA quick_check`, warns when port 7477 is already bound, and survives malformed or non-UTF-8 client configs.
- Encrypted `ele web` startups refuse to run without PyNaCl, reject missing vault metadata, and verify the derived key before serving.
- MCP config writes refuse to overwrite corrupt files unless `--force` is set, write atomically with owner-only permissions, and keep timestamped backups.
- USB attach stores passphrases in the OS credential store when available, requires an explicit opt-in before writing a plaintext fallback, and understands the supported client config schemas.
- Dashboard user files, session files, and API keys take a cross-process exclusive lock and create temp files with owner-only permissions.
- The CLI prints concise operational errors, including vault-index recovery guidance, unless `--debug` or `ELESYNC_DEBUG=1` is set.
- Share-target payloads are capped, and unused OAuth client registrations are pruned before the 128-client limit rejects a new client.
- Companion tunnel startup no longer holds its lock during the public-URL poll, and documents the trust-on-first-use SSH host-key trade-off.
- The Homebrew formula guards Linux Intel vs ARM, Docker installs from the lockfile, logout cookies keep `Secure` on HTTPS, and Windows USB eject reports PowerShell failures.
- The Home hero in the default Cosmic theme shows the gold elephant again, and the live knowledge graph is restored behind the active-project card.
- The installable app now ships explicit 192×192 and 512×512 PNG icons, including maskable copies, so Chromium and Brave can install EleSync instead of showing a letter fallback.

### Security

- Pairing QR generation switched to zero-dependency `segno`, removing Pillow from the core install and standalone binaries.
- Release workflow permissions default to `contents: read`, with `contents: write` limited to the jobs that create, upload, or publish a GitHub Release.
- Ruff now targets Python 3.11 to match `requires-python`.

## [1.26.0] - 2026-12-24

EleSync 1.26.0 ships Apple Silicon macOS builds, one-command MCP client wiring, Docker Compose self-hosting, and a visual refresh of the dashboard and website.

### Added

- Apple Silicon macOS release builds (`ele-macos`, `EleSync-macos.zip`) in the release workflow, with a smoke test, portable SHA-256 checksums, and a Homebrew formula at `packaging/homebrew/elesync.rb`.
- Docker Compose files for self-hosting the dashboard on loopback with a persistent vault volume.
- `ele connect` now wires Claude Desktop (`claude`), Claude Code (`claude-code`), Cursor, and Windsurf in one command. It detects the client MCP config on Linux, macOS, and Windows, writes a timestamped backup, merges the EleSync server without removing other MCP servers, and supports `--dry-run` plus the global `--vault` flag.

### Changed

- Website, README, and security notes now describe EleSync as free and open-source under Apache-2.0. Public-beta banners, download CTAs, and stale Connect-release notices are removed.
- Removed unused Windows code-signing attribution from the website, README, setup guide, security notes, and GitHub Release notes. Current releases are unsigned; verify downloads against `SHA256SUMS`.
- Local web dashboard: Home shows the active-project card, the sidebar is 204px so labels stay on one line, Memories cards span the row with ellipsis previews, Home collaborators collapse behind Connect, the theme switch names Graphite and Violet, mobile project tabs stay on one scrolling row, and empty Home and Graph states offer Import and New project.
- elesync.dev: styled security advisory, mobile header with a visible Download button, a real Home screenshot, product-frame demo poster and OG image, wrapped mobile commands, and self-hosted Geist.
- README screenshots were refreshed, including the Home screenshot, AI Access screenshot, and product-frame demo thumbnail.

### Fixed

- Windows OAuth client registration no longer crashes when several processes initialize the shared `.oauth.lock` file at the same time. The lock helper waits until the lock byte exists instead of writing into a range another process already holds.

### Security

- Pillow 13.0.0 still has no patched release for CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9. CI continues to ignore only that advisory until Pillow 13.1.0 ships.

## [1.25.0] - 2026-12-24

EleSync 1.25.0 is the Apache-2.0 public launch.

### Changed

- License: EleSync is now released under the Apache License 2.0. Historical versions previously released under the MIT License, and public-beta builds previously released under the EleSync Public Beta License, remain governed by the licenses attached to those specific releases.
- README: added a workflow GIF, dashboard screenshots, comparison notes, a 60-second sample-vault quickstart, and a local MCP path separate from remote HTTPS/OAuth setup.
- SETUP, architecture notes, contributing guide, and issue templates were refreshed for the public launch.
- Package metadata now points Homepage at https://elesync.dev/ and ships the Apache-2.0 license.

### Security

- Raised the locked CI dependency `docutils` to 0.23.2 so dependency audits clear CVE-2026-144963 and CVE-2026-144966.
- Pillow 13.0.0 still has no patched release for CVE-2026-137940. CI ignores only that advisory until Pillow ships a fix. EleSync does not call Pillow ImageMath.

## [1.24.97] - 2026-12-15

### Security

- Require dashboard login for network access and shut down managed tunnels on loss of authentication. Reload account changes and reject stale session cookies.
- Report public bind addresses and tunnel hostnames when refusing startup. The `--insecure` flag cannot disable authentication.
- Require project-scoped credentials for HTTP and SSE MCP on every interface. Existing bearer deployments must configure a project and provider grant as described in SETUP.md.

## [1.24.96] - 2026-12-14

### Fixed

- The packaged dashboard now generates Claude Desktop setup commands using the bundled CLI so an older installation on PATH cannot take precedence. On Windows, a missing bundled CLI prompts you to repair the installation.

### Changed

- Updated development dependencies to Ruff 0.17.7 and httpx2 2.18.1.

## [1.24.95] - 2026-12-14

### Changed

- Updated pip to 26.3.1 in CI and release builds. Both dependency audits still use pip-audit 2.10.1.

## [1.24.94] - 2026-12-12

### Security
- Switching vaults now only works from a browser on the computer that runs
  EleSync, and only for an administrator. Before, any signed-in user with
  write access could point the dashboard at another folder on disk through
  the phone link, a tunnel or a LAN address, including an unencrypted vault.
  First-run setup can no longer move the vault from a remote browser either.
- `ele serve --transport http --allowed-host <host>` now starts when OAuth is
  configured (`ELESYNC_MCP_RESOURCE=https://<host>/mcp`). OAuth-only setups
  no longer need a full-access static Bearer token next to OAuth.

## [1.24.93] - Release candidate

### Upgrade notice
- Back up your vault and update every writer before opening projects with
  reviews or structured checkpoints. EleSync upgrades those manifests to
  format 3. Keep both hidden version markers with the vault. Versions
  1.24.91 and 1.24.92 will refuse writes and may report a recovery error.
  See [Project Brain](docs/project-brain.md) before migrating or rolling back.

### Changed
- Project briefing puts active handoffs, pending reviews and open tasks first.
  Health findings open the relevant checkpoint or governed record.
- Signed-in admins can mark a reviewed handoff handled. The original checkpoint
  and acknowledgement remain available, and linked tasks stay unchanged.
- Job approval checks the named sign-off account. A run ID accepts identical
  retries and refuses a different outcome for the same job definition.
- Backup merges roll back on failed publication. Unsupported project manifests
  block writes and checkpoint history is protected from individual deletion.

## [1.24.92] - 2026-12-10

### Added
- `project_bootstrap` gives MCP clients a read-only project briefing with a snapshot revision,
  visible current memories, open tasks, and references to saved project documents.
  Existing decision documents carry an unknown approval status.
- The dashboard and installed PWA can open the same revisioned project briefing from the
  project screen. The briefing is fetched live and stays out of the offline cache.
- MCP clients can propose decisions for a signed-in dashboard admin to approve or reject.
  The project briefing reports approval and the reviewer. Prior decisions stay in history.
  Use the decision-review build for this vault after recording approvals. Older builds can omit
  review metadata when they rewrite the project manifest.
- MCP clients can save and resume structured handoff checkpoints with progress, blockers,
  and evidence IDs. The PWA shows checkpoints and flags changes to the saved project view.
- MCP and the PWA can apply authorized briefing deltas. A new snapshot is returned when
  cursors expire, the server restarts, or the reader's access changes.
- Project health checks highlight overdue reviews, missing procedures, possible memory conflicts,
  incomplete checkpoints, and recent lookup failures.
- SOPs and recurring job definitions use the existing human approval workflow. A local
  release-readiness pilot demonstrates the workflow with a named sign-off.

### Changed
- Project search terms and saved document titles are omitted from MCP audit entries.

## [1.24.91] - 2026-12-10

Phone pairing is reliable again when a second copy of EleSync is left running.

### Fixed
- On Windows, a second EleSync dashboard could quietly share port 7477 with the app, so the
  phone's requests landed on either one at random and pairing failed. The dashboard now claims
  its port for itself; a second copy refuses to start instead.

## [1.24.90] - 2026-12-10

The dashboard goes back to its previous look.

### Changed
- Restores the dashboard colours, Home layout, sign-in page and graph from 1.24.88, undoing
  the "Gallery" redesign in 1.24.89. The installed web app's offline cache moves to v73 so
  phones and desktops pick up the restored look.

## [1.24.89] - 2026-12-09

A new look for the dashboard: "The Gallery".

### Changed
- The default dashboard theme is now The Gallery: oxblood walls and panels, paper-white
  object labels that say what each project or memory is, who it came from and when, and one
  brass accent for the main action, the current tab and anything new. Classic stays available.
- Home now leads with what EleSync knows: the title says so, and your projects come first,
  each with a count and a bar sized against the largest one.
- Memories saved since your last visit carry a "New" tag until you open them.
- The knowledge graph sits on a plain wall in the new theme, and the sign-in page matches it.
- The installed web app's offline cache moves to v72 so phones and desktops pick up the new look.

## [1.24.88] - 2026-12-09

A new demo video, and the `ele demo` command is gone.

### Removed
- The `ele demo` command, its presenter keys and the `/api/demo` endpoints. It existed only
  to record the demo video and wrote scripted, made-up data into a vault.

### Changed
- The demo video is re-recorded in the current graphite theme (90 seconds), keeping the real
  Claude Desktop and Grok conversations.

### Added
- Sharing elesync.dev now shows a preview card with the demo thumbnail, and the README opens with a clickable video thumbnail.

## [1.24.87] - 2026-12-09

A 2-minute demo video.

### Added
- A 2-minute captioned demo video: import your AI history, let Claude save a fact, watch ChatGPT
  find it, catch a contradiction, revoke an assistant and hand the project to Grok. Watch it on
  [elesync.dev](https://elesync.dev/#demo) or
  [on GitHub](https://github.com/darknodebros/elesync/blob/v1.24.87/docs/media/elesync-demo.mp4).

## [1.24.86] - 2026-12-09

A new Windows installer and a full website.

### Changed
- The elesync.dev website is now a full guide in the app's look: what EleSync does, how it works,
  every feature, the three ways to connect assistants, install steps for each platform, a
  first-ten-minutes walkthrough, privacy details and an FAQ.
- Windows installer: a new look that matches the app, with warm graphite, the gold elephant, serif
  titles, sharp images at every display scaling, and plainer wording on each page. The memories
  folder is now asked for after the program folder, and its button says Install. EleSync.exe and
  the installer get the gold icon. Upgrades, silent installs, install paths and uninstall work as
  before.

## [1.24.85] - 2026-12-07

Dependency and build-tooling updates.

### Changed
- Updated the bcrypt and httpx2 dependencies and the GitHub Actions used to build releases.

## [1.24.84] - 2026-12-06

A new look and a galaxy knowledge graph.

### Changed
- New default look: warm graphite and brass, with a serif display face, flat surfaces, sentence-case
  labels and clearer hover, focus, empty and loading states. The classic violet theme is still available.
- The knowledge graph is now a galaxy: nebula clouds, a tilted star band with a dust lane, twinkling
  flared stars, lens flares on the busiest projects and memories, glowing links with flowing light,
  comet-tailed pulses and a targeting reticle on the selected memory. Reduced motion holds it still.
- On phones, rows of filters, tabs and graph controls scroll sideways instead of wrapping.

### Fixed
- Closing the memory detail panel when it was already closed no longer moves keyboard focus.
- Type checking `file_lock.py` on Windows no longer reports the POSIX `fcntl` branch.

## [1.24.83] - 2026-12-06

Fixes for the 1.24.82 public beta candidate. Windows users of 1.24.82 should upgrade:
the first save into a project could lock the whole vault.

### Fixed
- Windows: a project-scoped save no longer locks the user out of the whole vault. The
  save flushed its files through read-only handles, which Windows refuses (EBADF);
  recovery then failed the same way and left a journal that blocked every later call.
- Encrypted vaults no longer decrypt and re-embed every note on every call. Only notes
  changed on disk since the last call are read again, and an unreadable note or a
  sync-conflict copy is logged and skipped instead of making the vault unusable.
- Windows: a second EleSync process now waits for the vault and OAuth locks instead of
  failing after about ten seconds while another process runs a long import or backup.
- OAuth requests on a server without `ELESYNC_MCP_RESOURCE` now say OAuth is not
  configured, instead of "resource is missing or does not match", and the MCP server
  warns at startup when OAuth clients exist but the variable is unset.
- A vault that fails to open no longer keeps `index.db` open, so Windows can move or
  delete the folder during recovery.
- The OAuth approval page has its styling, `<meta charset>` and "client names are not
  trusted" warning back, shows permissions in plain words ("read memories, save
  memories") and refuses to load inside another site's frame.
- `scripts/qualify_remote_mcp.py` uses a valid PKCE verifier and a configured OAuth
  audience again, and `scripts/qualify_vault_encryption.py` runs on Windows.
- `ele sync` also keeps the `.project-write.lock` and `.oauth.lock` files out of a vault
  synced with git.
- The README no longer says every remote connection requires authorization: on
  `127.0.0.1` without a token, `ele serve --transport http` starts unauthenticated.

### Added
- [Vault recovery guide](docs/vault-recovery.md) for an interrupted project save that
  EleSync cannot finish on its own. Those errors now say nothing was deleted and link
  the guide.
- Such a vault now opens read-only instead of not at all: searching, browsing, recall
  and backups keep working while saves, edits, imports and deletes are blocked. Saving
  resumes by itself once the journal is moved out of the vault. `MemoryStore.recovery_required`
  holds the blocking error, or `None`.

### Changed
- README and setup guide install from PyPI (`pipx install elesync`, `pip install elesync`)
  now that 1.24.81 is published there and in the MCP Registry.
- CI runs the full test suite on Windows as well as Linux.
- Release-candidate builds run for `release/*` branches and pull requests labelled
  `rc-build`, instead of a hardcoded branch and pull request number.

## [1.24.82] - 2026-12-06

### Upgrade notes: OAuth
- Remote OAuth stays off until `ELESYNC_MCP_RESOURCE` is set to the public
  `https://HOST/mcp` address in both the dashboard and MCP server environments.
- Tokens issued before 1.24.82 have no audience and are refused: reconnect each client
  and approve a project.
- Redirect addresses must be HTTPS or loopback HTTP; custom schemes such as `cursor://`
  are no longer accepted. Clients with such callbacks must register again.
- Step-by-step guide: [docs/oauth-private-migration.md](docs/oauth-private-migration.md).

### Security
- Bind OAuth tokens to the configured MCP resource, validate redirect addresses (with
  native loopback ports), and scope consent to one project and its permissions.
- Project-scoped saves use a recoverable write journal.
- Update the locked release dependency filelock to 4.3.3 to address published advisories.
- Recheck configured bearer credentials during requests and protected tool calls.
- Include server DNS/IP identities in new mTLS certificates and advertise HTTPS correctly.
- Existing mTLS certificates are not changed automatically. Back up the current
  certificates, then run `ele auth setup-mtls --force --host NAME` for each DNS
  name or IP clients use (repeat `--host`); omit `--host` for loopback defaults.
  This replaces the CA and client certificate as well as the server certificate.
  Securely install the new CA and client certificate/key on every client before
  reconnecting. Old clients will fail authentication until migrated. Keep normal
  certificate and hostname verification enabled. See SETUP.md.

### Changed
- Refresh the public beta README and clarify that vault encryption is optional and plaintext is the default.
- Correct command-line memory examples and search index guidance.
- Publish current PyPI installation instructions in the package description.

## [1.24.81] - 2026-12-01

EleSync is now a free public beta.

### Changed
- License: the EleSync Public Beta License lets anyone download, install and use EleSync free
  of charge for personal or commercial purposes, read the source and modify their own copy.
  Redistribution and publishing modified versions still need written permission.
- README and setup guide install from the GitHub release (installer, Linux binaries, or the
  release wheel with pipx/pip) because PyPI publication was still pending at the time. The
  source instructions now change into the folder `git clone` actually creates.
- The landing page links to the latest release and the install guide, and says beta. Its CI
  guard now checks that it stays self-contained and links only to the official repository.
- Package metadata says "Development Status :: 4 - Beta".
- `ele doctor` and the USB launcher text check for Python 3.11, matching the package requirement.
- Conduct reports go to hello@elesync.dev; RELEASING.md lists every version surface and the
  PyPI pending-publisher setup.

### Removed
- The unpublished Homebrew formula, which pointed at v1.18.0 with a placeholder checksum and a
  tap that does not exist.

## [1.24.80] - 2026-10-28

### Added
- Restore GitHub Pages hosting, PyPI publishing, and the MCP Registry manifest and publishing pipeline.
- Public Linux x86-64 standalone dashboard launcher (`EleSync-linux`) and CLI (`ele-linux`), built on Ubuntu 22.04 and smoke-tested with the bundled dashboard assets.
- Platform dependency inventories and checksums, with a combined `SHA256SUMS` file.

## [1.24.79] - 2026-10-27

### Release

- Publish the first downloadable Windows release from the new public repository.

## [1.24.78] - 2026-10-27

### Security

- Require Python 3.11+ and patched Pillow 13 for optional semantic search. Audit optional and build dependencies in CI as well as the installed runtime. Use the locked uv semantic installation while Fastembed retains its obsolete Pillow upper bound.

- Direct network dashboard/MCP listeners require TLS by default. Loopback remains available for local clients and TLS-terminating proxies; explicitly unsafe network overrides remain opt-in. Incomplete TLS settings and missing MCP authentication middleware are refused.
- Encryption metadata cannot request more than four Argon2 operations or 256 MiB, and invalid parameter types and salts are rejected before native key derivation.
- CI and private releases use a committed universal dependency lock. Actions are pinned to commit SHAs; semantic searches no longer install packages implicitly. Provider API credentials are sent in non-forwarded headers, and Gemini keys no longer appear in request URLs.
- The landing-page deployment is bound to its verified Vercel project, uploads only public site files, requires green CI for the exact commit, and verifies deployed HTML and security headers. Production credentials are never exposed to pull-request builds.
- Remote backup listing, download, and pruning reject unsafe archive filenames from manifests and rclone listings. Pruning validates the entire plan before deleting any file, preventing traversal outside the configured backup folder.
