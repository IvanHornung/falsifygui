#!/usr/bin/env bash
# Isolation-1: vehicle_form only, memory_mode: persistent, opacity in
# {0,3,6,9} (four representative rungs, not the full 0-9 ladder) x condition
# in {standard, falsification} x 5 replicates (repeat_0 at temperature=0.0
# deterministic baseline, repeat_1..4 at temperature=0.7 -- a single greedy
# trajectory at n=1 per cell can only ever show a step function, so these
# replicates are what actually lets a gradient/effect-size be measured).
# Full 5-task curriculum per run (see configs/vehicle_form_tasks.yaml), not
# just the two exception tasks, so success_rate.normal_tasks is populated.
#
# WHICH RUNGS TO RUN ON A FRESH MODEL OR ENVIRONMENT: "0 3 9", not the full
# ladder. The ladder is a threshold, not a dose (PAPER.md 4.1/3.2): on the one
# model that ran all four fact rungs, recovery was 20/20 / 20/20 / 20/20 /
# 19/20 at levels 0/1/2/3, and levels 4-9 are a zero-fact floor by
# construction. Levels 1, 2, 5, 6, 7 and 8 buy nothing that 0, 3 and 9 do not
# already give, so running them is ~half a sweep spent resolving an axis the
# instrument does not resolve. Keep opacity 0: every other family in this
# project is anchored at 0/9, and dropping it would cost comparability for a
# saving that op1/op2 already provide. Keep opacity 3 despite the null against
# op0 -- it is the *minimal* fact rung, so a ceiling there bounds the whole
# fact tier, which a ceiling at op0 does not. NB: op3 is also where the
# harness nudge fires most in the fact tier (20-40% of episodes in the two
# sweeps below); see designs/harness_nudge_ablation.md before treating its
# ceiling as clean.
#
# OPACITY_LEVELS below is currently "4 5" -- an incremental append to the
# already-completed 0/3/6/9 sweep (200 episodes), to localize exactly where
# the opacity-6 collapse starts. Idempotent skip (below) means listing all
# six levels here would be equally safe (0/3/6/9 already have manifests and
# get skipped instantly), but restricting to 4/5 keeps the run-plan count
# accurate to what's actually new. Requires the opacity-5 field-leak fix
# (vehicle_form's GRADED_GENERIC_TAIL no longer says "plate") and the
# level-4 narrowing-effect fix (_NO_FACTS no longer says "fields") to
# already be landed, or this incremental run would be measuring a different
# ladder than 0/3/6/9 did.
#
# 2 conditions x 4 opacity levels x 5 replicates = 40 CLI invocations x 5
# tasks = 200 episodes total. See configs/isolation1_vehicle_form_
# falsification.yaml for the full rationale on why vehicle_form /
# memory_mode: persistent are fixed rather than swept in this isolation.
#
# Requires the gave_up_rate / failure_not_gave_up_rate metrics fix AND the
# hypothesis_metrics.py field-hardcoding fix to already be landed -- both
# are, as of the run this comment describes. The earlier n=1 gemini-3.6-flash
# pass was moved to outputs/isolation1_vehicle_opacity_sweep_gemini_n1/
# rather than mixed into this run's repeat_0, since mixing models within one
# replicate set would make the temperature/replicate axis meaningless.
#
# Uses a fresh port (not 8000/8002/8600/8601/8700-8702, all already used by
# other sweeps in this repo) to avoid a stale dev-server hang.
#
# Idempotent: skips any (condition, opacity, temp, repeat) combo that
# already has a run_manifest.json, so a prior partial run (e.g. interrupted
# by a rate limit) isn't re-paid-for.
#
# Model swap: set ISOLATION1_MODEL=deepseek (default) or =grok to pick a
# known profile (model name, Azure base_url, and output dir all move
# together -- the two models live on different Azure hostnames on this
# resource, so OPENAI_BASE_URL must switch with MODEL_NAME or requests
# silently go to the wrong deployment). Each profile's runs land in their
# own OUT_ROOT so datasets never mix, mirroring how the earlier
# gemini-3.6-flash n=1 pass was kept in its own directory. Any of
# ISOLATION1_MODEL_NAME / ISOLATION1_BASE_URL (Azure endpoint, not the app
# server) / ISOLATION1_OUT_ROOT / ISOLATION1_OPACITY_LEVELS can still be set
# individually to override a profile default.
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

