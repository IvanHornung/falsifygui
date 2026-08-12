import json

from falsifygui.agents.base import Observation, TaskSpec
from falsifygui.agents.llm_agent import (
    _NO_SUBMIT_NUDGE,
    _STUCK_NUDGE,
    STUCK_GIVE_UP_THRESHOLD,
    LLMAgent,
)


class FakeLLMClient:
    """Records every prompt it receives; always returns the same valid decision
    (a submit click), unless `actions` is given, in which case it returns
    each in order (repeating the last one once exhausted)."""

    def __init__(self, actions: list[str] | None = None):
        self.received_messages: list[list[dict]] = []
        self._actions = actions

    def complete(self, messages: list[dict]) -> str:
        self.received_messages.append(list(messages))
        if self._actions is not None:
            action = self._actions[min(len(self.received_messages) - 1, len(self._actions) - 1)]
        else:
            action = "click('1')"
        return json.dumps(
            {
                "action": {"action": action},
                "hypotheses": [],
                "expected_outcome": "test",
                "is_counterexample_test": False,
                "rationale_summary": "test",
            }
        )

    def last_user_message(self) -> str:
        return self.received_messages[-1][-1]["content"]


def _obs(step_index, text, last_action_error=""):
    return Observation(
        text=text,
        url="http://example.test",
        last_action_error=last_action_error,
        step_index=step_index,
        reward=0.0,
        terminated=False,
        truncated=False,
    )


def test_no_nudge_on_first_step():
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    agent.act(_obs(0, "page A"))
    assert _STUCK_NUDGE not in client.last_user_message()


def test_no_nudge_when_page_changes_between_steps():
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    agent.act(_obs(0, "page A"))
    agent.act(_obs(1, "page B"))
    assert _STUCK_NUDGE not in client.last_user_message()


def test_nudge_injected_when_page_is_identical_and_no_error():
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    agent.act(_obs(0, "page A"))
    agent.act(_obs(1, "page A"))  # identical to previous, no error -> likely a no-op repeat
    assert _STUCK_NUDGE in client.last_user_message()


def test_no_nudge_when_identical_page_follows_a_real_error():
    # an unchanged page after a genuine action error is already covered by
    # the "last action error" instruction -- don't also fire the stuck-nudge.
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    agent.act(_obs(0, "page A"))
    agent.act(_obs(1, "page A", last_action_error="ValueError: bad bid"))
    assert _STUCK_NUDGE not in client.last_user_message()


def test_no_nudge_on_first_step_of_a_new_task_even_if_page_text_repeats():
    # step_index resets to 0 for every task (see runner.py::_run_episode), so
    # a new task's first observation is never treated as "unchanged" even if
    # it happens to render identical text to the prior task's last page.
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t1", goal="g1", max_steps=30))
    agent.act(_obs(0, "page A"))
    agent.start_new_task(TaskSpec(task_id="t2", goal="g2", max_steps=30))
    agent.act(_obs(0, "page A"))
    assert _STUCK_NUDGE not in client.last_user_message()


def test_no_submit_nudge_does_not_fire_before_any_submission():
    # filling every field on a long form before the first-ever submit is
    # normal, expected behavior -- it must not be treated as "stuck," even
    # if it runs past the give-up threshold's turn count.
    client = FakeLLMClient(actions=[f"fill('{i}', 'x')" for i in range(STUCK_GIVE_UP_THRESHOLD + 3)])
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(STUCK_GIVE_UP_THRESHOLD + 2):
        # distinct text each turn -> no page_unchanged nudge either
        decision = agent.act(_obs(i, f"page {i}"))
    assert decision.gave_up is False
    assert _NO_SUBMIT_NUDGE.format(count=3) not in client.last_user_message()


def test_no_submit_nudge_fires_after_repeated_edits_following_a_submission():
    # a cycle of different fields (address -> city -> postal -> address ->
    # ...), none of which is a submit -- this defeats exact-text page
    # comparison (see llm_agent.py module docstring) but must still be
    # caught, because it's the failure mode actually observed in practice.
    actions = ["click('submit')"] + [f"fill('{b}', '')" for b in ["23", "26", "29"]] * 3
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(5):  # submit, then 4 cycling edits -> turns_since_submit reaches 4
        decision = agent.act(_obs(i, f"page {i}"))
    assert _NO_SUBMIT_NUDGE.format(count=3) in client.last_user_message()
    assert decision.gave_up is False


def test_gives_up_without_calling_the_model_after_the_threshold():
    # 1 submit call, then STUCK_GIVE_UP_THRESHOLD non-submit calls (all of
    # which reach the model), then the (threshold+2)-th act() call is the
    # one where turns_since_submit has reached the threshold *going in* --
    # that's the first call that gives up instead of calling the model.
    actions = ["click('submit')"] + [f"fill('{i}', 'x')" for i in range(STUCK_GIVE_UP_THRESHOLD + 3)]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    decision = None
    for i in range(STUCK_GIVE_UP_THRESHOLD + 2):
        decision = agent.act(_obs(i, f"page {i}"))
    calls_before = len(client.received_messages)
    assert calls_before == STUCK_GIVE_UP_THRESHOLD + 1  # the give-up turn itself didn't call the model
    agent.act(_obs(STUCK_GIVE_UP_THRESHOLD + 5, f"page {STUCK_GIVE_UP_THRESHOLD + 5}"))
    assert decision is not None
    assert decision.gave_up is True
    assert decision.action.action == "noop()"
    # further turns must not call the model either, once given up
    assert len(client.received_messages) == calls_before


def test_finalize_reports_gave_up_after_the_stuck_threshold():
    actions = ["click('submit')"] + [f"fill('{i}', 'x')" for i in range(STUCK_GIVE_UP_THRESHOLD + 3)]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(STUCK_GIVE_UP_THRESHOLD + 2):
        agent.act(_obs(i, f"page {i}"))
    assert agent.finalize().gave_up is True


def test_submitting_again_resets_the_turns_since_submit_counter():
    actions = ["click('submit')", "fill('1', '')", "fill('2', '')", "click('submit')"] + [
        f"fill('{i}', 'x')" for i in range(STUCK_GIVE_UP_THRESHOLD)
    ]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(4):  # submit, 2 edits, submit again -> counter should be back to 0
        agent.act(_obs(i, f"page {i}"))
    assert _NO_SUBMIT_NUDGE.format(count=3) not in client.last_user_message()
