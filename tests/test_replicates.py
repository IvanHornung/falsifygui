"""Replicate expansion and the memory_mode contract (option (a)):
loud warning on legacy configs, hard error only in the replicated schema."""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest

from falsifygui.experiments.config import ExperimentConfig, ReplicateConfig
from falsifygui.experiments.replicates import (
    arm_is_complete,
    expand_replicate_arms,
    run_replicated,
)


def _config(**top_level):
    raw = {
        "experiment_name": "rep_test",
        "prompt_strategy": "baseline",
        "tasks": {"order": ["individual_001", "organization_exception_001"]},
        "logging": {"output_dir": "outputs/rep_test"},
        **top_level,
    }
    return ExperimentConfig.model_validate(raw)


def _replicated(**top_level):
    top_level.setdefault("replicates", {"deterministic": 1, "sampled": 4})
    top_level.setdefault("memory_mode", "reset_each_task")
    return _config(**top_level)


# --- expansion -------------------------------------------------------------


def test_default_design_is_one_deterministic_plus_four_sampled():
    arms = expand_replicate_arms(_replicated())
    assert len(arms) == 5
    assert [a.agent.temperature for a in arms] == [0.0, 0.7, 0.7, 0.7, 0.7]
    assert [a.seed for a in arms] == [42, 43, 44, 45, 46]


def test_arms_are_ordinary_runs_with_distinct_outputs():
    arms = expand_replicate_arms(_replicated())
    assert all(a.replicates is None for a in arms)
    dirs = [a.logging.output_dir for a in arms]
    assert len(set(dirs)) == len(dirs)
    assert dirs[0].endswith("repeat_0_temp_0.0")
    assert dirs[-1].endswith("repeat_4_temp_0.7")
    names = [a.experiment_name for a in arms]
    assert names[0] == "rep_test-repeat0" and len(set(names)) == len(names)


def test_sampling_temperature_is_configurable():
    config = _replicated(
        replicates={"deterministic": 0, "sampled": 2, "sampling_temperature": 1.0}
    )
    arms = expand_replicate_arms(config)
    assert [a.agent.temperature for a in arms] == [1.0, 1.0]


def test_expansion_does_not_mutate_the_parent():
    config = _replicated()
    expand_replicate_arms(config)
    assert config.replicates is not None
    assert config.seed == 42


# --- run_replicated --------------------------------------------------------


def test_run_replicated_skips_completed_arms(tmp_path, monkeypatch):
    config = _replicated(logging={"output_dir": str(tmp_path / "cell")})

    ran = []

    def fake_run(arm):
        ran.append(arm.experiment_name)
        out = Path(arm.logging.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "run_manifest.json").write_text("{}")
        return out

    monkeypatch.setattr("falsifygui.experiments.replicates.run_experiment", fake_run)

    run_replicated(config)
    assert len(ran) == 5
    ran.clear()
    run_replicated(config)  # second invocation: everything already complete
    assert ran == []
    assert all(arm_is_complete(a) for a in expand_replicate_arms(config))


# --- the memory_mode contract ----------------------------------------------


def test_replicated_schema_requires_an_explicit_memory_mode():
    with pytest.raises(ValueError, match="memory_mode explicitly"):
        _config(replicates={"deterministic": 1, "sampled": 2})


def test_replicated_schema_rejects_silent_carryover():
    with pytest.raises(ValueError, match="allow_carryover"):
        _config(replicates={"sampled": 2}, memory_mode="persistent")


def test_replicated_schema_allows_chosen_carryover():
    config = _config(
        replicates={"sampled": 2}, memory_mode="persistent", allow_carryover=True
    )
    assert config.memory_mode == "persistent"


def test_replicated_persistent_single_task_needs_no_carveout():
    config = ExperimentConfig.model_validate(
        {
            "experiment_name": "one_task",
            "prompt_strategy": "baseline",
            "tasks": {"order": ["individual_001"]},
            "logging": {"output_dir": "outputs/one_task"},
            "memory_mode": "persistent",
            "replicates": {"sampled": 2},
        }
    )
    assert config.replicates is not None


def test_legacy_schema_warns_but_loads():
    """Every shipped sweep config is persistent + multi-task. They must keep
    loading -- loudly."""
    with pytest.warns(UserWarning, match="persistent"):
        config = _config(memory_mode="persistent")
    assert config.memory_mode == "persistent"


def test_legacy_reset_each_task_is_silent():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _config(memory_mode="reset_each_task")


def test_replicate_defaults():
    replicates = ReplicateConfig()
    assert (replicates.deterministic, replicates.sampled) == (1, 4)
    assert replicates.sampling_temperature == 0.7
