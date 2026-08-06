#!/usr/bin/env python3
"""Computes metrics for a completed run, e.g.:

    python scripts/evaluate_results.py --input outputs/form_rules_standard
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["evaluate", *sys.argv[1:]]))
