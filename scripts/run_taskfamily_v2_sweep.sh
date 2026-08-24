#!/usr/bin/env bash
# v2 (final) correction cells only: 2rule_explicit, 2rule_dark, 2rule_count.
# 1rule cells are unaffected by a rule-B position change and are not re-run.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

FAMILY="${FAMILY:-travel_form}"
CELL="${CELL:-2rule_dark}"
case "$FAMILY" in travel_form) BASE_PORT=8390 ;; claim_form) BASE_PORT=8490 ;;
  *) echo "Unknown FAMILY" >&2; exit 1 ;; esac

case "$CELL" in
  2rule_explicit) OPACITY=0; COUNT=""; OFF=1 ;;
  2rule_dark)     OPACITY=9; COUNT="";  OFF=2 ;;
  2rule_count)    OPACITY=9; COUNT=1;   OFF=3 ;;
  *) echo "Unknown CELL='$CELL'" >&2; exit 1 ;;
esac

UP=$(echo "$FAMILY" | tr '[:lower:]' '[:upper:]')
export FALSIFYGUI_${UP}_TASKS="configs/${FAMILY}_tasks_2rule_v2.yaml"
[ -n "$COUNT" ] && export FALSIFYGUI_SHOW_VIOLATION_COUNT=1
export OPENAI_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
PORT=$((BASE_PORT + OFF))

OUT_ROOT="outputs/taskfamily/${FAMILY}/${CELL}_v2"
LOG="$OUT_ROOT/sweep.log"
mkdir -p "$OUT_ROOT"; : > "$LOG"
echo "[tf-v2] family=$FAMILY cell=$CELL opacity=$OPACITY count=${COUNT:-off} port=$PORT" | tee -a "$LOG"

failed_runs=0
for condition in standard falsification; do
  for rep in 0:0.0 1:0.7 2:0.7 3:0.7 4:0.7; do
    r="${rep%%:*}"; t="${rep##*:}"
    d="$OUT_ROOT/$condition/temp_${t}/repeat_${r}"
    [ -f "$d/run_manifest.json" ] && { echo "[tf-v2] $condition r=$r (skip)" >> "$LOG"; continue; }
    "$PY" -m falsifygui.cli run \
      --config "configs/taskfamily_${FAMILY}_${condition}.yaml" \
      --set environment.feedback_opacity="$OPACITY" \
      --set environment.base_url="http://127.0.0.1:${PORT}" \
      --set agent.temperature="$t" \
      --set agent.model_name="grok-4.3" \
      --set seed="$((42 + r))" \
      --set logging.output_dir="$d" >> "$LOG" 2>&1 || {
      echo "[sweep] RUN FAILED (continuing): $d" | tee -a "$LOG"
      failed_runs=$((failed_runs + 1)); }
  done
done
echo "[tf-v2] complete family=$FAMILY cell=$CELL" | tee -a "$LOG"
[ "$failed_runs" -gt 0 ] && echo "[sweep] $failed_runs run(s) failed; re-run to retry" | tee -a "$LOG"
exit 0
