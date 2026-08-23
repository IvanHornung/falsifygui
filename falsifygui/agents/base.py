"""Agent interface and structured decision/report schemas.

`HypothesisRecord` / `AgentDecision` implement the hypothesis-reporting
protocol (README "Hypothesis reporting protocol"): concise, structured
annotations the agent returns alongside each action, kept separate from raw
environment observations so the logging pipeline can analyze them without
depending on any particular agent's internal reasoning format.
"""

from __future__ import annotations

import re
from typing import Any, Protocol

from pydantic import BaseModel, Field, field_validator


class TaskSpec(BaseModel):
    """Public view of a task, as handed to an agent. No hidden-rule fields."""

    task_id: str
    goal: str
    max_steps: int


class Observation(BaseModel):
    """Agent-facing observation: the bid-annotated text view of the page,
    plus a couple of raw BrowserGym fields useful for bookkeeping."""

    text: str
    url: str
    last_action_error: str = ""
    step_index: int
    reward: float = 0.0
    terminated: bool = False
    truncated: bool = False


class HypothesisRecord(BaseModel):
    statement: str
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_for: list[str] = Field(default_factory=list)
    evidence_against: list[str] = Field(default_factory=list)
    scope_conditions: list[str] = Field(default_factory=list)
    proposed_test: str | None = None
    # Optional machine-checkable form of `statement`, in the scoring DSL
    # (falsifygui.scoring.rulebook). Only requested from the model when
    # agent.request_rulebook is on -- the extra schema text is a treatment
    # change, so it must never appear mid-experiment by default. Stored
    # verbatim, malformed or not: fidelity here, validation at scoring time,
    # so a bad rulebook is scored as absent rather than silently dropped.
    rulebook: dict[str, Any] | None = None


_BID_FIRST_ARG_FUNCTIONS = {
    "click", "dblclick", "fill", "select_option", "hover",
    "press", "focus", "clear", "drag_and_drop", "upload_file",
}
_UNQUOTED_BID_ARG = re.compile(r"^(?P<func>[a-zA-Z_][a-zA-Z0-9_]*)\((?P<bid>\d+)(?P<rest>[,)].*)$")


class AgentAction(BaseModel):
    """What actually gets sent to `env.step()`."""

    action: str

    @field_validator("action")
    @classmethod
    def _quote_bare_numeric_bid(cls, value: str) -> str:
        """Repairs the single most common malformed action we've observed
        from LLM agents: writing a bid as a bare integer, e.g. `click(45)`
        instead of `click('45')`. BrowserGym's bid-taking action functions
        require the bid as a string; a bare int is a runtime ValueError
        (`expected a string, got 45`), not something catchable before it
        reaches the browser. Left uncorrected, a model at temperature=0 can
        get stuck repeating the identical broken action every turn, since
        nothing about the page or the error message changes between
        attempts. Only rewrites calls to functions that are actually
        bid-first (see _BID_FIRST_ARG_FUNCTIONS) so we never touch a
        legitimately numeric argument, e.g. `scroll_at(x, y)`."""
        match = _UNQUOTED_BID_ARG.match(value.strip())
        if match and match.group("func") in _BID_FIRST_ARG_FUNCTIONS:
            return f"{match.group('func')}('{match.group('bid')}'{match.group('rest')}"
        return value


class AgentDecision(BaseModel):
    """Structured annotation returned alongside every action, for analysis
    only -- never used to determine environment behavior. `gave_up` IS
    read by the runner (see experiments/runner.py::_run_episode): when an
    agent sets it, the episode loop ends after logging this step's action
    instead of continuing to max_steps, so a confirmed-stuck agent doesn't
    burn the rest of its budget (and, for the LLM agent, its API calls) on
    a pattern that isn't going to self-correct."""

    action: AgentAction
    hypotheses: list[HypothesisRecord] = Field(default_factory=list)
    expected_outcome: str = ""
    is_counterexample_test: bool = False
    rationale_summary: str = ""
    gave_up: bool = False


class AgentEpisodeReport(BaseModel):
    """Final per-episode summary an agent hands back to the runner."""

    steps_taken: int
    final_hypotheses: list[HypothesisRecord] = Field(default_factory=list)
    gave_up: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class BaseAgent(Protocol):
    def reset(self, task: TaskSpec) -> None: ...

    def act(self, observation: Observation) -> AgentDecision: ...

    def finalize(self) -> AgentEpisodeReport: ...
