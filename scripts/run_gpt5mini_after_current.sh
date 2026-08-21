#!/usr/bin/env bash
# Queues the gpt-5.4-mini-1 arm to start once the currently-running sweeps
# finish, instead of alongside them.
#
# Why chained rather than concurrent: gpt-5.4-mini-1 and grok-4.3 are
# deployments on the SAME Azure host (services.ai.azure.com) and share its
# rate limit. The running sweeps had already absorbed 71 retries when this was
# written, so adding a third consumer of that quota would slow every arm
# rather than finish this one sooner. Total throughput is capped by the
# deployment, not by how many processes are waiting on it.
#
# What it runs: all three environments at opacity {0,9}, both conditions,
# 5 replicates. That is the contrast the headline result rests on -- every
# environment recovers at fully-explicit feedback, and they diverge at
# zero-fact feedback -- so a third model is the cheapest available answer to
# "you only tested two mid-tier models". The full opacity ladder is
# deliberately not re-run here; its shape is already established on two
# models and would cost 3x the wall clock for a third.
#
# Each arm is idempotent, so if this is interrupted it resumes without
# re-paying for completed cells.
set -uo pipefail

cd "$(dirname "$0")/.."
LOG=outputs/gpt5mini_chained.log
mkdir -p outputs
: > "$LOG"

echo "[chain] waiting for current sweeps to finish..." | tee -a "$LOG"
while pgrep -f 'run_isolation[23]_|run_zeroshot_control|run_counterfactual_billing' >/dev/null; do
  sleep 120
done
echo "[chain] current sweeps done at $(date -u +%FT%TZ); starting gpt5mini arm" | tee -a "$LOG"

# .env holds the Azure key; the CLI loads it too, but the sweep scripts read
# OPENAI_API_KEY from the environment they inherit.
set -a; . ./.env; set +a

for spec in \
  "isolation1_vehicle_opacity_sweep:ISOLATION1_MODEL:ISOLATION1_OPACITY_LEVELS" \
  "isolation2_billing_opacity_sweep:ISOLATION2_MODEL:ISOLATION2_OPACITY_LEVELS" \
  "isolation3_form_rules_opacity_sweep:ISOLATION3_MODEL:ISOLATION3_OPACITY_LEVELS"
do
  script="${spec%%:*}"; rest="${spec#*:}"
  model_var="${rest%%:*}"; opac_var="${rest##*:}"
  echo "[chain] === scripts/run_${script}.sh (gpt5mini) ===" | tee -a "$LOG"
  env "${model_var}=gpt5mini" "${opac_var}=0 9" \
    bash "scripts/run_${script}.sh" >> "$LOG" 2>&1
  echo "[chain] exit=$? for $script" | tee -a "$LOG"
done

echo "[chain] all gpt5mini arms complete at $(date -u +%FT%TZ)" | tee -a "$LOG"
