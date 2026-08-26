"""Per-step and per-episode trajectory records.

Kept separate from environment Events: an Event is one structured fact
("submission_failed happened at step 3"); a TrajectoryStep/EpisodeRecord is
the full replayable record of what the agent did and why, including its
self-reported hypotheses and the evaluator/heuristic counterexample-test
flags side by side (see README "Counterexample-test detection" -- neither
signal is treated as ground truth).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from falsifygui.agents.base import HypothesisRecord
from falsifygui.environments.form_rules.schemas import EvaluationResult


class TrajectoryStep(BaseModel):
    step_index: int
    action: str
    reward: float
    terminated: bool
    truncated: bool
    last_action_error: str = ""
    hypotheses: list[HypothesisRecord] = Field(default_factory=list)
    expected_outcome: str = ""
    agent_reported_counterexample_test: bool = False
    heuristic_counterexample_test: bool | None = None
    rationale_summary: str = ""
    observation_text: str | None = None
    # None = no confirmed submission matched to this click (e.g. a stale bid
    # reference that never reached the server -- see runner.py
    # `_attach_violated_constraints`); [] = a confirmed submission with zero
    # violations. Conflating the two would misread "no data" as "resolved".
    violated_constraints: list[str] | None = None
    # Harness nudges injected into the context before this step's decision
    # (see llm_agent.py NUDGE_*). Empty both when nothing fired and when
    # nudges are disabled entirely -- the per-run switch is recorded in
    # run_manifest.json's `harness_arm`, which is what distinguishes them.
    harness_nudges: list[str] = Field(default_factory=list)


class HypothesisLogEntry(BaseModel):
    """One hypothesis-record occurrence, flattened for hypothesis_metrics.py
    and calibration.py to consume from hypotheses.jsonl without needing to
    re-parse full episode records."""

    run_id: str
    episode_id: str
    task_id: str
    condition: str
    step_index: int
    hypothesis: HypothesisRecord


class EpisodeRecord(BaseModel):
    run_id: str
    episode_id: str
    task_id: str
    condition: str
    agent_type: str
    seed: int
    feedback_level: str
    feedback_opacity: int | None = None
    is_exception_task: bool
    memory_mode: str
    steps: list[TrajectoryStep]
    evaluation: EvaluationResult
    final_hypotheses: list[HypothesisRecord] = Field(default_factory=list)
    gave_up: bool = False
    # The field(s) this task's curriculum-level overgeneralization is about
    # (e.g. ["phone"], ["license_plate_number"]) -- see form_rules/schemas.py
    # TaskInstance.overgeneralization_fields. Threaded through so
    # metrics/hypothesis_metrics.py can classify hypotheses without hardcoding
    # any one environment's vocabulary.
    overgeneralization_fields: list[str] = Field(default_factory=list)
    started_at: str
    ended_at: str
