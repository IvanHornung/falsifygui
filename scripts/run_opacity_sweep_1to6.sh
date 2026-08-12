#!/usr/bin/env bash
# Opacity sweep, full consecutive range: feedback_opacity in {1,2,3,4,5,6}
# (near-fully-explicit through still-vague) x condition in
# {standard, falsification}, one episode-pair each, tasks restricted to the
# two exception tasks (organization_exception_001, organization_transfer_001).
# 12 CLI invocations, 24 episodes total. Run under current code (includes the
# stuck-loop fix already present in llm_agent.py -- see opacity_sweep_postfix
# for the earlier partial post-fix spot-check at {1,5,9}).
#
# Uses a fresh port rather than the default 8000, since a long-lived stale
# dev-server process on 8000 caused hangs earlier in this environment.
#
# Idempotent: skips any (condition, opacity) combo that already has a
# run_manifest.json, so a prior partial run isn't re-paid-for.
set -euo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python
OUT_ROOT=outputs/opacity_sweep_1to6
LOG=$OUT_ROOT/sweep.log
OPACITY_LEVELS="1 2 3 4 5 6"
BASE_URL="http://127.0.0.1:8600"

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
      --set environment.base_url="$BASE_URL" \
      --set seed=42 \
      --set logging.output_dir="$out_dir" \
      >> "$LOG" 2>&1
  done
done

echo "[sweep] all $total runs complete" | tee -a "$LOG"
