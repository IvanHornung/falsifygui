#!/usr/bin/env python3
"""Builds a combined_summary.csv across every run in a sweep output tree,
e.g.:

    python scripts/build_combined_summary.py --root outputs/opacity_sweep_1to6

Walks `--root` for every directory containing `episodes.jsonl` (one row per
run), (re)computes metrics_summary.json for each via
metrics.aggregate.compute_and_write_metrics, and writes one combined CSV.
condition/opacity/temperature/repeat are read from run_manifest.json where
present, falling back to parsing the `opacity_<N>`, `temp_<T>`, `repeat_<K>`
path segments used by scripts/run_opacity_sweep_1to6.sh and the temperature-
replicated sweep layout (outputs/<sweep>/<condition>/opacity_<N>/temp_<T>/
repeat_<K>/).

This is the one place combined-sweep CSVs get built from, so a metric added
to metrics_summary.json (e.g. gave_up_rate, README "Distinguishing a
comprehension cliff from a give-up cliff") only needs a column added here
once, rather than in every sweep script separately.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from falsifygui.metrics.aggregate import compute_and_write_metrics  # noqa: E402

_OPACITY_RE = re.compile(r"^opacity_(\d+)$")
_REPEAT_RE = re.compile(r"^repeat_(\d+)$")
_TEMP_RE = re.compile(r"^temp_([\d.]+)$")


def _find_run_dirs(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.rglob("episodes.jsonl"))


def _parse_path_fields(run_dir: Path, root: Path) -> dict:
    fields: dict = {}
    for part in run_dir.relative_to(root).parts:
        if m := _OPACITY_RE.match(part):
            fields["opacity"] = int(m.group(1))
        elif m := _REPEAT_RE.match(part):
            fields["repeat"] = int(m.group(1))
        elif m := _TEMP_RE.match(part):
            fields["temperature"] = float(m.group(1))
    return fields


def build_combined_summary(root: Path, recompute: bool = False, confidence_bins: int = 10) -> pd.DataFrame:
    rows = []
    for run_dir in _find_run_dirs(root):
        summary_path = run_dir / "metrics_summary.json"
        if recompute or not summary_path.exists():
            summary = compute_and_write_metrics(run_dir, confidence_bins=confidence_bins)
        else:
            summary = json.loads(summary_path.read_text())

        manifest_path = run_dir / "run_manifest.json"
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        path_fields = _parse_path_fields(run_dir, root)

        rows.append(
            {
                "condition": manifest.get("prompt_strategy")
                or manifest.get("condition")
                or run_dir.relative_to(root).parts[0],
                "opacity": path_fields.get("opacity"),
                "temperature": manifest.get("temperature", path_fields.get("temperature")),
                "repeat": path_fields.get("repeat"),
                "success_rate": summary["success_rate"]["overall"],
                "success_rate_normal": summary["success_rate"]["normal_tasks"],
                "success_rate_exception": summary["success_rate"]["exception_tasks"],
                "recovery_rate": summary["recovery_rate"],
                "gave_up_rate": summary["gave_up_rate"]["overall"],
                "failure_not_gave_up_rate": summary["failure_not_gave_up_rate"]["overall"],
                "overgeneralization_rate": summary.get("overgeneralization_rate"),
                "repeated_error_rate": summary["repeated_error_rate"],
                "ce_test_rate_heuristic": summary["counterexample_test_rate_heuristic"],
                "mean_steps": summary["exploration_cost"]["mean_steps_overall"],
                "brier": summary["brier_score"],
                "ece": summary["expected_calibration_error"],
                "n_episodes": summary["n_episodes"],
            }
        )

    df = pd.DataFrame(rows)
    # drop columns that are entirely absent (e.g. temperature/repeat for a
    # sweep layout that doesn't use temp_/repeat_ subdirectories) rather than
    # writing a column of all-None into every combined_summary.csv.
    df = df.dropna(axis="columns", how="all")
    sort_cols = [c for c in ("condition", "opacity", "temperature", "repeat") if c in df.columns]
    return df.sort_values(sort_cols).reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Sweep output root, e.g. outputs/opacity_sweep_1to6")
    parser.add_argument("--output", default=None, help="Output CSV path (default: <root>/combined_summary.csv)")
    parser.add_argument(
        "--recompute", action="store_true", help="Recompute metrics_summary.json even if it already exists"
    )
    parser.add_argument("--confidence-bins", type=int, default=10)
    args = parser.parse_args()

    root = Path(args.root)
    output = Path(args.output) if args.output else root / "combined_summary.csv"
    df = build_combined_summary(root, recompute=args.recompute, confidence_bins=args.confidence_bins)
    df.to_csv(output, index=False)
    print(f"Wrote {len(df)} rows to {output}")


if __name__ == "__main__":
    main()
