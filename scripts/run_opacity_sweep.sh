#!/usr/bin/env bash
# Opacity sweep (preliminary, no repeats): feedback_opacity in {9,7,5,3,1}
# (every other level, "Error." down through increasingly explicit) x
# condition in {standard, falsification}, one episode-pair each, tasks
# restricted to the two exception tasks (organization_exception_001,
# organization_transfer_001). 10 CLI invocations, 20 episodes total.
#
# Idempotent: skips any (condition, opacity) combo that already has a
# run_manifest.json, so a prior partial run isn't re-paid-for.
set -euo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python
OUT_ROOT=outputs/opacity_sweep
LOG=$OUT_ROOT/sweep.log
OPACITY_LEVELS="9 7 5 3 1"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    total=$((total + 1))
  done
done

echo "[sweep] $total runs planned (no repeats)" | tee -a "$LOG"

run_n=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    run_n=$((run_n + 1))
    out_dir="$OUT_ROOT/$condition/opacity_${opacity}/repeat_0"
    if [ -f "$out_dir/run_manifest.json" ]; then
      echo "[sweep] ($run_n/$total) condition=$condition opacity=$opacity -> $out_dir (already done, skipping)" | tee -a "$LOG"
      continue
    fi
    echo "[sweep] ($run_n/$total) condition=$condition opacity=$opacity -> $out_dir" | tee -a "$LOG"
    "$PY" -m falsifygui.cli run \
      --config "configs/experiment_${condition}_opacity_sweep.yaml" \
      --set environment.feedback_opacity="$opacity" \
      --set seed=42 \
      --set logging.output_dir="$out_dir" \
      >> "$LOG" 2>&1
  done
done

echo "[sweep] all $total runs complete" | tee -a "$LOG"
