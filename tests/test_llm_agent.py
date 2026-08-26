import json

from falsifygui.agents.base import HypothesisRecord, Observation, TaskSpec
from falsifygui.agents.llm_agent import (
    _NO_SUBMIT_NUDGE,
    _RESUBMIT_LOOP_NUDGE,
    _STUCK_NUDGE,
    NUDGE_RESUBMIT_LOOP,
    NUDGE_STUCK,
    REPEATED_RESUBMIT_GIVE_UP_THRESHOLD,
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


def test_resubmit_loop_nudge_fires_after_two_completed_same_field_cycles():
    # cosmetic-reformat loop: resubmits every 1-2 turns, so turns_since_submit
    # keeps resetting and the no-submit nudge never fires -- only tracking
    # which single field got edited between submits catches this.
    actions = [
        "fill('23', 'a')", "click('submit')",
        "fill('23', 'b')", "click('submit')",
        "fill('23', 'c')",
    ]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(5):  # fill, click, fill, click, fill -> nudge built into the 5th turn
        agent.act(_obs(i, f"page {i}"))
    assert _RESUBMIT_LOOP_NUDGE.format(bid="23") in client.last_user_message()


def test_resubmit_loop_nudge_does_not_fire_after_only_one_cycle():
    actions = ["fill('23', 'a')", "click('submit')", "fill('23', 'b')"]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(2):  # fill, click -> only one completed cycle
        agent.act(_obs(i, f"page {i}"))
    assert _RESUBMIT_LOOP_NUDGE.format(bid="23") not in client.last_user_message()


def test_no_resubmit_loop_nudge_when_different_fields_edited_each_cycle():
    actions = [
        "fill('23', 'a')", "click('submit')",
        "fill('26', 'b')", "click('submit')",
        "fill('29', 'c')",
    ]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(5):
        agent.act(_obs(i, f"page {i}"))
    assert _RESUBMIT_LOOP_NUDGE.format(bid="23") not in client.last_user_message()
    assert _RESUBMIT_LOOP_NUDGE.format(bid="26") not in client.last_user_message()


def test_gives_up_without_calling_the_model_after_repeated_single_field_resubmits():
    actions = []
    for _ in range(REPEATED_RESUBMIT_GIVE_UP_THRESHOLD):
        actions += ["fill('23', 'x')", "click('submit')"]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(len(actions)):
        agent.act(_obs(i, f"page {i}"))
    calls_before = len(client.received_messages)
    assert calls_before == len(actions)
    decision = agent.act(_obs(100, "page 100"))
    assert decision.gave_up is True
    assert decision.action.action == "noop()"
    # the give-up turn itself did not call the model
    assert len(client.received_messages) == calls_before


def test_editing_different_field_partway_resets_the_resubmit_streak():
    actions = [
        "fill('23', 'a')", "click('submit')",
        "fill('23', 'b')", "click('submit')",
        "fill('26', 'c')", "click('submit')",  # different field breaks the streak
        "fill('23', 'd')", "click('submit')",
    ]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    decision = None
    for i in range(len(actions)):
        decision = agent.act(_obs(i, f"page {i}"))
    assert decision.gave_up is False


def test_start_new_task_includes_explicit_hypothesis_summary():
    # memory_mode: persistent must carry hypotheses forward as explicit
    # content, not just hope the raw transcript wasn't truncated -- see
    # llm_agent.py::start_new_task docstring.
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t1", goal="g1", max_steps=30))
    agent._hypotheses_seen = [
        HypothesisRecord(statement="A phone number is always required.", confidence=0.85),
        HypothesisRecord(statement="A phone number is always required.", confidence=0.85),  # consecutive dup
        HypothesisRecord(
            statement="Phone number is forbidden for organization accounts specifically.",
            confidence=0.6,
        ),
    ]
    agent.start_new_task(TaskSpec(task_id="t2", goal="g2", max_steps=30))
    content = agent._messages[-1]["content"]
    assert "Hypotheses you formed on earlier tasks this session" in content
    assert '"A phone number is always required." (confidence 0.85)' in content
    assert '"Phone number is forbidden for organization accounts specifically." (confidence 0.6)' in content
    # the consecutive duplicate must be collapsed, not listed twice
    assert content.count("A phone number is always required.") == 1


def test_start_new_task_omits_summary_when_no_hypotheses_formed_yet():
    client = FakeLLMClient()
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t1", goal="g1", max_steps=30))
    agent.start_new_task(TaskSpec(task_id="t2", goal="g2", max_steps=30))
    content = agent._messages[-1]["content"]
    assert "Hypotheses you formed on earlier tasks this session" not in content


# --- FALSIFYGUI_DISABLE_NUDGES ablation arm ------------------------------
#
# The nudges are a harness intervention that fires almost exclusively in the
# zero-fact opacity cells, and _RESUBMIT_LOOP_NUDGE paraphrases the paragraph
# that distinguishes the falsification prompt from the standard one. The
# ablation arm has to turn ALL of it off -- text and hard stops alike -- or it
# measures a partial ablation while claiming a full one.


def _resubmit_loop_actions(cycles):
    actions = []
    for _ in range(cycles):
        actions += ["fill('23', 'x')", "click('submit')"]
    return actions


def test_disable_nudges_suppresses_all_three_nudge_texts(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_DISABLE_NUDGES", "1")
    actions = _resubmit_loop_actions(2) + ["fill('23', 'x')"]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(5):
        agent.act(_obs(i, "page A"))  # identical text also arms the stuck nudge
    every_turn = "\n".join(m[-1]["content"] for m in client.received_messages)
    assert _RESUBMIT_LOOP_NUDGE.format(bid="23") not in every_turn
    assert _STUCK_NUDGE not in every_turn
    assert _NO_SUBMIT_NUDGE.format(count=3) not in every_turn


def test_disable_nudges_also_suppresses_the_resubmit_hard_stop(monkeypatch):
    # The give-up path returns a noop WITHOUT calling the model, so a partial
    # ablation that only removed the text would still truncate the episode --
    # and truncation is itself an intervention on the outcome being measured.
    monkeypatch.setenv("FALSIFYGUI_DISABLE_NUDGES", "1")
    n = REPEATED_RESUBMIT_GIVE_UP_THRESHOLD
    client = FakeLLMClient(actions=_resubmit_loop_actions(n + 1))
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    decisions = [agent.act(_obs(i, f"page {i}")) for i in range(2 * n + 2)]
    assert not any(d.gave_up for d in decisions)
    assert len(client.received_messages) == 2 * n + 2  # every turn reached the model
    assert agent.finalize().gave_up is False


def test_disable_nudges_also_suppresses_the_no_submit_hard_stop(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_DISABLE_NUDGES", "1")
    actions = ["click('submit')"] + [f"fill('{30 + i}', 'x')" for i in range(STUCK_GIVE_UP_THRESHOLD + 2)]
    client = FakeLLMClient(actions=actions)
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    decisions = [agent.act(_obs(i, f"page {i}")) for i in range(len(actions))]
    assert not any(d.gave_up for d in decisions)


def test_finalize_records_the_nudge_arm(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_DISABLE_NUDGES", "1")
    agent = LLMAgent(condition="standard", client=FakeLLMClient())
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    agent.act(_obs(0, "page A"))
    assert agent.finalize().extra["nudges_enabled"] is False


def test_nudges_are_on_by_default(monkeypatch):
    monkeypatch.delenv("FALSIFYGUI_DISABLE_NUDGES", raising=False)
    client = FakeLLMClient(actions=_resubmit_loop_actions(2) + ["fill('23', 'x')"])
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    for i in range(5):
        agent.act(_obs(i, f"page {i}"))
    assert _RESUBMIT_LOOP_NUDGE.format(bid="23") in client.last_user_message()


# --- per-step nudge logging ----------------------------------------------


def test_fired_nudges_are_logged_on_the_decision():
    client = FakeLLMClient(actions=_resubmit_loop_actions(2) + ["fill('23', 'x')"])
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    decisions = [agent.act(_obs(i, f"page {i}")) for i in range(5)]
    assert decisions[-1].harness_nudges == [NUDGE_RESUBMIT_LOOP]
    assert all(d.harness_nudges == [] for d in decisions[:-1])


def test_harness_nudges_cannot_be_forged_by_the_model():
    # The field lives on the same schema the model's JSON is parsed into, so
    # it has to be overwritten unconditionally rather than merely defaulted --
    # otherwise a model could inflate or hide its own nudge record.
    class ForgingClient(FakeLLMClient):
        def complete(self, messages):
            self.received_messages.append(list(messages))
            return json.dumps(
                {
                    "action": {"action": "click('1')"},
                    "hypotheses": [],
                    "expected_outcome": "",
                    "rationale_summary": "",
                    "harness_nudges": ["forged", NUDGE_STUCK],
                }
            )

    agent = LLMAgent(condition="standard", client=ForgingClient())
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    assert agent.act(_obs(0, "page A")).harness_nudges == []


def test_stuck_nudge_is_logged_by_name():
    client = FakeLLMClient(actions=["fill('23', 'a')", "fill('23', 'a')"])
    agent = LLMAgent(condition="standard", client=client)
    agent.reset(TaskSpec(task_id="t", goal="g", max_steps=30))
    agent.act(_obs(0, "page A"))
    decision = agent.act(_obs(1, "page A"))
    assert decision.harness_nudges == [NUDGE_STUCK]
