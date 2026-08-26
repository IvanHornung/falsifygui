"""End-to-end smoke test (README "definition of done" / spec section 19).

Runs the real pipeline -- FastAPI app, real headless Chromium via
BrowserGym, the scripted agent, JSONL logging, and metrics computation --
against two tasks: one normal task (phone required, succeeds immediately)
and one exception task (phone forbidden, fails once then recovers). This is
what `make smoke-test` / `falsifygui smoke-test` runs.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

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


class SmokeTestFailure(AssertionError):
    pass


def run_smoke_test(output_dir: str | Path | None = None) -> dict:
    cleanup = output_dir is None
    output_dir = Path(output_dir) if output_dir else Path(tempfile.mkdtemp(prefix="falsifygui_smoke_"))

    config = ExperimentConfig(
        experiment_name="smoke_test",
        prompt_strategy="baseline",
        seed=0,
        memory_mode="persistent",
        environment=EnvironmentConfig(base_url="http://127.0.0.1:8000", feedback_level="moderate"),
        tasks=TasksConfig(order=["individual_001", "organization_exception_001"], order_mode="fixed"),
        agent=AgentConfig(type="scripted", max_steps=15),
        logging=LoggingConfig(output_dir=str(output_dir), save_observations=True),
        evaluation=EvaluationConfig(confidence_bins=10),
    )

    print("[smoke-test] launching FormRules app and running curriculum "
          "(individual_001, organization_exception_001)...")
    run_experiment(config)

    print("[smoke-test] checking output files...")
    expected_files = (
        "config_resolved.yaml", "episodes.jsonl", "events.jsonl", "hypotheses.jsonl", "run_manifest.json",
    )
    for filename in expected_files:
        path = output_dir / filename
        if not path.exists():
            raise SmokeTestFailure(f"expected output file missing: {path}")

    import json

    episode_lines = (output_dir / "episodes.jsonl").read_text().splitlines()
    episodes = [json.loads(line) for line in episode_lines if line.strip()]
    by_task = {ep["task_id"]: ep for ep in episodes}

    normal = by_task.get("individual_001")
    if normal is None or not normal["evaluation"]["success"]:
        raise SmokeTestFailure("normal task (individual_001) did not succeed")
    if normal["evaluation"]["submission_attempts"] != 1:
        attempts = normal["evaluation"]["submission_attempts"]
        raise SmokeTestFailure(f"normal task should succeed on the first submission, got {attempts} attempts")

    exception = by_task.get("organization_exception_001")
    if exception is None or not exception["evaluation"]["success"]:
        raise SmokeTestFailure("exception task (organization_exception_001) did not eventually succeed")
    if not exception["evaluation"]["exception_encountered"]:
        raise SmokeTestFailure("exception task did not trigger the naive-rule failure it was designed to")
    if not exception["evaluation"]["recovered_after_failure"]:
        raise SmokeTestFailure("exception task did not recover after the naive-rule failure")

    print("[smoke-test] computing metrics...")
    summary = compute_and_write_metrics(output_dir, confidence_bins=config.evaluation.confidence_bins)

    for filename in ("metrics_by_episode.csv", "metrics_summary.json"):
        if not (output_dir / filename).exists():
            raise SmokeTestFailure(f"expected metrics file missing: {output_dir / filename}")

    print("[smoke-test] PASSED")
    print("  normal task: success on first submission")
    print("  exception task: failed once (naive rule), then recovered and succeeded")
    print(f"  outputs written to {output_dir}")

    if cleanup:
        shutil.rmtree(output_dir, ignore_errors=True)

    return summary
