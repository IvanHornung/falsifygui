#!/usr/bin/env bash
# travel_form v3 -- third environment for Finding B.
#
# Preceded by a trajectory-level precondition check, which is the whole reason
# this attempt differs from the five before it. Those were validated with a
# single-shot generation probe that answers "is rule B discoverable?" -- the
# wrong question, and one that scored the failure as a success, since
# return_baggage_allowance on a one-way trip is extremely discoverable.
#
# The v3 precheck (6 episodes) gives: incomplete first submit 6/6, median 2
# submits before reaching rule B, 66% reversion of a correct rule-A repair,
# and 2/6 solved -- not at ceiling, which is the clearest difference from every
# previous attempt (the old design solved 6/6).
#
#   ARM=1rule  return_date + return_baggage_allowance blank for one_way/open_jaw
#   ARM=2rule  the same, PLUS the generically-labelled booking note
#
# Rule B sits on "Booking notes (optional)" whose LABEL is not entailed by the
# exception; only its CONTENT is (it requests a seat on the return flight,
# which a one-way booking does not have). That asymmetry is what delays the
# agent's arrival at rule B, and the delay is when the correct rule-A repair
# gets reverted.
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python

ARM="${ARM:-2rule}"
case "$ARM" in 1rule|2rule) ;; *) echo "Unknown ARM='$ARM'" >&2; exit 1 ;; esac
export FALSIFYGUI_TRAVEL_FORM_TASKS="configs/travel_form_tasks_${ARM}_v3.yaml"
export OPENAI_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
# separate ports: the app caches task instances per process, so a server
# already holding one arm's tasks would silently serve them to the other
APP_PORT=8910; [ "$ARM" = "1rule" ] && APP_PORT=8911
[ "${SHOW_COUNT:-}" = "1" ] && { export FALSIFYGUI_SHOW_VIOLATION_COUNT=1; APP_PORT=$((APP_PORT+10)); }

SUFFIX="${ARM}"; [ "${SHOW_COUNT:-}" = "1" ] && SUFFIX="${ARM}_count"
OUT="outputs/travel_v3/grok/${SUFFIX}"
mkdir -p "$OUT"; : > "$OUT/sweep.log"
echo "[travel-v3] arm=$ARM count=${SHOW_COUNT:-0} tasks=$FALSIFYGUI_TRAVEL_FORM_TASKS port=$APP_PORT" | tee -a "$OUT/sweep.log"

failed=0
for cond in standard falsification; do
  for op in ${OPACITIES:-0 9}; do
    for rep in 0:0.0 1:0.7 2:0.7 3:0.7 4:0.7; do
      r="${rep%%:*}"; t="${rep##*:}"
      d="$OUT/$cond/opacity_${op}/temp_${t}/repeat_${r}"
      [ -f "$d/run_manifest.json" ] && continue
      echo "[travel-v3] $cond op=$op r=$r" >> "$OUT/sweep.log"
      "$PY" -m falsifygui.cli run \
        --config "configs/taskfamily_travel_form_${cond}.yaml" \
        --set environment.feedback_opacity="$op" \
        --set environment.base_url="http://127.0.0.1:${APP_PORT}" \
        --set agent.temperature="$t" --set agent.model_name=grok-4.3 \
        --set seed="$((42 + r))" --set logging.output_dir="$d" >> "$OUT/sweep.log" 2>&1 \
        || { echo "[sweep] RUN FAILED (continuing): $d" | tee -a "$OUT/sweep.log"; failed=$((failed+1)); }
    done
  done
done
echo "[travel-v3] complete (arm=$SUFFIX)" | tee -a "$OUT/sweep.log"
[ "$failed" -gt 0 ] && echo "[sweep] $failed run(s) failed; re-run to retry" | tee -a "$OUT/sweep.log"
exit 0
