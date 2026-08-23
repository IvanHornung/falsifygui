"""The prompt_strategy rename and its backwards-compatibility contract.

Canonical vocabulary: `prompt_strategy: baseline | counterexample`. The legacy
spelling -- `condition: standard | falsification` -- must keep working at every
boundary it ever appeared at, because ~40 shipped configs, every sweep script,
and two days of run outputs use it:

* config files / --set overrides (ExperimentConfig)
* direct LLMAgent construction (the sweep-era test-and-tooling surface)
* get_system_prompt
* episodes.jsonl / hypotheses.jsonl written before the rename
"""

from __future__ import annotations

import pytest

from falsifygui.agents.llm_agent import LLMAgent
from falsifygui.agents.prompts import (
    FALSIFICATION_SYSTEM_PROMPT,
    STANDARD_SYSTEM_PROMPT,
    get_system_prompt,
)
from falsifygui.experiments.config import ExperimentConfig
from falsifygui.logging.trajectory import EpisodeRecord


def _config(**top_level):
    raw = {
        "experiment_name": "rename_test",
        "tasks": {"order": ["individual_001"]},
        "logging": {"output_dir": "outputs/rename_test"},
        **top_level,
    }
    return ExperimentConfig.model_validate(raw)


def test_canonical_key_and_values_pass_through():
    assert _config(prompt_strategy="baseline").prompt_strategy == "baseline"
    assert _config(prompt_strategy="counterexample").prompt_strategy == "counterexample"


def test_legacy_key_and_values_are_normalized():
    assert _config(condition="standard").prompt_strategy == "baseline"
    assert _config(condition="falsification").prompt_strategy == "counterexample"


def test_legacy_values_under_canonical_key_are_normalized():
    # A half-migrated config: new key, old vocabulary.
    assert _config(prompt_strategy="falsification").prompt_strategy == "counterexample"


def test_canonical_key_wins_when_both_are_given():
    config = _config(prompt_strategy="baseline", condition="falsification")
    assert config.prompt_strategy == "baseline"


def test_unknown_value_is_rejected_not_passed_through():
    with pytest.raises(ValueError):
        _config(prompt_strategy="adversarial")


def test_get_system_prompt_accepts_both_vocabularies():
    assert get_system_prompt("baseline") == get_system_prompt("standard") == STANDARD_SYSTEM_PROMPT
    assert (
        get_system_prompt("counterexample")
        == get_system_prompt("falsification")
        == FALSIFICATION_SYSTEM_PROMPT
    )
    with pytest.raises(ValueError, match="prompt_strategy"):
        get_system_prompt("nonsense")


class _FakeClient:
    def complete(self, messages):
        return "{}"


def test_llm_agent_accepts_legacy_condition_kwarg():
    agent = LLMAgent(condition="standard", client=_FakeClient())
    assert agent.prompt_strategy == "standard"  # value passthrough; prompts layer maps it

    agent = LLMAgent(prompt_strategy="counterexample", client=_FakeClient())
    assert agent.prompt_strategy == "counterexample"

    with pytest.raises(TypeError, match="prompt_strategy"):
        LLMAgent(client=_FakeClient())


def test_pre_rename_episode_jsonl_still_loads():
    """episodes.jsonl written before the rename has a `condition` key."""
    legacy_record = {
        "run_id": "r",
        "episode_id": "e",
        "task_id": "individual_001",
        "condition": "falsification",
        "agent_type": "llm",
        "seed": 42,
        "feedback_level": "moderate",
        "is_exception_task": False,
        "memory_mode": "persistent",
        "started_at": "2026-08-20T00:00:00+00:00",
        "ended_at": "2026-08-20T00:01:00+00:00",
        "steps": [],
        "evaluation": {
            "success": True,
            "final_score": 1.0,
            "violated_constraints": [],
            "submission_attempts": 1,
            "steps_taken": 1,
            "recovered_after_failure": False,
            "exception_encountered": False,
        },
    }
    episode = EpisodeRecord.model_validate(legacy_record)
    # Loaded under the canonical name; the stored value is preserved as-is,
    # so old runs keep their original labels in any re-analysis.
    assert episode.prompt_strategy == "falsification"
