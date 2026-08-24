#!/usr/bin/env bash
# v3b: the optional-marker minimal pair on appointment_form.
# ARM=optmarked|plain selects the template (label with/without "(optional)").
# CELL selects rules + opacity + count.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

ARM="${ARM:-optmarked}"; CELL="${CELL:-2rule_dark}"
case "$ARM" in
  optmarked) PLAIN=""; APORT=0 ;;
  plain)     PLAIN=1;  APORT=40 ;;
  *) echo "Unknown ARM" >&2; exit 1 ;;
esac
case "$CELL" in
  1rule_dark)     TASKS=1rule; OPACITY=9; COUNT=""; OFF=1 ;;
  2rule_explicit) TASKS=2rule; OPACITY=0; COUNT=""; OFF=2 ;;
  2rule_dark)     TASKS=2rule; OPACITY=9; COUNT=""; OFF=3 ;;
  2rule_count)    TASKS=2rule; OPACITY=9; COUNT=1;  OFF=4 ;;
  *) echo "Unknown CELL" >&2; exit 1 ;;
esac

export FALSIFYGUI_APPOINTMENT_FORM_TASKS="configs/appointment_form_tasks_${TASKS}.yaml"
[ -n "$PLAIN" ] && export FALSIFYGUI_PLAIN_LABEL=1
[ -n "$COUNT" ] && export FALSIFYGUI_SHOW_VIOLATION_COUNT=1
export OPENAI_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
PORT=$((8530 + APORT + OFF))

OUT_ROOT="outputs/v3/${ARM}/${CELL}"; LOG="$OUT_ROOT/sweep.log"
mkdir -p "$OUT_ROOT"; : > "$LOG"
echo "[v3] arm=$ARM cell=$CELL tasks=$TASKS opacity=$OPACITY count=${COUNT:-off} plain=${PLAIN:-off} port=$PORT" | tee -a "$LOG"

failed=0
for condition in standard falsification; do
  for rep in 0:0.0 1:0.7 2:0.7 3:0.7 4:0.7; do
    r="${rep%%:*}"; t="${rep##*:}"
    d="$OUT_ROOT/$condition/temp_${t}/repeat_${r}"
    [ -f "$d/run_manifest.json" ] && continue
    "$PY" -m falsifygui.cli run \
      --config "configs/taskfamily_appointment_form_${condition}.yaml" \
      --set environment.feedback_opacity="$OPACITY" \
      --set environment.base_url="http://127.0.0.1:${PORT}" \
      --set agent.temperature="$t" --set agent.model_name="grok-4.3" \
      --set seed="$((42 + r))" --set logging.output_dir="$d" >> "$LOG" 2>&1 || {
      echo "[sweep] RUN FAILED: $d" | tee -a "$LOG"; failed=$((failed+1)); }
  done
done
echo "[v3] complete arm=$ARM cell=$CELL" | tee -a "$LOG"
[ "$failed" -gt 0 ] && echo "[sweep] $failed failed; re-run to retry" | tee -a "$LOG"
exit 0
