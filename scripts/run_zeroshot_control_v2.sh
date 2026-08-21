#!/usr/bin/env bash
# Zero-shot control: exception tasks ONLY, memory reset_each_task, no
# curriculum. Measures how much of each environment's exception-task success
# comes from semantic priors rather than from feedback or from the
# overgeneralization curriculum.
#
# Motivation: billing_form solves its exception tasks 82% of the time at
# opacity 9, where the error text is the single word "Error." and carries no
# facts at all. Feedback-based learning cannot produce that number. The
# hypothesis is that its rule ("a digital download needs no shipping
# address") is recoverable from world knowledge, so the agent never needed
# the feedback channel -- while form_rules' rule ("an organization must not
# supply a phone number") has no such support and collapses to 0% the moment
# feedback stops carrying facts.
#
# Run at opacity 9 (zero-fact) AND opacity 0 (fully explicit) per
# environment. Opacity 0 is the floor check that matters here: if an agent
# fails the task even when told exactly what is wrong, with no curriculum to
# mislead it, then a zero at opacity 9 says nothing about priors -- it just
# means the task is unsolvable cold, e.g. the step budget is too tight
# without the warm-up tasks. Without that control a floor effect is
# indistinguishable from the finding.
#
# STEP BUDGET (v2). The first pass ran at the default max_steps=14 and that
# budget was BINDING, which invalidated its billing_form cell: 2 of 4 billing
# failures had already cleared all three shipping fields and ran out of moves
# before they could resubmit. A cold agent must also discover the form, which
# a curriculum-trained one does not, and billing needs three field edits to
# vehicle_form's one -- so the same budget is a much tighter constraint here.
# With the curriculum, successful opacity-9 episodes take a median of 5-6
# steps and touch the 14 ceiling, so 28 gives the zero-shot arm real headroom
# rather than a hair more. Whether the budget still binds is checked directly
# in the analysis (episodes that cleared every target field and ran out).
#
# vehicle_form and form_rules failures were NOT budget-limited even at 14 --
# 0/20 and 0/34 respectively never attempted the correct edit at all -- so
# their v1 result stands on its own; they are re-run here only so all three
# environments share one budget and remain comparable.
#
# Opacity 0 is not re-run: it was already 100% everywhere at the tighter
# budget, and raising a non-binding budget cannot change a ceiling.
#
# 3 environments x 2 conditions x 5 replicates = 30 runs x 2 exception tasks
# = 60 episodes per model. Idempotent, same as the other sweeps.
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

case "${ZEROSHOT_MODEL:-deepseek}" in
  deepseek)
    MODEL_NAME="DeepSeek-V4-Flash"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
    PORT_BASE=8780
    ;;
  grok)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    PORT_BASE=8790
    ;;
  *)
    echo "Unknown ZEROSHOT_MODEL='${ZEROSHOT_MODEL}' (expected deepseek or grok)" >&2
    exit 1
    ;;
esac

export OPENAI_BASE_URL="$AZURE_BASE_URL"
OUT_ROOT="outputs/zeroshot_control_v2/${ZEROSHOT_MODEL:-deepseek}"
LOG="$OUT_ROOT/sweep.log"
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7"

mkdir -p "$OUT_ROOT"
: > "$LOG"

offset=0
for env in form_rules vehicle_form billing_form; do
  port=$((PORT_BASE + offset)); offset=$((offset + 2))
  for condition in standard falsification; do
    for opacity in 9; do
      for rep in $REPLICATES; do
        repeat_id="${rep%%:*}"; temp="${rep##*:}"
        out_dir="$OUT_ROOT/$env/$condition/opacity_${opacity}/temp_${temp}/repeat_${repeat_id}"
        if [ -f "$out_dir/run_manifest.json" ]; then
          echo "[zeroshot] $env $condition op=$opacity r=$repeat_id (done, skip)" | tee -a "$LOG"
          continue
        fi
        echo "[zeroshot] $env $condition op=$opacity t=$temp r=$repeat_id" | tee -a "$LOG"
        "$PY" -m falsifygui.cli run \
          --config "configs/zeroshot_${env}_${condition}.yaml" \
          --set environment.feedback_opacity="$opacity" \
          --set environment.base_url="http://127.0.0.1:${port}" \
          --set agent.temperature="$temp" \
          --set agent.max_steps=28 \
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
done

echo "[zeroshot] complete" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed; re-run this script to retry just those" | tee -a "$LOG"
fi
