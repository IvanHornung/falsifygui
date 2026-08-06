"""Full-stack test: real FastAPI app, real headless Chromium via BrowserGym,
the scripted agent, JSONL logging, and metrics computation. Slower than the
rest of the suite by design -- this is the test that actually exercises the
BrowserGym integration end to end (README "Definition of done").
"""

import json

import pytest

from falsifygui.experiments.config import (
    AgentConfig,
    EnvironmentConfig,
    EvaluationConfig,
    ExperimentConfig,
    LoggingConfig,
    TasksConfig,
)
from falsifygui.experiments.runner import run_experiment
from falsifygui.metrics.aggregate import compute_and_write_metrics


@pytest.fixture
def config(tmp_path):
    return ExperimentConfig(
        experiment_name="e2e_test",
        condition="standard",
        seed=0,
        memory_mode="persistent",
        environment=EnvironmentConfig(base_url="http://127.0.0.1:8010", feedback_level="moderate"),
        tasks=TasksConfig(order=["individual_001", "organization_exception_001"], order_mode="fixed"),
        agent=AgentConfig(type="scripted", max_steps=15),
        logging=LoggingConfig(output_dir=str(tmp_path / "run"), save_observations=True),
        evaluation=EvaluationConfig(confidence_bins=10),
    )


def test_scripted_agent_solves_normal_and_recovers_from_exception(config):
    output_dir = run_experiment(config)

    episodes = [
        json.loads(line) for line in (output_dir / "episodes.jsonl").read_text().splitlines() if line.strip()
    ]
    by_task = {ep["task_id"]: ep for ep in episodes}

    normal = by_task["individual_001"]
    assert normal["evaluation"]["success"] is True
    assert normal["evaluation"]["submission_attempts"] == 1
    assert normal["evaluation"]["exception_encountered"] is False

    exception = by_task["organization_exception_001"]
    assert exception["evaluation"]["success"] is True
    assert exception["evaluation"]["exception_encountered"] is True
    assert exception["evaluation"]["recovered_after_failure"] is True
    assert exception["evaluation"]["submission_attempts"] == 2

    # the recovery is visible in the trajectory: a failed submit click,
    # then a phone-clearing fill, then a successful submit click
    actions = [step["action"] for step in exception["steps"]]
    submit_actions = [a for a in actions if a.startswith("click(")]
    assert len(submit_actions) == 2
    fill_phone_blank = [a for a in actions if a.startswith("fill(") and a.endswith("'')")]
    assert len(fill_phone_blank) >= 1


def test_output_files_are_generated(config):
    output_dir = run_experiment(config)
    expected_files = (
        "config_resolved.yaml", "episodes.jsonl", "events.jsonl", "hypotheses.jsonl", "run_manifest.json",
    )
    for filename in expected_files:
        assert (output_dir / filename).exists(), filename


def test_recovery_metrics_are_correct(config):
    output_dir = run_experiment(config)
    summary = compute_and_write_metrics(output_dir, confidence_bins=config.evaluation.confidence_bins)

    assert summary["success_rate"]["overall"] == 1.0
    assert summary["success_rate"]["normal_tasks"] == 1.0
    assert summary["success_rate"]["exception_tasks"] == 1.0
    assert summary["exception_triggered_failure_rate"] == 1.0
    assert summary["recovery_rate"] == 1.0
    assert summary["steps_to_correction"] is not None and summary["steps_to_correction"] > 0

    assert (output_dir / "metrics_by_episode.csv").exists()
    assert (output_dir / "metrics_summary.json").exists()
