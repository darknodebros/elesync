"""Validate migration of a synthetic vault to and from encryption at rest."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    with tempfile.TemporaryDirectory() as directory:
        vault = Path(directory) / "vault"
        vault.mkdir()
        env = dict(
            os.environ, ELESYNC_PASSPHRASE="synthetic-passphrase-472", PYTHONIOENCODING="utf-8"
        )

        def run(*args, expected=0, environment=env):
            result = subprocess.run(
                [sys.executable, "-m", "elesync", "--vault", str(vault), *args],
                env=environment,
                text=True,
                # The CLI prints emoji; the console code page (cp1252 on Windows) cannot decode them.
                encoding="utf-8",
                errors="replace",
                capture_output=True,
            )
            assert result.returncode == expected, (
                args,
                result.returncode,
                result.stdout,
                result.stderr,
            )
            return result.stdout + result.stderr

        run("add", "Synthetic vault sapphire lemur 892")
        assert "sapphire lemur" in run("search", "sapphire")
        run("encrypt")
        assert list((vault / "notes").glob("*.md.enc")) and not list((vault / "notes").glob("*.md"))
        assert not (vault / "index.db").exists()
        assert "sapphire lemur" in run("search", "sapphire")
        before = {p.relative_to(vault): p.read_bytes() for p in vault.rglob("*") if p.is_file()}
        wrong = dict(env, ELESYNC_PASSPHRASE="incorrect-synthetic-passphrase")
        assert "Wrong passphrase" in run("decrypt", expected=1, environment=wrong)
        after = {p.relative_to(vault): p.read_bytes() for p in vault.rglob("*") if p.is_file()}
        assert before == after
        assert "sapphire lemur" in run("search", "sapphire")
        run("decrypt")
        assert list((vault / "notes").glob("*.md")) and not list((vault / "notes").glob("*.md.enc"))
        assert "sapphire lemur" in run("search", "sapphire")
        print(
            "PASS: plaintext migration; encrypted persistence and unlock; wrong-passphrase rejection without disk change; migration back and search"
        )


if __name__ == "__main__":
    main()
