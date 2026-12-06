# Releasing EleSync

EleSync is proprietary software, distributed free of charge under the
[EleSync Public Beta License](LICENSE).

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
builds the Linux binaries and Windows packages from that exact commit and keeps
them as workflow artifacts for 7 days. It publishes nothing.

## Public publishing

The current public repository is `darknodebros/elesync`. Release tags publish
Windows and Linux downloads, a Python wheel and sdist, then PyPI, then the MCP
Registry listing `io.github.darknodebros/elesync`. The license remains proprietary
(free use during the public beta; see LICENSE).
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

GitHub releases in `darknodebros/elesync` intentionally distribute Windows and Linux binaries publicly. PyPI and MCP Registry publishing run after GitHub release publication. Linux builds target x86-64 and glibc 2.35+ on Ubuntu 22.04. Both platform builds must pass before publication; platform checksum files are combined before the immutable release is published.
