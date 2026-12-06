"""Helpers for tests that replace the whole environment."""

from __future__ import annotations

import os

# Windows has no passwd fallback: without these, Path.home() and
# Path("~").expanduser() raise "Could not determine home directory".
_HOME_VARIABLES = ("HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "SYSTEMROOT")


def home_only_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """An environment holding only the home-directory variables plus ``extra``.

    Use with ``mock.patch.dict(os.environ, home_only_env(...), clear=True)``.
    """
    env = {name: os.environ[name] for name in _HOME_VARIABLES if name in os.environ}
    return {**env, **(extra or {})}
