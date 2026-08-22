#!/usr/bin/env bash
# Rule-COUNT manipulation, vehicle_form port.
#
# The rule-count finding currently rests on billing_form alone, while the
# availability finding has three environments plus a minimal pair. That
# asymmetry is its biggest exposure, so this ports the manipulation rather
# than inventing a new one -- keeping the two directly comparable.
#
#   ARM=1rule  license plate blank for new/imported; notes prefilled, free
#   ARM=2rule  the same, PLUS notes must also be blank
#
# One structural difference from billing worth watching. Billing's rule A
# spans THREE fields that agents clear as one batch, so the second rule is
# what forces a second submit-observe cycle. Vehicle's rule A is a SINGLE
# field, so its 1-rule arm has no batch at all. If the mechanism is about
# cycles rather than field count that should not matter -- which makes this a
# test of the refined mechanism, not just a replication.
#
# 2 arms x 2 conditions x 2 opacities x 5 replicates = 20 runs per arm.
# Idempotent; a failed run is logged and skipped rather than killing the sweep.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

ARM="${ARM:-2rule}"
case "$ARM" in 1rule|2rule) ;; *) echo "Unknown ARM='$ARM'" >&2; exit 1 ;; esac
export FALSIFYGUI_VEHICLE_FORM_TASKS="configs/vehicle_form_tasks_${ARM}.yaml"

MODEL_NAME="grok-4.3"
export OPENAI_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
# the arms must not share a port: the app caches task instances per process,
# so a server already running one arm's tasks would silently serve the other's
APP_PORT=8880; [ "$ARM" = "1rule" ] && APP_PORT=8881

OUT_ROOT="outputs/rulecount_vehicle/grok/${ARM}"
LOG="$OUT_ROOT/sweep.log"
mkdir -p "$OUT_ROOT"; : > "$LOG"
echo "[rc-veh] arm=$ARM tasks=$FALSIFYGUI_VEHICLE_FORM_TASKS port=$APP_PORT" | tee -a "$LOG"

failed_runs=0
for condition in standard falsification; do
  for opacity in 0 9; do
    for rep in 0:0.0 1:0.7 2:0.7 3:0.7 4:0.7; do
      r="${rep%%:*}"; t="${rep##*:}"
      d="$OUT_ROOT/$condition/opacity_${opacity}/temp_${t}/repeat_${r}"
      [ -f "$d/run_manifest.json" ] && { echo "[rc-veh] $condition op=$opacity r=$r (skip)" >> "$LOG"; continue; }
      echo "[rc-veh] $condition op=$opacity t=$t r=$r" | tee -a "$LOG"
      "$PY" -m falsifygui.cli run \
        --config "configs/rulecount_vehicle_form_${condition}.yaml" \
        --set environment.feedback_opacity="$opacity" \
        --set environment.base_url="http://127.0.0.1:${APP_PORT}" \
        --set agent.temperature="$t" \
        --set agent.model_name="$MODEL_NAME" \
        --set seed="$((42 + r))" \
        --set logging.output_dir="$d" >> "$LOG" 2>&1 || {
        echo "[sweep] RUN FAILED (continuing): $d" | tee -a "$LOG"
        failed_runs=$((failed_runs + 1)); }
    done
  done
done
echo "[rc-veh] complete (arm=$ARM)" | tee -a "$LOG"
[ "$failed_runs" -gt 0 ] && echo "[sweep] $failed_runs run(s) failed; re-run to retry" | tee -a "$LOG"
exit 0