case "${ISOLATION1_MODEL:-deepseek}" in
  deepseek)
    DEFAULT_MODEL_NAME="DeepSeek-V4-Flash"
    DEFAULT_AZURE_BASE_URL="https://ivanhor2003-6937-resource.openai.azure.com/openai/v1"
    DEFAULT_OUT_ROOT="outputs/isolation1_vehicle_opacity_sweep"
    # 0/3/6/9 already complete for this model; 4/5 is the pending gap-fill.
    DEFAULT_OPACITY_LEVELS="4 5"
    ;;
  grok)
    DEFAULT_MODEL_NAME="grok-4.3"
    DEFAULT_AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    DEFAULT_OUT_ROOT="outputs/isolation1_vehicle_opacity_sweep_grok"
    # Historical: this model ran the full 0-9 ladder, which is what produced
    # the within-fact-tier null that says the extra rungs were not needed.
    # A fresh model should use "0 3 9" (see the header) -- this list is left
    # as-is only because every cell in it already exists and is skipped.
    DEFAULT_OPACITY_LEVELS="0 3 4 5 6 9"
    ;;
  gpt5mini)
    DEFAULT_MODEL_NAME="gpt-5.4-mini-1"
    DEFAULT_AZURE_BASE_URL="https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"
    DEFAULT_OUT_ROOT="outputs/isolation1_vehicle_opacity_sweep_gpt5mini"
    # "0 3 9" is the recommended set for any further model added here.
    DEFAULT_OPACITY_LEVELS="0 9"
    ;;
  *)
    echo "Unknown ISOLATION1_MODEL='${ISOLATION1_MODEL}' (expected deepseek, grok or gpt5mini)" >&2
    exit 1
    ;;
esac

export OPENAI_BASE_URL="${ISOLATION1_BASE_URL:-$DEFAULT_AZURE_BASE_URL}"
MODEL_NAME="${ISOLATION1_MODEL_NAME:-$DEFAULT_MODEL_NAME}"
OUT_ROOT="${ISOLATION1_OUT_ROOT:-$DEFAULT_OUT_ROOT}"
OPACITY_LEVELS="${ISOLATION1_OPACITY_LEVELS:-$DEFAULT_OPACITY_LEVELS}"
LOG=$OUT_ROOT/sweep.log
BASE_URL="http://127.0.0.1:8703"

# repeat_id:temperature pairs -- repeat_0 is the deterministic baseline,
# repeat_1..4 are the temperature=0.7 replicates.
REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    for _rep in $REPLICATES; do
      total=$((total + 1))
    done
  done
done

echo "[isolation1] $total runs planned (model=$MODEL_NAME)" | tee -a "$LOG"

run_n=0
failed_runs=0
for condition in standard falsification; do
  for opacity in $OPACITY_LEVELS; do
    for rep in $REPLICATES; do
      repeat_id="${rep%%:*}"
      temp="${rep##*:}"
      run_n=$((run_n + 1))
      out_dir="$OUT_ROOT/$condition/opacity_${opacity}/temp_${temp}/repeat_${repeat_id}"
      if [ -f "$out_dir/run_manifest.json" ]; then
        echo "[isolation1] ($run_n/$total) condition=$condition opacity=$opacity temp=$temp repeat=$repeat_id -> $out_dir (already done, skipping)" | tee -a "$LOG"
        continue
      fi
      echo "[isolation1] ($run_n/$total) condition=$condition opacity=$opacity temp=$temp repeat=$repeat_id -> $out_dir" | tee -a "$LOG"
      "$PY" -m falsifygui.cli run \
        --config "configs/isolation1_vehicle_form_${condition}.yaml" \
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

echo "[isolation1] all $total runs complete" | tee -a "$LOG"
if [ "$failed_runs" -gt 0 ]; then
  echo "[sweep] $failed_runs run(s) failed; re-run this script to retry just those" | tee -a "$LOG"
fi
