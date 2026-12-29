# Releasing EleSync

EleSync is open-source software, distributed under the
[Apache License 2.0](LICENSE).

Historical versions previously released under the MIT License remain governed by the licenses attached to those specific releases.

## Current release flow

1. Merge approved changes to `master`.
2. Confirm CI is green for the exact release commit.
3. Update the version and `CHANGELOG.md`.
4. Create and push the version tag.
5. `.github/workflows/release.yml` creates a draft release.
6. Release artifacts are built and attached before the GitHub draft is published.
7. Publishing makes the release visible to everyone who can access the repository.

To test installers before tagging, open the pull request from a `release/*`
branch, or add the `rc-build` label to it. `.github/workflows/rc-build.yml` then
builds the Linux, Windows, and macOS packages from that exact commit and keeps
them as workflow artifacts for 7 days. It publishes nothing.

## Public publishing

The current public repository is `darknodebros/elesync`. Release tags publish
Windows, Linux, and Apple Silicon macOS downloads, a Python wheel and sdist, then PyPI, then the MCP
Registry listing `io.github.darknodebros/elesync`. The license is Apache-2.0
(see LICENSE).
GitHub Pages hosts the website; Vercel is no longer the deployment target.

One-time service configuration:

- Settings → Pages → Source: GitHub Actions. The custom domain is `elesync.dev`, with HTTPS enforced (set up on 2026-12-01). The Pages workflow ignores the `CNAME` file, so the domain lives in the Pages settings.
- DNS is at Namecheap (Advanced DNS): four `A` records for `@` pointing to 185.199.108.153, 185.199.109.153, 185.199.110.153 and 185.199.111.153, and a `CNAME` for `www` pointing to `darknodebros.github.io`. The `MX` records handle email for the domain: leave them alone. `https://darknodebros.github.io/elesync/` and `www.elesync.dev` redirect to `https://elesync.dev/`.
- PyPI publishes through a Trusted Publisher on the `elesync` project: owner `darknodebros`, repository `elesync`, workflow `release.yml`, environment `pypi` (set up on 2026-12-01; v1.24.81 was the first release on PyPI). If the `pypi` job fails with `invalid-publisher`, check these values, then rerun only the failed jobs with `gh run rerun <run-id> --failed`.
- MCP publishing uses GitHub OIDC for the organization namespace; no registry token is embedded in the repository. The package must be visible on PyPI before the registry accepts its README ownership marker.

The MCP entry starts a local stdio server. GitHub Pages serves only the static
website; remote MCP connections still run on the user's computer or server.
Never put vault files, provider keys, or runtime configuration in the Pages artifact.

## Version surfaces

A version bump must update all of these together; `tests/test_packaging.py` checks them:
`pyproject.toml`, `elesync/__init__.py`, both versions in `server.json`, the README status
line, a `## [x.y.z]` section in
`CHANGELOG.md`, and the project entry in `uv.lock` (run `uv lock`).

## Release safety

CI and release builds install from `uv.lock` with uv 0.12.23 and `--locked`.
After intentionally changing Python dependencies, run `uv lock`, review the
version and hash changes, and run the dependency audit and tests before merging.
Do not regenerate dependency resolutions during a release. The Windows release
uses the `release` dependency group; CI uses `ci` and the development extra.

GitHub immutable releases require all assets to be attached to the draft before publication.

If a published release is incorrect, create a new patch version rather than attempting to reuse the existing tag.

GitHub releases in `darknodebros/elesync` intentionally distribute Windows, Linux, and Apple Silicon macOS binaries publicly. PyPI and MCP Registry publishing run after GitHub release publication. Linux builds target x86-64 and glibc 2.35+ on Ubuntu 22.04. macOS builds run on `macos-latest` (Apple Silicon) and ship `ele-macos` plus `EleSync-macos.zip`. Checksums are generated with `scripts/write_sha256sums.py` so the macOS job does not depend on GNU `sha256sum`. Every platform build must pass before publication; platform checksum files are combined before the immutable release is published.

## Homebrew tap

During release preparation the formula may remain on the immediately preceding changelog entry only while both digests match GitHub’s latest published assets. Update this repository and the tap after publishing.

The formula template is `packaging/homebrew/elesync.rb`. It installs the standalone
`ele-macos` (Apple Silicon) or `ele-linux` binary from the matching GitHub release.

After a release is published:

1. Download `SHA256SUMS` from the release and copy the hashes for `ele-macos` and `ele-linux`.
2. Update `version`, the macOS `sha256`, and the Linux `sha256` in the formula.
3. Commit the formula to a tap repository, conventionally `darknodebros/homebrew-elesync`, as `Formula/elesync.rb`.
4. Users then run:

```bash
brew tap darknodebros/elesync
brew install elesync
```

Do not point the formula at a draft release. Immutable GitHub releases freeze assets at publish, so wait until `ele-macos` is on the public release page. Intel Macs should keep using `pipx install elesync`.
