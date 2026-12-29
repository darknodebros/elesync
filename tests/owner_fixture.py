"""Initialize a real encrypted owner vault before exercising an unrelated command."""

import os
from pathlib import Path
from unittest.mock import patch

from elesync.first_run import initialize


def owner_vault(case, directory):
    password = "synthetic-only-fixture-95"
    key = initialize(Path(directory), "owner", password, password)
    unlock = patch.dict(os.environ, ELESYNC_PASSPHRASE=password)
    unlock.start()
    case.addCleanup(unlock.stop)
    return key
