# Changelog

All notable changes to EleSync are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed
- README and setup guide install from PyPI (`pipx install elesync`, `pip install elesync`)
  now that 1.24.81 is published there and in the MCP Registry.

## [1.24.82] - 2026-12-06

### Security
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
