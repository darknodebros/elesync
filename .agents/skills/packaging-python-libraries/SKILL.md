---
name: packaging-python-libraries
description: Validate EleSync Python wheels and source distributions, package metadata, packaged resources and clean-install entry points. Use for Python packaging checks, not release automation.
---

# EleSync Python packaging

Adapted from [Will McGinnis's Python Packaging skill](https://github.com/wdm0006/python-skills/blob/7a2e9ef588d1830d28206721184a0b75bd2d7865/skills/python/packaging/SKILL.md), pinned to upstream commit `7a2e9ef588d1830d28206721184a0b75bd2d7865`. The upstream MIT notice is reproduced below. This adaptation is limited to packaging validation; it does not change EleSync's proprietary public beta license.

## Project authority and guardrails

- Read repository `RELEASING.md`, `pyproject.toml`, `uv.lock`, `tests/test_packaging.py` and relevant CI steps first. Repository-specific instructions take precedence over this skill.
- Use the repository's existing uv version, locked dependency resolution and established build commands. Do not regenerate the lockfile or change dependencies, license, versions, package layout, workflows, required checks, release assets or publishing configuration without explicit authorization.
- Never publish to PyPI or TestPyPI, push tags, create releases, merge changes or deploy based on this skill alone. Preserve the staged GitHub draft, Windows/Linux artifacts, checksums, immutable release, trusted publishing and MCP Registry sequence.
- Compare existing tests and CI before proposing additions; do not duplicate checks. No new release is required merely to add this skill.

## Validation procedure

1. Inspect packaging configuration and existing tests for expected package modules, resources, version consistency and entry points. Report existing coverage and gaps.
2. When authorized to run checks, build a real wheel and sdist using the repository's documented locked toolchain in a disposable workspace. A resolver dry run is not a backend build. Use `uv build` only if compatible with that toolchain and its locked build dependencies; otherwise use the established build command.
3. Validate distribution metadata with the existing locked Twine tooling (for example `python -m twine check dist/*` in the CI environment). Do not fetch an unpinned tool via uvx.
4. Inspect the built wheel (for example `python -m zipfile -l <wheel>`) and sdist. Verify required `elesync` and `elesync.commands` modules and expected static package resources against the source/configuration. Check for module/package name collisions and unintended sensitive files. Metadata validation alone cannot prove contents are correct.
5. Install the exact built wheel into a fresh disposable virtual environment using the existing locked dependency set or approved constraints, without editable installation. Run checks from outside the repository so imports cannot resolve to the source tree. Assert meaningful symbols, including callable `elesync.cli:main` and `elesync.mcp_server:main`, and verify their imported paths belong to the installed environment.
6. Verify both console entry points (`ele`, `elesync`) resolve to the expected functions. Exercise documented non-mutating CLI operations; test MCP startup with an isolated temporary home/vault, synthetic configuration, bounded timeout and clean shutdown. Do not assume a stdio server supports `--help`. Never access actual vaults or provider credentials.
7. Report artifact paths, exact commands, results and any unverified checks. Stop on failure; propose minimal corrections separately rather than silently changing source or release infrastructure.

## Upstream license notice

```text
MIT License

Copyright (c) 2025 Will McGinnis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
