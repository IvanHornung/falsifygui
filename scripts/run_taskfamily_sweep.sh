#!/usr/bin/env bash
# Task-family generalisation study. See DESIGN_task_families.md (frozen before
# these environments existed) for the design, predictions and sanity gates.
#
# Five cells per family, all with everything held constant against the billing
# and vehicle experiments -- model, prompting conditions, memory_mode
# persistent, max_steps 14, 5 replicates, same evaluation:
#
#   CELL=1rule_explicit   opacity 0, rule A only      sanity: solvable when revealed
#   CELL=1rule_dark       opacity 9, rule A only      baseline: one hidden rule
#   CELL=2rule_explicit   opacity 0, rules A+B        control: two rules named in turn
#   CELL=2rule_dark       opacity 9, rules A+B        the prediction
#   CELL=2rule_count      opacity 9, rules A+B, count the intervention
#
# The count cell differs from 2rule_dark ONLY by FALSIFYGUI_SHOW_VIOLATION_COUNT,
# which appends "(N issues remaining)" -- progress information, no identity
# information, opacity rung unchanged.
#
# Each cell gets its own port: the app caches task instances per process, so a
# server already running one arm's tasks would silently serve them to another.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

FAMILY="${FAMILY:-travel_form}"
CELL="${CELL:-2rule_dark}"
case "$FAMILY" in travel_form) BASE_PORT=8300 ;; claim_form) BASE_PORT=8400 ;;
  *) echo "Unknown FAMILY='$FAMILY'" >&2; exit 1 ;; esac

case "$CELL" in
  1rule_explicit) ARM=1rule; OPACITY=0; COUNT=""; OFF=1 ;;
  1rule_dark)     ARM=1rule; OPACITY=9; COUNT=""; OFF=2 ;;
  2rule_explicit) ARM=2rule; OPACITY=0; COUNT=""; OFF=3 ;;
  2rule_dark)     ARM=2rule; OPACITY=9; COUNT=""; OFF=4 ;;
  2rule_count)    ARM=2rule; OPACITY=9; COUNT=1;  OFF=5 ;;
  *) echo "Unknown CELL='$CELL'" >&2; exit 1 ;;
esac

UP=$(echo "$FAMILY" | tr '[:lower:]' '[:upper:]')
export FALSIFYGUI_${UP}_TASKS="configs/${FAMILY}_tasks_${ARM}.yaml"
[ -n "$COUNT" ] && export FALSIFYGUI_SHOW_VIOLATION_COUNT=1
export OPENAI_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
MODEL_NAME="grok-4.3"
PORT=$((BASE_PORT + OFF))

OUT_ROOT="outputs/taskfamily/${FAMILY}/${CELL}"
LOG="$OUT_ROOT/sweep.log"
mkdir -p "$OUT_ROOT"; : > "$LOG"
echo "[tf] family=$FAMILY cell=$CELL arm=$ARM opacity=$OPACITY count=${COUNT:-off} port=$PORT" | tee -a "$LOG"

failed_runs=0
for condition in standard falsification; do
  for rep in 0:0.0 1:0.7 2:0.7 3:0.7 4:0.7; do
    r="${rep%%:*}"; t="${rep##*:}"
    d="$OUT_ROOT/$condition/temp_${t}/repeat_${r}"
    [ -f "$d/run_manifest.json" ] && { echo "[tf] $condition r=$r (skip)" >> "$LOG"; continue; }
    echo "[tf] $condition t=$t r=$r" | tee -a "$LOG"
    "$PY" -m falsifygui.cli run \
      --config "configs/taskfamily_${FAMILY}_${condition}.yaml" \
      --set environment.feedback_opacity="$OPACITY" \
      --set environment.base_url="http://127.0.0.1:${PORT}" \
      --set agent.temperature="$t" \
      --set agent.model_name="$MODEL_NAME" \
      --set seed="$((42 + r))" \
      --set logging.output_dir="$d" >> "$LOG" 2>&1 || {
      echo "[sweep] RUN FAILED (continuing): $d" | tee -a "$LOG"
      failed_runs=$((failed_runs + 1)); }
  done
done
echo "[tf] complete family=$FAMILY cell=$CELL" | tee -a "$LOG"
[ "$failed_runs" -gt 0 ] && echo "[sweep] $failed_runs run(s) failed; re-run to retry" | tee -a "$LOG"
exit 0
