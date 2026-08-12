#!/usr/bin/env bash
# Replicate experiment at a single fixed opacity level (2), across all three
# exception rules, to test whether the "100% success" / "standard ==
# falsification" claims from the single-sample (temperature=0) sweeps hold
# up under real stochastic sampling -- or were an artifact of each cell
# being exactly one deterministic trajectory.
#
# Per (rule, condition): 1 replicate at temperature=0 (the deterministic
# baseline -- reuses/extends the existing sweeps' setting) + 3 replicates at
# temperature=0.7 (the actual new information). 3 rules x 2 conditions x
# 4 replicates = 24 runs, 48 episodes.
#
# Idempotent: skips any combo that already has a run_manifest.json.
set -euo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python
OUT_ROOT=outputs/opacity2_replicates
LOG=$OUT_ROOT/sweep.log

declare -A BASE_URL=(
  [form_rules]="http://127.0.0.1:8700"
  [billing_form]="http://127.0.0.1:8701"
  [vehicle_form]="http://127.0.0.1:8702"
)
declare -A CONFIG_PREFIX=(
  [form_rules]="experiment"
  [billing_form]="billing_form"
  [vehicle_form]="vehicle_form"
)

RULES="form_rules billing_form vehicle_form"
CONDITIONS="standard falsification"

mkdir -p "$OUT_ROOT"
: > "$LOG"

total=0
for rule in $RULES; do
  for condition in $CONDITIONS; do
    total=$((total + 4)) # 1 temp0 + 3 temp0.7
  done
done
echo "[sweep] $total runs planned (opacity=2, 3 rules x 2 conditions x 4 replicates)" | tee -a "$LOG"

run_n=0
for rule in $RULES; do
  base_url="${BASE_URL[$rule]}"
  config_prefix="${CONFIG_PREFIX[$rule]}"
  for condition in $CONDITIONS; do
    config="configs/${config_prefix}_${condition}_opacity_sweep.yaml"

    # 1 deterministic replicate (temperature 0, matches prior sweeps)
    run_n=$((run_n + 1))
    out_dir="$OUT_ROOT/$rule/$condition/temp_0.0/repeat_0"
    if [ -f "$out_dir/run_manifest.json" ]; then
      echo "[sweep] ($run_n/$total) $rule/$condition temp=0.0 repeat=0 -> $out_dir (skip)" | tee -a "$LOG"
    else
      echo "[sweep] ($run_n/$total) $rule/$condition temp=0.0 repeat=0 -> $out_dir" | tee -a "$LOG"
      "$PY" -m falsifygui.cli run --config "$config" \
        --set environment.feedback_opacity=2 \
        --set environment.base_url="$base_url" \
        --set agent.temperature=0.0 \
        --set seed=42 \
        --set logging.output_dir="$out_dir" \
        >> "$LOG" 2>&1
    fi

    # 3 stochastic replicates (temperature 0.7)
    for i in 1 2 3; do
      run_n=$((run_n + 1))
      out_dir="$OUT_ROOT/$rule/$condition/temp_0.7/repeat_${i}"
      if [ -f "$out_dir/run_manifest.json" ]; then
        echo "[sweep] ($run_n/$total) $rule/$condition temp=0.7 repeat=$i -> $out_dir (skip)" | tee -a "$LOG"
        continue
      fi
      echo "[sweep] ($run_n/$total) $rule/$condition temp=0.7 repeat=$i -> $out_dir" | tee -a "$LOG"
      "$PY" -m falsifygui.cli run --config "$config" \
        --set environment.feedback_opacity=2 \
        --set environment.base_url="$base_url" \
        --set agent.temperature=0.7 \
        --set seed="$((42 + i))" \
        --set logging.output_dir="$out_dir" \
        >> "$LOG" 2>&1
    done
  done
done

echo "[sweep] all $total runs complete" | tee -a "$LOG"
