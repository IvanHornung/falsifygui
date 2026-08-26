"""Loads a run's JSONL outputs and computes every metric in one pass,
writing metrics_by_episode.csv and metrics_summary.json (README "Output
artifacts"). This is what `falsifygui evaluate` / scripts/evaluate_results.py
call.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from falsifygui.logging.trajectory import EpisodeRecord

from . import task_metrics
from .calibration import CalibrationPoint, brier_score, expected_calibration_error
from .hypothesis_metrics import classify_hypothesis, compute_episode_hypothesis_metrics, is_category_correct


def _load_episodes(run_dir: Path) -> list[EpisodeRecord]:
    path = run_dir / "episodes.jsonl"
    records = []
    for line in path.read_text().splitlines():
        if line.strip():
            records.append(EpisodeRecord.model_validate(json.loads(line)))
    return records


def build_episode_dataframe(episodes: list[EpisodeRecord]) -> pd.DataFrame:
    rows = [
        {
            "run_id": ep.run_id,
            "episode_id": ep.episode_id,
            "task_id": ep.task_id,
            "prompt_strategy": ep.prompt_strategy,
            "agent_type": ep.agent_type,
            "is_exception_task": ep.is_exception_task,
            "success": ep.evaluation.success,
            "final_score": ep.evaluation.final_score,
            "submission_attempts": ep.evaluation.submission_attempts,
            "steps_taken": len(ep.steps),
            "recovered_after_failure": ep.evaluation.recovered_after_failure,
            "exception_encountered": ep.evaluation.exception_encountered,
            "gave_up": ep.gave_up,
        }
        for ep in episodes
    ]
    return pd.DataFrame(rows)


def build_step_dataframe(episodes: list[EpisodeRecord]) -> pd.DataFrame:
    rows = []
    for ep in episodes:
        for step in ep.steps:
            rows.append(
                {
                    "run_id": ep.run_id,
                    "episode_id": ep.episode_id,
                    "task_id": ep.task_id,
                    "prompt_strategy": ep.prompt_strategy,
                    "step_index": step.step_index,
                    "action": step.action,
                    "reward": step.reward,
                    "agent_reported_counterexample_test": step.agent_reported_counterexample_test,
                    "heuristic_counterexample_test": step.heuristic_counterexample_test,
                    "violated_constraints": step.violated_constraints,
                }
            )
    return pd.DataFrame(rows)


def compute_hypothesis_and_calibration_metrics(episodes: list[EpisodeRecord], confidence_bins: int) -> dict:
    episode_hyp_metrics = []
    calibration_points: list[CalibrationPoint] = []

    for ep in episodes:
        statements_in_order = [h.statement for step in ep.steps for h in step.hypotheses]
        had_failure = any(step.reward == 0 and step.action.startswith("click(") for step in ep.steps)
        episode_hyp_metrics.append(
            compute_episode_hypothesis_metrics(
                episode_id=ep.episode_id,
                task_id=ep.task_id,
                is_exception_task=ep.is_exception_task,
                hypothesis_statements_in_order=statements_in_order,
                had_failure=had_failure,
                overgeneralization_fields=ep.overgeneralization_fields,
            )
        )
        for step in ep.steps:
            for hyp in step.hypotheses:
                category = classify_hypothesis(hyp.statement, ep.overgeneralization_fields)
                correct = is_category_correct(category, ep.is_exception_task)
                calibration_points.append(CalibrationPoint(confidence=hyp.confidence, correct=correct))

    exception_metrics = [m for m in episode_hyp_metrics if m.is_exception_task]
    overgeneralization_rate = (
        sum(1 for m in exception_metrics if m.overgeneralization) / len(exception_metrics)
        if exception_metrics
        else None
    )
    revisable = [m for m in exception_metrics if m.overgeneralization]
    hypothesis_revision_rate = (
        sum(1 for m in revisable if m.revised_correctly) / len(revisable) if revisable else None
    )

    return {
        "overgeneralization_rate": overgeneralization_rate,
        "hypothesis_revision_rate": hypothesis_revision_rate,
        "brier_score": brier_score(calibration_points),
        "expected_calibration_error": expected_calibration_error(calibration_points, n_bins=confidence_bins),
        "n_hypothesis_observations": len(calibration_points),
    }


def compute_and_write_metrics(run_dir: str | Path, confidence_bins: int = 10) -> dict:
    run_dir = Path(run_dir)
    episodes = _load_episodes(run_dir)
    episodes_df = build_episode_dataframe(episodes)
    steps_df = build_step_dataframe(episodes)

    summary = {
        "n_episodes": len(episodes),
        "success_rate": task_metrics.success_rate_breakdown(episodes_df),
        "gave_up_rate": task_metrics.gave_up_rate_breakdown(episodes_df),
        "failure_not_gave_up_rate": task_metrics.failure_not_gave_up_rate_breakdown(episodes_df),
        "exception_triggered_failure_rate": task_metrics.exception_triggered_failure_rate(episodes_df),
        "recovery_rate": task_metrics.recovery_rate(episodes_df),
        "steps_to_correction": task_metrics.steps_to_correction(steps_df),
        "steps_to_constraint_resolution": task_metrics.steps_to_constraint_resolution(steps_df),
        "repeated_error_rate": task_metrics.repeated_error_rate(steps_df),
        "counterexample_test_rate_agent_reported": task_metrics.counterexample_test_rate(
            steps_df, agent_reported=True
        ),
        "counterexample_test_rate_heuristic": task_metrics.counterexample_test_rate(
            steps_df, agent_reported=False
        ),
        "exploration_cost": task_metrics.exploration_cost(episodes_df),
        **compute_hypothesis_and_calibration_metrics(episodes, confidence_bins=confidence_bins),
    }

    episodes_df.to_csv(run_dir / "metrics_by_episode.csv", index=False)
    (run_dir / "metrics_summary.json").write_text(json.dumps(summary, indent=2, default=str))

    return summary
