#!/usr/bin/env bash
# Harness nudge ablation: how much of a published result is the environment,
# and how much is text the harness injected that no condition asked for?
#
# Design, predictions, falsification criteria and the worst-case bound that
# chose these cells: designs/harness_nudge_ablation.md. Read it before reading
# any results. Exposure numbers: python scripts/nudge_table.py
#
# The manipulation is FALSIFYGUI_DISABLE_NUDGES, which suppresses all three
# nudge texts AND both hard stops (see llm_agent.py). Everything else is held
# identical: same configs, tasks, model, prompts, horizon, memory mode, seeds,
# temperature convention, success criterion and opacity rung.
#
# Unlike the feedback arms, this switch is NOT visible on the app server's
# /health -- the nudges live in the agent process, not the environment -- so
# `_assert_feedback_arm_matches` cannot catch a mis-set cell and the run
# manifest's `harness_arm.nudges_enabled` is the only provenance there is.
# Both nudge arms therefore run under ONE script invocation per cell, so the
# switch is set by the loop that also chooses the output directory rather than
# by whatever happened to be exported in an interactive shell. Each cell is
# also read back from its own manifest after it runs.
#
# CELL=vehicle (default, the only cell still part of the plan). grok x
#   vehicle_form at opacity 9 AND opacity 3.
#   Op9 is the cliff figure. Op3 is PAPER.md 4.1's within-region null, which
#   compares an op0 arm at 0/40 nudged against an op3 arm at 20-40% nudged and
#   flips to p = 0.000185 under the worst-case bound. Opacity 0 is not re-run:
#   at 0/40 nudged it is already its own control.
# CELL=zeroshot. RETIRED, not run. 67% of this dataset's solves were in
#   nudged episodes and ALL SIX of its vehicle_form solves were, so PAPER.md
#   5.4's zero-shot vehicle/billing numbers and the "+40 points" claim built on
#   them were retired outright (PAPER.md 5.4/5.7) rather than ablated: the
#   nudge fires only on already-stuck episodes, so nudged and non-nudged
#   episodes were never comparable, and the same question is already answered
#   by the generation probe (PAPER.md 4.2b), which this nudge cannot touch at
#   all (a single blind LLM call, no browser loop, no steps). Kept runnable
#   only in case that resolution is ever revisited.
# CELL=rulecount. Never needed -- zero nudged-and-solved episodes in this
#   dataset, so its numbers cannot move by construction. Kept runnable only in
#   case a future claim about this family needs it.
#
# 2 nudge arms x 2 conditions x 5 replicates x 5 tasks = 100 episodes per
# environment-rung, of which 40 are exception episodes. Existing nudges-on
# cells elsewhere in outputs/ are deliberately NOT reused as the control half:
# they predate `harness_nudges` logging, so their exposure is reconstructed by
# replay rather than recorded.
#
# Idempotent: a cell with run_manifest.json is skipped, so an interrupted
# sweep resumes for free and nothing already paid for is re-paid. A single
# failed run must NOT abort the sweep (same rationale as every other runner
# here): failures are counted and reported, re-run to retry just those.
set -uo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python

# Neither feedback arm belongs in this comparison -- the manipulation is the
# agent-side nudge, on the plain `Error.` reference channel. Unset rather than
# assumed absent: an inherited value from an interactive shell should not be
# what discovers this.
unset FALSIFYGUI_SHOW_VIOLATION_COUNT
unset FALSIFYGUI_SHOW_PROGRESS

GROK_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
DEEPSEEK_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
EXTRA_SET=""

case "${CELL:-vehicle}" in
  zeroshot)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="$GROK_URL"
    CONFIG_TEMPLATE="configs/zeroshot_%ENV%_%COND%.yaml"
    ENVS="vehicle_form billing_form"
    OPACITY_LEVELS="9"
    # The v2 zero-shot budget. A cold agent must also discover the form, and
    # the v1 control was invalidated by a 14-step ceiling that bound. Must
    # match, or this measures the budget instead of the nudge.
    EXTRA_SET="--set agent.max_steps=28"
    # Ports of their own. `ensure_app_running` reuses any healthy server
    # already listening, and this project has lost a sweep to exactly that.
    # Verify with `netstat -an | grep <port>`; lsof under-reports here.
    PORT_BASE=8940
    OUT_ROOT="outputs/nudge_ablation/zeroshot_grok"
    ;;
  vehicle)
    MODEL_NAME="grok-4.3"
    AZURE_BASE_URL="$GROK_URL"
    CONFIG_TEMPLATE="configs/isolation1_%ENV%_%COND%.yaml"
    ENVS="vehicle_form"
    OPACITY_LEVELS="9 3"
    PORT_BASE=8944
    OUT_ROOT="outputs/nudge_ablation/vehicle_form_grok"
    ;;
  rulecount)
    MODEL_NAME="DeepSeek-V4-Flash"
    AZURE_BASE_URL="$DEEPSEEK_URL"
    CONFIG_TEMPLATE="configs/rulecount_%ENV%_%COND%.yaml"
    ENVS="billing_form"
    OPACITY_LEVELS="9"
    export FALSIFYGUI_BILLING_FORM_TASKS="configs/billing_form_tasks_2rule.yaml"
    PORT_BASE=8946
    OUT_ROOT="outputs/nudge_ablation/rulecount_billing_2rule_deepseek"
    ;;
  *)
    echo "Unknown CELL='${CELL}' (expected zeroshot, vehicle or rulecount)" >&2; exit 1 ;;
