#!/usr/bin/env python3
"""Write SHA-256 checksums in ``sha256sum`` format.

GNU ``sha256sum`` is missing on macOS, so release jobs hash artifacts with
Python instead of assuming a Linux coreutils binary.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_files(directory: Path, output_name: str, patterns: list[str]) -> list[Path]:
    if patterns:
        matched: list[Path] = []
        for pattern in patterns:
            matched.extend(path for path in directory.glob(pattern) if path.is_file())
        files = matched
    else:
        files = [path for path in directory.iterdir() if path.is_file()]
    unique = {path.resolve(): path for path in files}
    return sorted(
        (path for path in unique.values() if path.name != output_name),
        key=lambda path: path.name,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, type=Path, help="Directory of files to hash")
    parser.add_argument(
        "--output",
        required=True,
        help="Checksum filename written inside --dir (excluded from the hash list)",
    )
    parser.add_argument(
        "--glob",
        action="append",
        default=[],
        dest="patterns",
        help="Optional glob(s) relative to --dir; default is every file in --dir",
    )
    args = parser.parse_args(argv)

    directory = args.dir
    if not directory.is_dir():
        print(f"not a directory: {directory}", file=sys.stderr)
        return 1

    files = collect_files(directory, Path(args.output).name, args.patterns)
    if not files:
        print(f"no files to hash in {directory}", file=sys.stderr)
        return 1

    lines = [f"{sha256_file(path)}  {path.name}" for path in files]
    output = directory / Path(args.output).name
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
