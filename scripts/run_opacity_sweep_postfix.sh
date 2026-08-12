#!/usr/bin/env bash
# Post-fix rerun: same 3 opacity levels {9,5,1} x 2 conditions, 1 repeat each,
# after the stuck-loop fix in llm_agent.py. Separate output root so the
# pre-fix baseline in outputs/opacity_sweep/ is preserved for comparison.
set -euo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python
OUT_ROOT=outputs/opacity_sweep_postfix
LOG=$OUT_ROOT/sweep.log
OPACITY_LEVELS="9 5 1"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    total=$((total + 1))
  done
done
echo "[sweep] $total runs planned" | tee -a "$LOG"

run_n=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    run_n=$((run_n + 1))
    out_dir="$OUT_ROOT/$condition/opacity_${opacity}/repeat_0"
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
