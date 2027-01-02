import multiprocessing
import sys

multiprocessing.freeze_support()

import elesync.cli  # noqa: E402

sys.exit(elesync.cli.main())
