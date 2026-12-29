"""Fail when the Homebrew formula still has placeholder hashes or version drift."""

from __future__ import annotations

import json
import re
import sys
import urllib.request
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
    if not formula_version:
        return 1
    pinned = formula_version.group(1)
    if pinned != version:
        entries = re.findall(
            r"^## \[(\d+\.\d+\.\d+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M
        )
        if entries[:2] != [version, pinned] or tuple(map(int, pinned.split("."))) >= tuple(
            map(int, version.split("."))
        ):
            print("Unexpected Homebrew version drift", file=sys.stderr)
            return 1
        # The upcoming binaries cannot have published digests before the tag builds.
        with urllib.request.urlopen(
            "https://api.github.com/repos/darknodebros/elesync/releases/latest", timeout=20
        ) as response:
            release = json.load(response)
        assets = {asset["name"]: asset.get("digest") for asset in release["assets"]}
        if release["tag_name"] != f"v{pinned}":
            print("Homebrew must target the latest public release", file=sys.stderr)
            return 1
        for name in ("ele-macos", "ele-linux"):
            url = "https://github.com/darknodebros/elesync/releases/download/v#{version}/" + name
            match = re.search(
                r'url "' + re.escape(url) + r'",[^"]*sha256 "([a-f0-9]{64})"', formula
            )
            if not match or assets.get(name) != "sha256:" + match.group(1):
                print(f"Published digest mismatch for {name}", file=sys.stderr)
                return 1
        print(f"Verified published binaries for {pinned} during {version} preparation")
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
    print(f"Homebrew formula OK: version {pinned}, {len(hashes)} digests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
