"""Fail when the Homebrew formula still has placeholder hashes or version drift."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORMULA = ROOT / "packaging" / "homebrew" / "elesync.rb"
PYPROJECT = ROOT / "pyproject.toml"
ZERO_HASH = "0" * 64


def main() -> int:
    formula = FORMULA.read_text(encoding="utf-8")
    project = PYPROJECT.read_text(encoding="utf-8")
    version_match = re.search(r'^version = "([^"]+)"', project, re.M)
    if not version_match:
        print("pyproject.toml is missing a project version", file=sys.stderr)
        return 1
    version = version_match.group(1)
    formula_version = re.search(r'version "([^"]+)"', formula)
    if not formula_version or formula_version.group(1) != version:
        print(
            f"Homebrew formula version {formula_version.group(1) if formula_version else '?'} "
            f"does not match pyproject.toml {version}",
            file=sys.stderr,
        )
        return 1
    hashes = re.findall(r'sha256 "([0-9a-fA-F]{64})"', formula)
    if len(hashes) < 2:
        print(
            "Homebrew formula must declare SHA-256 digests for ele-macos and ele-linux",
            file=sys.stderr,
        )
        return 1
    if any(digest.lower() == ZERO_HASH for digest in hashes):
        print("Homebrew formula still contains a zeroed SHA-256 placeholder", file=sys.stderr)
        return 1
    print(f"Homebrew formula OK: version {version}, {len(hashes)} digests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
