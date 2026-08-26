#!/usr/bin/env bash
# Yoked (placebo) progress feedback: does the binary marker work because it is
# TRUE, or because the failure message stopped being byte-identical?
#
# Design, predictions and falsification criteria:
# designs/placebo_progress_feedback.md (registered before any of this data
# existed -- read it before reading results).
#
# Fourth arm of the same cell. Everything is held identical to
# outputs/rulecount_billing/<model>/{2rule,2rule_count,2rule_progress} -- same
# task file, run configs, model, prompts, horizon, memory mode, seeds,
# temperature convention and success criterion. The ONLY difference is the
# feedback channel:
#
#   2rule           "Error."                       nothing
#   2rule_placebo   "Error. (progress made)"       YOKED: same form, another episode's signal
#   2rule_progress  "Error. (progress made)"       truthful progress
#   2rule_count     "Error. (4 issues remaining)"  progress + cardinality
#
# The placebo replays donor sequences from the truthful arm under a derangement
# (cyclic shift within task_id), so no episode can be yoked to itself and the
# marginal marker rate matches the truthful arm by construction. Primary
# comparison is placebo vs truthful progress; secondary is placebo vs plain.
#
# 20 repeats x 2 prompting conditions x 5 tasks = 200 episodes, of which 80 are
# exception tasks -- cell-for-cell with the three arms it is compared against.
# Idempotent: a cell with run_manifest.json is skipped, so an interrupted sweep
# resumes for free.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

POOL="${PLACEBO_POOL:-configs/placebo_pool_billing_2rule.json}"
if [ ! -f "$POOL" ]; then
  echo "missing donor pool $POOL -- build it first:" >&2
  echo "  $PY scripts/build_placebo_pool.py" >&2
  exit 1
fi

export FALSIFYGUI_BILLING_FORM_TASKS="configs/billing_form_tasks_2rule.yaml"
export FALSIFYGUI_SHOW_PLACEBO_PROGRESS=1
export FALSIFYGUI_PLACEBO_POOL="$POOL"
# Belt and braces: the arms refuse to run together, but an inherited value from
# an interactive shell should not be what discovers that.
unset FALSIFYGUI_SHOW_VIOLATION_COUNT
unset FALSIFYGUI_SHOW_PROGRESS

case "${RULECOUNT_MODEL:-grok}" in
  grok)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    APP_PORT=8874
    ;;
  deepseek)
    MODEL_NAME="DeepSeek-V4-Flash"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
    APP_PORT=8876
    ;;
  *)
    echo "Unknown RULECOUNT_MODEL (expected grok or deepseek)" >&2; exit 1 ;;
esac

# A port of its own, and not negotiable -- see the progress sweep's note. The
# /health arm check is the second line of defence and now covers three flags,
# so a server started for the truthful arm cannot be mistaken for this one.
export OPENAI_BASE_URL="$AZURE_BASE_URL"
OUT_ROOT="outputs/rulecount_billing/${RULECOUNT_MODEL:-grok}/2rule_placebo"
LOG="$OUT_ROOT/sweep.log"
BASE_URL="http://127.0.0.1:${APP_PORT}"
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7 5:0.7 6:0.7 7:0.7 8:0.7 9:0.7 \
10:0.7 11:0.7 12:0.7 13:0.7 14:0.7 15:0.7 16:0.7 17:0.7 18:0.7 19:0.7"
OPACITY=9

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for _c in standard falsification; do for _r in $REPLICATES; do total=$((total + 1)); done; done
echo "[placebo] $total runs planned (model=$MODEL_NAME, port=$APP_PORT, opacity=$OPACITY)" | tee -a "$LOG"
echo "[placebo] tasks: $FALSIFYGUI_BILLING_FORM_TASKS" | tee -a "$LOG"
echo "[placebo] donor pool: $POOL" | tee -a "$LOG"

run_n=0
failed_runs=0
for condition in standard falsification; do
  for rep in $REPLICATES; do
    repeat_id="${rep%%:*}"; temp="${rep##*:}"
    run_n=$((run_n + 1))
    out_dir="$OUT_ROOT/$condition/opacity_${OPACITY}/temp_${temp}/repeat_${repeat_id}"
    if [ -f "$out_dir/run_manifest.json" ]; then
      echo "[placebo] ($run_n/$total) $condition r=$repeat_id (done, skip)" | tee -a "$LOG"
      continue
    fi
    echo "[placebo] ($run_n/$total) $condition t=$temp r=$repeat_id" | tee -a "$LOG"
    "$PY" -m falsifygui.cli run \
      --config "configs/rulecount_billing_form_${condition}.yaml" \
      --set environment.feedback_opacity="$OPACITY" \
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

echo "[placebo] complete" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed; re-run this script to retry just those" | tee -a "$LOG"
fi
