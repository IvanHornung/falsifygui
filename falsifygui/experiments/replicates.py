"""Replicate-arm expansion: one config in, one run per arm out.

Each arm is a complete, ordinary `run_experiment` call with its own derived
config -- own seed, own temperature, own output directory -- so everything
downstream (manifest, episodes.jsonl, evaluate, summary tooling) works on an
arm exactly as it works on a single run. The sweep scripts' bash loops did
this correctly; this moves the loop into config where the next person can
see it, override one field of it, and not re-implement it.

Layout under the configured output_dir:

    <output_dir>/repeat_0_temp_0.0/     <- deterministic reference arm(s)
    <output_dir>/repeat_1_temp_0.7/
    <output_dir>/repeat_2_temp_0.7/
    ...

Idempotent the same way the sweep scripts are: an arm whose directory
already holds a run_manifest.json (written at the very end of a successful
run) is skipped, so an interrupted invocation resumes without re-paying for
completed arms.
"""

from __future__ import annotations

from pathlib import Path

from .config import ExperimentConfig
from .runner import run_experiment


def expand_replicate_arms(config: ExperimentConfig) -> list[ExperimentConfig]:
    """Derive one complete single-run config per replicate arm."""
    replicates = config.replicates
    if replicates is None:
        raise ValueError("expand_replicate_arms needs a config with a replicates block")

    arms: list[ExperimentConfig] = []
    total = replicates.deterministic + replicates.sampled
    base_dir = Path(config.logging.output_dir)
    for index in range(total):
        temperature = (
            0.0 if index < replicates.deterministic else replicates.sampling_temperature
        )
        arm = config.model_copy(deep=True)
        arm.replicates = None  # an arm is an ordinary run
        arm.seed = config.seed + index
        arm.agent.temperature = temperature
        arm.experiment_name = f"{config.experiment_name}-repeat{index}"
        arm.logging.output_dir = str(base_dir / f"repeat_{index}_temp_{temperature}")
        arms.append(arm)
    return arms


def arm_is_complete(arm: ExperimentConfig) -> bool:
    return (Path(arm.logging.output_dir) / "run_manifest.json").exists()


def run_replicated(config: ExperimentConfig) -> Path:
    """Run every arm of a replicated experiment; returns the parent directory."""
    arms = expand_replicate_arms(config)
    parent = Path(config.logging.output_dir)
    for number, arm in enumerate(arms, start=1):
        label = Path(arm.logging.output_dir).name
        if arm_is_complete(arm):
            print(f"[replicates] ({number}/{len(arms)}) {label}: already complete, skipping")
            continue
        print(
            f"[replicates] ({number}/{len(arms)}) {label}: "
            f"seed={arm.seed} temperature={arm.agent.temperature}"
        )
        run_experiment(arm)
    return parent
