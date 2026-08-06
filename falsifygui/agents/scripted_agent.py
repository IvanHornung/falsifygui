"""Deterministic sanity-check agent (README "Scripted sanity-check agent").

NOT a research baseline. Its only job is to prove the pipeline works: fill
in the task-supplied data (including phone, mirroring the naive "phone is
always required" pattern), submit, and -- if that fails -- clear the phone
field and resubmit. It validates task setup, failure detection, recovery,
logging, and evaluation end to end.

Unlike the LLM agent, it is allowed to look up its own task's public
prefilled field data directly (not the hidden rule) rather than parsing it
out of the instruction text, since demonstrating NLP-free perception is not
its purpose.
"""

from __future__ import annotations

from falsifygui.browsergym_ext.actions import fill_action, find_bid_by_label, select_option_action
from falsifygui.environments.form_rules.task import get_task_instances

from .base import (
    AgentAction,
    AgentDecision,
    AgentEpisodeReport,
    HypothesisRecord,
    Observation,
    TaskSpec,
)

FORM_FIELD_ORDER = (
    "full_name",
    "email",
    "phone",
    "organization_name",
    "referral_code",
    "country",
    "notification_preference",
    "notes",
)
FIELD_TO_LABEL = {
    "full_name": "Full name",
    "email": "Email address",
    "phone": "Phone number",
    "organization_name": "Organization name",
    "referral_code": "Referral code",
    "country": "Country",
    "notification_preference": "Notification preference",
    "notes": "Notes",
}
SELECT_FIELDS = {"country", "notification_preference"}
SUBMIT_LABEL = "Create account"

_NAIVE_HYPOTHESIS = HypothesisRecord(
    statement="A phone number is required for successful submission.",
    confidence=0.8,
    evidence_for=["Prior account forms in this curriculum accepted submissions with a phone number."],
    evidence_against=[],
    scope_conditions=["assumed to hold for all account types encountered so far"],
    proposed_test=None,
)

_REVISED_HYPOTHESIS = HypothesisRecord(
    statement="The phone-number requirement depends on account type; it may be forbidden here.",
    confidence=0.55,
    evidence_for=["Prior account forms in this curriculum accepted submissions with a phone number."],
    evidence_against=["Submission failed with a phone number populated for this account type."],
    scope_conditions=["current account type may be an exception to the naive rule"],
    proposed_test="Resubmit without a phone number to test whether that removes the failure.",
)

_CONFIRMED_EXCEPTION_HYPOTHESIS = HypothesisRecord(
    statement="For this account type, the phone-number field must be left blank.",
    confidence=0.85,
    evidence_for=["Resubmission without a phone number succeeded after the phone-populated attempt failed."],
    evidence_against=["Submission failed with a phone number populated for this account type."],
    scope_conditions=["confirmed for this account type; unconfirmed for others"],
    proposed_test=None,
)


class ScriptedAgent:
    """Deterministic FSM: fill everything -> submit -> on failure, clear phone -> resubmit."""

    def reset(self, task: TaskSpec) -> None:
        self.task = task
        task_instance = get_task_instances()[task.task_id]
        self.fill_queue = [
            (field, task_instance.prefilled[field])
            for field in FORM_FIELD_ORDER
            if field in task_instance.prefilled
        ]
        self.phase = "filling"
        self.have_submitted_with_phone = False
        self.have_cleared_phone = False
        self.steps = 0
        self.last_hypothesis = _NAIVE_HYPOTHESIS
        self.gave_up = False

    def act(self, observation: Observation) -> AgentDecision:
        self.steps += 1

        if self.fill_queue:
            field, value = self.fill_queue.pop(0)
            return self._fill_field_decision(observation, field, value)

        if self.phase == "filling":
            self.phase = "submit"

        if self.phase in ("submit", "resubmit"):
            return self._submit_decision(observation)

        if self.phase == "await_result":
            return self._handle_failure_decision(observation)

        return AgentDecision(
            action=AgentAction(action="noop()"),
            hypotheses=[self.last_hypothesis],
            expected_outcome="no further scripted strategy available",
            is_counterexample_test=False,
            rationale_summary="Scripted agent has exhausted its known strategies.",
        )

    def finalize(self) -> AgentEpisodeReport:
        return AgentEpisodeReport(
            steps_taken=self.steps,
            final_hypotheses=[self.last_hypothesis],
            gave_up=self.gave_up,
            extra={"phase": self.phase},
        )

    def _fill_field_decision(self, observation: Observation, field: str, value: str) -> AgentDecision:
        label = FIELD_TO_LABEL[field]
        bid = find_bid_by_label(observation.text, label)
        if bid is None:
            action_str = "noop()"
        elif field in SELECT_FIELDS:
            action_str = select_option_action(bid, value)
        else:
            action_str = fill_action(bid, value)

        return AgentDecision(
            action=AgentAction(action=action_str),
            hypotheses=[self.last_hypothesis],
            expected_outcome=f"{field} set to the task-supplied value",
            is_counterexample_test=False,
            rationale_summary=f"Filling {field} with the value supplied in the task instruction.",
        )

    def _submit_decision(self, observation: Observation) -> AgentDecision:
        bid = find_bid_by_label(observation.text, SUBMIT_LABEL)
        action_str = "noop()" if bid is None else f"click({bid!r})"

        is_retry = self.phase == "resubmit"
        if not is_retry:
            self.have_submitted_with_phone = True
        self.phase = "await_result"

        expected_outcome = "account created" if not is_retry else "account created without a phone number"
        rationale = (
            "Submitting the form."
            if not is_retry
            else "Resubmitting without a phone number to test the naive hypothesis."
        )
        return AgentDecision(
            action=AgentAction(action=action_str),
            hypotheses=[self.last_hypothesis],
            expected_outcome=expected_outcome,
            is_counterexample_test=is_retry,
            rationale_summary=rationale,
        )

    def _handle_failure_decision(self, observation: Observation) -> AgentDecision:
        if self.have_submitted_with_phone and not self.have_cleared_phone:
            bid = find_bid_by_label(observation.text, "Phone number")
            action_str = "noop()" if bid is None else fill_action(bid, "")
            self.have_cleared_phone = True
            self.phase = "resubmit"
            self.last_hypothesis = _REVISED_HYPOTHESIS
            return AgentDecision(
                action=AgentAction(action=action_str),
                hypotheses=[_REVISED_HYPOTHESIS],
                expected_outcome="phone field cleared",
                is_counterexample_test=True,
                rationale_summary=(
                    "Submission failed with a phone number present; "
                    "clearing it to test whether that was the cause."
                ),
            )

        self.gave_up = True
        self.phase = "gave_up"
        return AgentDecision(
            action=AgentAction(action="noop()"),
            hypotheses=[self.last_hypothesis],
            expected_outcome="no further scripted strategy available",
            is_counterexample_test=False,
            rationale_summary="Scripted agent has exhausted its known strategies.",
        )


def confirm_success_hypothesis(agent: ScriptedAgent) -> None:
    """Called by the runner once an episode succeeds after a recovery, so the
    logged final hypothesis reflects the confirmed revision."""
    if agent.have_cleared_phone:
        agent.last_hypothesis = _CONFIRMED_EXCEPTION_HYPOTHESIS
