"""Backend-state evaluator for VehicleForm. See `billing_form/evaluator.py`
for the generic (non-keyword-matched) `exception_encountered` rationale."""

from __future__ import annotations

from falsifygui.environments.form_rules.state import EpisodeState

from .schemas import EvaluationResult, TaskRule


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
    exception_encountered = any(not s.success for s in state.submissions)

    return EvaluationResult(
        success=success,
        final_score=1.0 if success else 0.0,
        violated_constraints=violated_constraints,
        submission_attempts=len(state.submissions),
        steps_taken=len(state.submissions),
        recovered_after_failure=recovered_after_failure,
        exception_encountered=exception_encountered,
    )
