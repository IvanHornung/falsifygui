#!/usr/bin/env bash
# Isolation-3: form_rules, the cross-environment replication of the
# isolation-1 (vehicle_form) result. See configs/isolation3_form_rules_*.yaml
# for why form_rules is the right second environment.
#
# Design differs from isolation-1's sweep in two deliberate ways:
#
#   - Opacity is {0,9} only, not the full six-rung ladder. Isolation-1
#     already established that 4/5/6/9 are a flat zero-fact floor and that
#     the collapse is a wall at the fact->no-fact boundary; re-deriving that
#     shape here would spend most of a night confirming a known result.
#     Opacity 0 is the control (task solvable, curriculum works, everyone
#     succeeds) and 9 is the cleanest zero-fact point. What is being
#     replicated is whether the FORMATION/EXECUTION split and the
#     falsification formation effect reappear under a different rule -- both
#     are read off the zero-fact cell.
#
#   - Both models, because the two sub-findings need different ones.
#     The formation effect (falsification > standard) is only visible on
#     deepseek; grok's formation is at ceiling (31/40 in both conditions) so
#     it structurally cannot show it. The reversion behaviour (agent clears
#     the field, then re-fills it from the instruction) was 11/11 grok and
#     0/19 deepseek, so replicating THAT needs grok. Running one model would
#     leave one of the two findings untested.
#
# 2 conditions x 2 opacities x 5 replicates = 20 runs per model, x 5 tasks =
# 100 episodes per model, 200 total.
#
# Each model gets its own port so the two can run CONCURRENTLY as separate
# processes (they hit different Azure hostnames -- openai.azure.com vs
# services.ai.azure.com -- so they do not share a deployment quota). Launch:
#     ISOLATION3_MODEL=deepseek bash scripts/run_isolation3_form_rules_opacity_sweep.sh &
#     ISOLATION3_MODEL=grok     bash scripts/run_isolation3_form_rules_opacity_sweep.sh &
#
# Idempotent: any (condition, opacity, temp, repeat) that already has a
# run_manifest.json is skipped, so an interrupted night is resumable and
# nothing is re-paid-for.
#
# A single failed run must NOT abort the sweep. These scripts run unattended
# for hours and the cells are independent and idempotent, so losing the whole
# remaining queue to one provider error is pure waste -- which is exactly what
# happened on 2026-08-21, when an exhausted rate-limit retry killed an
# isolation-3 sweep with 16 of 50 cells still to go. Failures are counted and
# reported at the end; re-running the script picks up whatever is missing.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

case "${ISOLATION3_MODEL:-deepseek}" in
  deepseek)
    MODEL_NAME="DeepSeek-V4-Flash"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
    APP_PORT=8730
    ;;
  grok)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    APP_PORT=8731
    ;;
  gpt5mini)
    MODEL_NAME="gpt-5.4-mini-1"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    APP_PORT=8733
    ;;
  *)
    echo "Unknown ISOLATION3_MODEL='${ISOLATION3_MODEL}' (expected deepseek, grok or gpt5mini)" >&2
    exit 1
    ;;
esac

export OPENAI_BASE_URL="$AZURE_BASE_URL"
OUT_ROOT="outputs/isolation3_form_rules_opacity_sweep/${ISOLATION3_MODEL:-deepseek}"
LOG="$OUT_ROOT/sweep.log"
# "0 9" is the reference pair; "0 3 9" is the recommended set if a rung inside
# the fact tier is wanted. Do NOT add 1, 2, 4, 5, 6, 7 or 8: the ladder is a
# threshold, not a dose (PAPER.md 3.2/4.1), and those rungs resolve an axis
# the instrument does not resolve. See the header of
# scripts/run_isolation1_vehicle_opacity_sweep.sh for the full rationale.
OPACITY_LEVELS="${ISOLATION3_OPACITY_LEVELS:-0 9}"
BASE_URL="http://127.0.0.1:${APP_PORT}"
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for _c in standard falsification; do for _o in $OPACITY_LEVELS; do for _r in $REPLICATES; do
  total=$((total + 1)); done; done; done

echo "[isolation3] $total runs planned (model=$MODEL_NAME, port=$APP_PORT)" | tee -a "$LOG"

run_n=0
failed_runs=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    for rep in $REPLICATES; do
      repeat_id="${rep%%:*}"; temp="${rep##*:}"
      run_n=$((run_n + 1))
      out_dir="$OUT_ROOT/$condition/opacity_${opacity}/temp_${temp}/repeat_${repeat_id}"
      if [ -f "$out_dir/run_manifest.json" ]; then
        echo "[isolation3] ($run_n/$total) $condition op=$opacity t=$temp r=$repeat_id (done, skip)" | tee -a "$LOG"
        continue
      fi
      echo "[isolation3] ($run_n/$total) $condition op=$opacity t=$temp r=$repeat_id -> $out_dir" | tee -a "$LOG"
      "$PY" -m falsifygui.cli run \
        --config "configs/isolation3_form_rules_${condition}.yaml" \
        --set environment.feedback_opacity="$opacity" \
        --set environment.base_url="$BASE_URL" \
        --set agent.temperature="$temp" \
        --set agent.model_name="$MODEL_NAME" \
        --set seed="$((42 + repeat_id))" \
        --set logging.output_dir="$out_dir" \
        >> "$LOG" 2>&1 || {
        echo "[sweep] RUN FAILED (continuing): $out_dir" | tee -a "$LOG"
        failed_runs=$((failed_runs + 1))
      }
    done
  done
done

echo "[isolation3] all $total runs complete" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed; re-run this script to retry just those" | tee -a "$LOG"
fi