esac

export OPENAI_BASE_URL="$AZURE_BASE_URL"
OPACITY_LEVELS="${NUDGE_OPACITY_LEVELS:-$OPACITY_LEVELS}"
LOG="$OUT_ROOT/sweep.log"
# repeat 0 at temperature 0, the rest at 0.7 -- the convention every arm in
# this project uses, kept so these cells stay comparable to the published ones.
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for _n in on off; do for _e in $ENVS; do for _o in $OPACITY_LEVELS; do
  for _c in standard falsification; do for _r in $REPLICATES; do total=$((total + 1)); done; done
done; done; done
echo "[nudge] $total runs planned (cell=${CELL:-vehicle}, model=$MODEL_NAME, envs=[$ENVS], opacity=[$OPACITY_LEVELS])" | tee -a "$LOG"

run_n=0
failed_runs=0
for nudges in on off; do
  if [ "$nudges" = "off" ]; then export FALSIFYGUI_DISABLE_NUDGES=1; else unset FALSIFYGUI_DISABLE_NUDGES; fi
  offset=0
  for env in $ENVS; do
    port=$((PORT_BASE + offset)); offset=$((offset + 2))
    for opacity in $OPACITY_LEVELS; do
      for condition in standard falsification; do
        for rep in $REPLICATES; do
          repeat_id="${rep%%:*}"; temp="${rep##*:}"
          run_n=$((run_n + 1))
          config="${CONFIG_TEMPLATE/\%ENV\%/$env}"; config="${config/\%COND\%/$condition}"
          out_dir="$OUT_ROOT/nudges_${nudges}/$env/$condition/opacity_${opacity}/temp_${temp}/repeat_${repeat_id}"
          if [ -f "$out_dir/run_manifest.json" ]; then
            echo "[nudge] ($run_n/$total) nudges=$nudges $env $condition op=$opacity r=$repeat_id (done, skip)" | tee -a "$LOG"
            continue
          fi
          echo "[nudge] ($run_n/$total) nudges=$nudges $env $condition op=$opacity t=$temp r=$repeat_id" | tee -a "$LOG"
          "$PY" -m falsifygui.cli run \
            --config "$config" \
            --set environment.feedback_opacity="$opacity" \
            --set environment.base_url="http://127.0.0.1:${port}" \
            --set agent.temperature="$temp" \
            --set agent.model_name="$MODEL_NAME" \
            --set seed="$((42 + repeat_id))" \
            --set logging.output_dir="$out_dir" \
            $EXTRA_SET \
            >> "$LOG" 2>&1 || {
            echo "[sweep] RUN FAILED (continuing): $out_dir" | tee -a "$LOG"
            failed_runs=$((failed_runs + 1))
          }
          # The arm this cell was supposed to run, read back from what the run
          # actually recorded. The only check available -- there is no /health
          # equivalent for an agent-side switch.
          if [ -f "$out_dir/run_manifest.json" ]; then
            got=$("$PY" -c "import json,sys; print(json.load(open(sys.argv[1]))['harness_arm']['nudges_enabled'])" "$out_dir/run_manifest.json" 2>/dev/null)
            if [ "$nudges" = "on" ]; then want=True; else want=False; fi
            if [ "$got" != "$want" ]; then
              echo "[sweep] ARM MISMATCH: $out_dir recorded nudges_enabled=$got, expected $want" | tee -a "$LOG"
              failed_runs=$((failed_runs + 1))
            fi
          fi
        done
      done
    done
  done
done
unset FALSIFYGUI_DISABLE_NUDGES

echo "[nudge] complete" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed or mismatched; re-run this script to retry just those" | tee -a "$LOG"
fi
