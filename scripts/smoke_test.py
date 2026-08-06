#!/usr/bin/env python3
"""End-to-end smoke test. Equivalent to `make smoke-test`.

See falsifygui/experiments/smoke.py for what this actually checks.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["smoke-test"]))
