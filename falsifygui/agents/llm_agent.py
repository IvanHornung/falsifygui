"""Optional ReAct-style LLM agent adapter.

Provider-agnostic in the sense that it talks to any OpenAI-compatible chat
completions endpoint (OpenAI itself, Azure OpenAI, or a local/self-hosted
OpenAI-compatible server) by configuring `OPENAI_BASE_URL`. It is entirely
optional: the `openai` package is only imported lazily inside
`OpenAICompatibleClient`, so importing this module -- and everything built
on top of it -- works with no API key and no `openai` package installed.
Tests inject a fake client instead of calling out to a real API.
"""

from __future__ import annotations

import json
import os
from typing import Protocol

from .base import AgentAction, AgentDecision, AgentEpisodeReport, HypothesisRecord, Observation, TaskSpec
from .prompts import get_system_prompt

MAX_HISTORY_MESSAGES = 20  # keep the transcript bounded; see README "Known limitations"


class LLMClient(Protocol):
    """Minimal interface the agent needs. Swap in a fake for tests."""

    def complete(self, messages: list[dict]) -> str:
        """Returns the raw text content of the model's reply."""
        ...


class OpenAICompatibleClient:
    """Thin wrapper around the `openai` SDK, requesting a JSON-object reply."""

    def __init__(self, model_name: str | None = None) -> None:
        try:
            import openai
        except ImportError as exc:  # pragma: no cover - exercised only without the optional dep
            raise RuntimeError(
                "The LLM agent requires the optional 'openai' dependency. "
                "Install it with: pip install 'falsifygui[llm]'"
            ) from exc

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "OPENAI_API_KEY is not set. The LLM agent is optional; the scripted "
                "agent and the rest of the repository work without it."
            )

        base_url = os.environ.get("OPENAI_BASE_URL")
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url)
        self.model_name = model_name or os.environ.get("MODEL_NAME", "gpt-4o-mini")

    def complete(self, messages: list[dict]) -> str:
        response = self._client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            response_format={"type": "json_object"},
            temperature=0,
        )
        return response.choices[0].message.content or "{}"


_DECISION_SCHEMA_HINT = """\
Respond with a single JSON object (no other text) matching this shape:
{
  "action": {"action": "<one browser action, e.g. click('23') or fill('12', 'text')>"},
  "hypotheses": [
    {
      "statement": "<a provisional rule you believe governs this interface>",
      "confidence": <float 0.0-1.0>,
      "evidence_for": ["..."],
      "evidence_against": ["..."],
      "scope_conditions": ["..."],
      "proposed_test": "<a low-cost diagnostic action, or null>"
    }
  ],
  "expected_outcome": "<what you expect this action to change>",
  "is_counterexample_test": <true/false>,
  "rationale_summary": "<one or two sentences>"
}
"""

_FALLBACK_DECISION = AgentDecision(
    action=AgentAction(action="noop()"),
    hypotheses=[
        HypothesisRecord(
            statement="unable to parse a structured decision from the model reply",
            confidence=0.0,
        )
    ],
    expected_outcome="none: fallback after a parsing failure",
    is_counterexample_test=False,
    rationale_summary="The model reply could not be parsed as a valid AgentDecision; issuing a safe no-op.",
)


class LLMAgent:
    """ReAct-style agent: observation in, structured AgentDecision out."""

    def __init__(
        self, condition: str, client: LLMClient | None = None, model_name: str | None = None
    ) -> None:
        self.condition = condition
        self._client = client or OpenAICompatibleClient(model_name=model_name)
        self._messages: list[dict] = []
        self._hypotheses_seen: list[HypothesisRecord] = []
        self._steps = 0

    def reset(self, task: TaskSpec) -> None:
        system_prompt = get_system_prompt(self.condition) + "\n\n" + _DECISION_SCHEMA_HINT
        self._messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Task: {task.goal}\n\nYou have at most {task.max_steps} actions."},
        ]
        self._hypotheses_seen = []
        self._steps = 0

    def start_new_task(self, task: TaskSpec) -> None:
        """Like reset(), but keeps conversation history -- used when
        memory_mode is 'persistent' so the agent can carry hypotheses formed
        on earlier curriculum tasks into this one (README "Memory
        contamination")."""
        self._messages.append(
            {
                "role": "user",
                "content": (
                    f"New task: {task.goal}\n\nYou have at most {task.max_steps} actions. "
                    "Prior context and any hypotheses you formed still apply if relevant."
                ),
            }
        )
        self._steps = 0

    def act(self, observation: Observation) -> AgentDecision:
        self._steps += 1
        user_turn = (
            f"Step {observation.step_index}. Current page (bid-annotated accessibility tree):\n"
            f"{observation.text}\n\n"
            f"URL: {observation.url}\n"
            f"Last action error: {observation.last_action_error or '(none)'}\n"
        )
        self._messages.append({"role": "user", "content": user_turn})
        self._messages = self._truncate_history(self._messages)

        raw_reply = self._client.complete(self._messages)
        decision = self._parse_decision(raw_reply)

        self._messages.append({"role": "assistant", "content": raw_reply})
        self._hypotheses_seen.extend(decision.hypotheses)
        return decision

    def finalize(self) -> AgentEpisodeReport:
        return AgentEpisodeReport(
            steps_taken=self._steps,
            final_hypotheses=self._hypotheses_seen[-3:],
            gave_up=False,
            extra={"condition": self.condition},
        )

    @staticmethod
    def _parse_decision(raw_reply: str) -> AgentDecision:
        try:
            payload = json.loads(raw_reply)
            return AgentDecision.model_validate(payload)
        except Exception:
            return _FALLBACK_DECISION

    @staticmethod
    def _truncate_history(messages: list[dict]) -> list[dict]:
        if len(messages) <= MAX_HISTORY_MESSAGES:
            return messages
        return [messages[0], *messages[-(MAX_HISTORY_MESSAGES - 1):]]
