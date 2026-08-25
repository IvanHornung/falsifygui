#!/usr/bin/env bash
# Binary-progress feedback: does the violation count help because it says
# "your last edit helped", or because it says "this task has N parts"?
#
# Design, predictions and falsification criteria: designs/binary_progress_feedback.md
# (registered before any of this data existed -- read it before reading results).
#
# Third arm of the same cell. Everything is held identical to
# outputs/rulecount_billing/<model>/2rule and .../2rule_count -- same task file,
# same run configs, same model, prompts, horizon, memory mode, seeds,
# temperature convention and success criterion. The ONLY difference is the
# feedback channel:
#
#   2rule           "Error."
#   2rule_count     "Error. (4 issues remaining)"   count + progress + cardinality
#   2rule_progress  "Error. (progress made)"        progress only
#
# The progress marker is strictly weaker than the count: the count implies it,
# it does not imply the count. Primary comparison is plain vs progress;
# secondary is progress vs count.
#
# 20 repeats x 2 prompting conditions x 5 tasks = 200 episodes, of which 80 are
# exception tasks -- cell-for-cell with the two arms it is compared against.
# Idempotent: a cell with run_manifest.json is skipped, so an interrupted sweep
# resumes for free.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

export FALSIFYGUI_BILLING_FORM_TASKS="configs/billing_form_tasks_2rule.yaml"
export FALSIFYGUI_SHOW_PROGRESS=1
# Belt and braces: the two arms refuse to run together, but an inherited value
# from an interactive shell should not be what discovers that.
unset FALSIFYGUI_SHOW_VIOLATION_COUNT

case "${RULECOUNT_MODEL:-grok}" in
  grok)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    APP_PORT=8870
    ;;
  deepseek)
    MODEL_NAME="DeepSeek-V4-Flash"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
    APP_PORT=8872
    ;;
  *)
    echo "Unknown RULECOUNT_MODEL (expected grok or deepseek)" >&2; exit 1 ;;
esac

# A port of its own, and not negotiable. `ensure_app_running` connects to any
# healthy server already listening, and the feedback arm is a per-PROCESS env
# var -- so sharing a port with the plain or count arm would run the wrong
# condition to completion and write a manifest saying otherwise. The runner now
# also refuses on a /health arm mismatch; this is the first line of defence,
# that is the second.
export OPENAI_BASE_URL="$AZURE_BASE_URL"
OUT_ROOT="outputs/rulecount_billing/${RULECOUNT_MODEL:-grok}/2rule_progress"
LOG="$OUT_ROOT/sweep.log"
BASE_URL="http://127.0.0.1:${APP_PORT}"
# repeat 0 at temperature 0, the rest at 0.7 -- the convention every arm in
# this family uses, kept so the cells are comparable.
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7 5:0.7 6:0.7 7:0.7 8:0.7 9:0.7 \
10:0.7 11:0.7 12:0.7 13:0.7 14:0.7 15:0.7 16:0.7 17:0.7 18:0.7 19:0.7"
OPACITY=9

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for _c in standard falsification; do for _r in $REPLICATES; do total=$((total + 1)); done; done
echo "[progress] $total runs planned (model=$MODEL_NAME, port=$APP_PORT, opacity=$OPACITY)" | tee -a "$LOG"
echo "[progress] tasks: $FALSIFYGUI_BILLING_FORM_TASKS" | tee -a "$LOG"

run_n=0
failed_runs=0
for condition in standard falsification; do
  for rep in $REPLICATES; do
    repeat_id="${rep%%:*}"; temp="${rep##*:}"
    run_n=$((run_n + 1))
    out_dir="$OUT_ROOT/$condition/opacity_${OPACITY}/temp_${temp}/repeat_${repeat_id}"
    if [ -f "$out_dir/run_manifest.json" ]; then
      echo "[progress] ($run_n/$total) $condition r=$repeat_id (done, skip)" | tee -a "$LOG"
      continue
    fi
    echo "[progress] ($run_n/$total) $condition t=$temp r=$repeat_id" | tee -a "$LOG"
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

echo "[progress] complete" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed; re-run this script to retry just those" | tee -a "$LOG"
fi
