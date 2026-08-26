"""The transcript cap follows the task's own step budget.

Historically MAX_HISTORY_MESSAGES = 32 and agent.max_steps = 14 were two
constants in two files that had to satisfy cap >= 2 * max_steps + 2 by hand.
Raising max_steps past 15 would have silently truncated an episode's own
transcript -- indistinguishable, in the data, from a memory-limit result.
Now the cap is derived per task; the floor keeps historical behavior exactly.
"""

from __future__ import annotations

from falsifygui.agents.base import TaskSpec
from falsifygui.agents.llm_agent import MAX_HISTORY_MESSAGES, LLMAgent


class _FakeClient:
    def complete(self, messages):
        return "{}"


def _agent() -> LLMAgent:
    return LLMAgent(prompt_strategy="baseline", client=_FakeClient())


def _task(max_steps: int) -> TaskSpec:
    return TaskSpec(task_id="t", goal="g", max_steps=max_steps)


def test_historical_budget_keeps_the_historical_cap():
    agent = _agent()
    agent.reset(_task(14))
    assert agent._max_history == MAX_HISTORY_MESSAGES == 32


def test_large_budget_raises_the_cap_instead_of_truncating():
    agent = _agent()
    agent.reset(_task(30))
    assert agent._max_history == 2 * 30 + 2 == 62

    # A transcript that fills the whole budget survives truncation intact.
    messages = [{"role": "system", "content": "s"}] + [
        {"role": "user", "content": str(i)} for i in range(61)
    ]
    assert agent._truncate_history(messages, agent._max_history) == messages


def test_start_new_task_rederives_for_the_new_budget():
    agent = _agent()
    agent.reset(_task(30))
    agent.start_new_task(_task(14))
    assert agent._max_history == 32


def test_truncation_keeps_system_message_and_most_recent_tail():
    messages = [{"role": "system", "content": "s"}] + [
        {"role": "user", "content": str(i)} for i in range(100)
    ]
    out = LLMAgent._truncate_history(messages, 32)
    assert len(out) == 32
    assert out[0]["role"] == "system"
    assert out[-1]["content"] == "99"
