#!/usr/bin/env bash
# Opacity sweep on billing_form's shipping-address rule (the delivery-address
# analog of scripts/run_opacity_sweep_1to6.sh, which swept form_rules' phone
# rule). feedback_opacity in {1,2,3,4,5,6} x condition in
# {standard, falsification}, one episode-pair each, tasks restricted to the
# two exception tasks (checkout_digital_001, checkout_pickup_001).
# 12 CLI invocations, 24 episodes total.
#
# Uses a fresh port rather than billing_form's default 8001, for the same
# reason as the phone-rule sweep: avoid colliding with any already-running
# dev server.
#
# Idempotent: skips any (condition, opacity) combo that already has a
# run_manifest.json.
set -euo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python
OUT_ROOT=outputs/billing_opacity_sweep_1to6
LOG=$OUT_ROOT/sweep.log
OPACITY_LEVELS="1 2 3 4 5 6"
BASE_URL="http://127.0.0.1:8601"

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
      --config "configs/billing_form_${condition}_opacity_sweep.yaml" \
      --set environment.feedback_opacity="$opacity" \
      --set environment.base_url="$BASE_URL" \
      --set seed=42 \
      --set logging.output_dir="$out_dir" \
      >> "$LOG" 2>&1
  done
done

echo "[sweep] all $total runs complete" | tee -a "$LOG"
