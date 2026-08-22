#!/usr/bin/env bash
# Rule-COUNT manipulation: does a second rule collapse recovery only when
# partial progress is invisible?
#
# The environment reports one violation at a time (`first_violated_constraint`
# in billing_form/app.py). At opacity 9 the whole error text is "Error.", so an
# agent that correctly clears the shipping fields and resubmits sees a
# byte-identical failure to one that changed nothing. Its correct hypothesis
# has just been handed disconfirming evidence. The prediction is that agents
# revert correct edits, and that this is specific to the zero-fact rung.
#
# 2x2, everything else held fixed:
#
#                opacity 0                      opacity 9
#   1 rule       ~100% (established baseline)   ~100% (established)
#   2 rules      should stay high -- feedback   should COLLAPSE
#                names one violation at a
#                time and walks you through
#
# The interaction is the result. Opacity 0 is not decoration: if two rules hurt
# there too, the finding is "two rules is harder", which is not interesting.
# Only a collapse confined to opacity 9 supports the invisibility mechanism.
#
# Plausibility is held constant rather than varied -- both rules must be
# readily generatable or a collapse is attributable to the second rule being
# unguessable instead of to the rule count. Rule B's generation rate is
# measured separately (scripts/measure_hypothesis_generation.py, the
# billing_notes_rule entry) rather than assumed.
#
# ARM selects the task file; both arms present an identical form.
#   ARM=1rule  shipping fields blank for digital/pickup; notes prefilled, free
#   ARM=2rule  the same, PLUS notes must also be blank
#
# 2 arms x 2 conditions x 2 opacities x 5 replicates = 40 runs per model,
# x 5 tasks = 200 episodes. Idempotent; a failed run is logged and skipped
# rather than killing the sweep.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

ARM="${ARM:-2rule}"
case "$ARM" in
  1rule|2rule|2concept|1field|2field) ;;
  *) echo "Unknown ARM='$ARM' (expected 1rule, 2rule, 2concept, 1field or 2field)" >&2; exit 1 ;;
esac
export FALSIFYGUI_BILLING_FORM_TASKS="configs/billing_form_tasks_${ARM}.yaml"
# the 2concept arm swaps one exception task, so it needs its own config
CFG_PREFIX="rulecount"; [ "$ARM" = "2concept" ] && CFG_PREFIX="twoconcept"

case "${RULECOUNT_MODEL:-grok}" in
  grok)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    APP_PORT=8810
    ;;
  deepseek)
    MODEL_NAME="DeepSeek-V4-Flash"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
    APP_PORT=8812
    ;;
  *)
    echo "Unknown RULECOUNT_MODEL (expected grok or deepseek)" >&2; exit 1 ;;
esac
# the two arms must not share a port: the app process caches task instances per
# process, and a server already running with one arm's tasks would silently
# serve them to the other.
[ "$ARM" = "1rule" ] && APP_PORT=$((APP_PORT + 1))
[ "$ARM" = "2concept" ] && APP_PORT=$((APP_PORT + 20))
[ "$ARM" = "1field" ] && APP_PORT=$((APP_PORT + 40))
[ "$ARM" = "2field" ] && APP_PORT=$((APP_PORT + 50))

export OPENAI_BASE_URL="$AZURE_BASE_URL"
OUT_ROOT="outputs/rulecount_billing/${RULECOUNT_MODEL:-grok}/${ARM}"
LOG="$OUT_ROOT/sweep.log"
OPACITY_LEVELS="${RULECOUNT_OPACITY_LEVELS:-0 9}"
BASE_URL="http://127.0.0.1:${APP_PORT}"
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for _c in standard falsification; do for _o in $OPACITY_LEVELS; do for _r in $REPLICATES; do
  total=$((total + 1)); done; done; done
echo "[rulecount] $total runs planned (arm=$ARM, model=$MODEL_NAME, port=$APP_PORT)" | tee -a "$LOG"
echo "[rulecount] tasks: $FALSIFYGUI_BILLING_FORM_TASKS" | tee -a "$LOG"

run_n=0
failed_runs=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    for rep in $REPLICATES; do
      repeat_id="${rep%%:*}"; temp="${rep##*:}"
      run_n=$((run_n + 1))
      out_dir="$OUT_ROOT/$condition/opacity_${opacity}/temp_${temp}/repeat_${repeat_id}"
      if [ -f "$out_dir/run_manifest.json" ]; then
        echo "[rulecount] ($run_n/$total) $condition op=$opacity r=$repeat_id (done, skip)" | tee -a "$LOG"
        continue
      fi
      echo "[rulecount] ($run_n/$total) $condition op=$opacity t=$temp r=$repeat_id" | tee -a "$LOG"
      "$PY" -m falsifygui.cli run \
        --config "configs/${CFG_PREFIX}_billing_form_${condition}.yaml" \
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

echo "[rulecount] complete (arm=$ARM)" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed; re-run this script to retry just those" | tee -a "$LOG"
fi
