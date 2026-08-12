"""Generic deterministic sanity-check agent, parameterized per environment.

`agents/scripted_agent.py::ScriptedAgent` is FormRules-specific (hardcoded
to the "phone" field). This is the same FSM -- fill everything, submit, on
failure clear the field the exception rule turns on, resubmit -- factored
so `billing_form` and `vehicle_form` don't need their own copy. Same
caveats apply: NOT a research baseline, only used to validate that a new
environment's plumbing (reset, submit, evaluate, recover) works end to end.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import field as dataclass_field

from falsifygui.browsergym_ext.actions import fill_action, find_bid_by_label, select_option_action

from .base import AgentAction, AgentDecision, AgentEpisodeReport, HypothesisRecord, Observation, TaskSpec


@dataclass
class ScriptedAgentSpec:
    get_task_instances: Callable[[], dict]
    field_order: tuple[str, ...]
    field_to_label: dict[str, str]
    submit_label: str
    exception_fields: tuple[str, ...]
    select_fields: frozenset[str] = dataclass_field(default_factory=frozenset)
    naive_statement: str = "The exception field(s) are required for successful submission."
    revised_statement: str = "The exception-field requirement may depend on task context."
    confirmed_statement: str = "For this task variant, the exception field(s) must be left blank."


class GenericScriptedAgent:
    """Deterministic FSM: fill everything -> submit -> on failure, clear the
    exception field -> resubmit."""

    def __init__(self, spec: ScriptedAgentSpec) -> None:
        self.spec = spec

    def reset(self, task: TaskSpec) -> None:
        self.task = task
        task_instance = self.spec.get_task_instances()[task.task_id]
        self.fill_queue = [
            (field, task_instance.prefilled[field])
            for field in self.spec.field_order
            if field in task_instance.prefilled
        ]
        self.phase = "filling"
        self.have_submitted_with_exception_field = False
        self.clear_queue: list[str] = []
        self.have_cleared_exception_field = False
        self.steps = 0
        self.last_hypothesis = HypothesisRecord(statement=self.spec.naive_statement, confidence=0.8)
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
        label = self.spec.field_to_label[field]
        bid = find_bid_by_label(observation.text, label)
        if bid is None:
            action_str = "noop()"
        elif field in self.spec.select_fields:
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
        bid = find_bid_by_label(observation.text, self.spec.submit_label)
        action_str = "noop()" if bid is None else f"click({bid!r})"

        is_retry = self.phase == "resubmit"
        if not is_retry:
            self.have_submitted_with_exception_field = True
        self.phase = "await_result"

        expected_outcome = (
            "submission accepted" if not is_retry else "submission accepted without the exception field"
        )
        return AgentDecision(
            action=AgentAction(action=action_str),
            hypotheses=[self.last_hypothesis],
            expected_outcome=expected_outcome,
            is_counterexample_test=is_retry,
            rationale_summary=(
                "Submitting the form." if not is_retry else "Resubmitting without the exception field."
            ),
        )

    def _handle_failure_decision(self, observation: Observation) -> AgentDecision:
        if self.have_submitted_with_exception_field and not self.have_cleared_exception_field:
            if not self.clear_queue:
                self.clear_queue = list(self.spec.exception_fields)
            field = self.clear_queue.pop(0)
            label = self.spec.field_to_label[field]
            bid = find_bid_by_label(observation.text, label)
            action_str = "noop()" if bid is None else fill_action(bid, "")
            if not self.clear_queue:
                self.have_cleared_exception_field = True
                self.phase = "resubmit"
            self.last_hypothesis = HypothesisRecord(statement=self.spec.revised_statement, confidence=0.55)
            return AgentDecision(
                action=AgentAction(action=action_str),
                hypotheses=[self.last_hypothesis],
                expected_outcome=f"{field} cleared",
                is_counterexample_test=not self.clear_queue,
                rationale_summary=(
                    "Submission failed with the exception field(s) present; "
                    "clearing them to test whether that was the cause."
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


def confirm_success_hypothesis(agent: GenericScriptedAgent) -> None:
    if agent.have_cleared_exception_field:
        agent.last_hypothesis = HypothesisRecord(statement=agent.spec.confirmed_statement, confidence=0.85)
