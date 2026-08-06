#!/usr/bin/env python3
"""Runs one experiment from a config file, e.g.:

    python scripts/run_experiment.py --config configs/experiment_standard.yaml
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["run", *sys.argv[1:]]))
