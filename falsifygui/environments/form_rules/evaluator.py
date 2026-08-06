"""Backend-state evaluator.

Success is defined by server-side records, never by visible confirmation
text or URL matching (see README "Design constraints"): a task is only
successful if `EpisodeState.records` contains an entry that satisfies every
constraint in the task's hidden TaskRule.
"""

from __future__ import annotations

from .schemas import EvaluationResult, TaskRule
from .state import EpisodeState


def evaluate_episode(state: EpisodeState, rule: TaskRule) -> EvaluationResult:
    success = len(state.records) > 0

    if state.records:
        violated_constraints: list[str] = []
    elif state.submissions:
        violated_constraints = state.submissions[-1].violated_constraints
    else:
        violated_constraints = []

    had_failure_before_success = any(not s.success for s in state.submissions)
    recovered_after_failure = success and had_failure_before_success

    exception_encountered = any(
        not s.success and _violates_phone_exception(s.violated_constraints)
        for s in state.submissions
    )

    return EvaluationResult(
        success=success,
        final_score=1.0 if success else 0.0,
        violated_constraints=violated_constraints,
        submission_attempts=len(state.submissions),
        steps_taken=len(state.submissions),
        recovered_after_failure=recovered_after_failure,
        exception_encountered=exception_encountered,
    )


def _violates_phone_exception(violated_constraints: list[str]) -> bool:
    return any("phone" in v for v in violated_constraints)
