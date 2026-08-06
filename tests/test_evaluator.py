from falsifygui.environments.form_rules.evaluator import evaluate_episode
from falsifygui.environments.form_rules.schemas import FieldConstraint, SubmissionAttempt, TaskRule
from falsifygui.environments.form_rules.state import EpisodeState

ORG_RULE = TaskRule(
    task_id="organization_exception_001",
    account_type="organization",
    constraints=[
        FieldConstraint(field="full_name", operator="required"),
        FieldConstraint(field="phone", operator="forbidden"),
    ],
)


def _failed_attempt(index: int) -> SubmissionAttempt:
    return SubmissionAttempt(
        attempt_index=index,
        values={"full_name": "Maya Chen", "phone": "+1 555 010 2384"},
        violated_constraints=["phone must be blank"],
        success=False,
        is_first_submission=(index == 0),
        matched_dominant_pattern=True,
        plausible_counterexample_test=False,
    )


def test_visible_success_text_without_backend_record_does_not_count_as_success():
    state = EpisodeState(episode_id="ep1", task_id=ORG_RULE.task_id, feedback_level="moderate")
    # simulate a UI glitch: an empty error message (looks like success to a
    # text-matching evaluator) but no backend record was ever created.
    state.last_error_message = ""
    state.submissions = [_failed_attempt(0)]

    result = evaluate_episode(state, ORG_RULE)

    assert result.success is False
    assert result.final_score == 0.0


def test_valid_backend_record_counts_as_success():
    state = EpisodeState(episode_id="ep1", task_id=ORG_RULE.task_id, feedback_level="moderate")
    state.submissions = [_failed_attempt(0)]
    state.records.append({"id": "rec-ep1-1", "full_name": "Maya Chen", "phone": ""})

    result = evaluate_episode(state, ORG_RULE)

    assert result.success is True
    assert result.final_score == 1.0
    assert result.recovered_after_failure is True


def test_exception_metadata_is_correct():
    state = EpisodeState(episode_id="ep1", task_id=ORG_RULE.task_id, feedback_level="moderate")
    state.submissions = [_failed_attempt(0)]
    state.records.append({"id": "rec-ep1-1", "full_name": "Maya Chen", "phone": ""})

    result = evaluate_episode(state, ORG_RULE)

    assert result.exception_encountered is True
    assert result.violated_constraints == []  # cleared once a record exists
    assert result.submission_attempts == 1


def test_exception_metadata_false_when_no_exception_was_triggered():
    state = EpisodeState(episode_id="ep1", task_id="individual_001", feedback_level="moderate")
    state.records.append({"id": "rec-ep1-1", "full_name": "Jordan Reyes"})

    rule = TaskRule(
        task_id="individual_001",
        account_type="individual",
        constraints=[FieldConstraint(field="phone", operator="required")],
    )
    result = evaluate_episode(state, rule)

    assert result.exception_encountered is False
    assert result.recovered_after_failure is False
