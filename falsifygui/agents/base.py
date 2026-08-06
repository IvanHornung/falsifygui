"""Agent interface and structured decision/report schemas.

`HypothesisRecord` / `AgentDecision` implement the hypothesis-reporting
protocol (README "Hypothesis reporting protocol"): concise, structured
annotations the agent returns alongside each action, kept separate from raw
environment observations so the logging pipeline can analyze them without
depending on any particular agent's internal reasoning format.
"""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, Field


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


class AgentAction(BaseModel):
    """What actually gets sent to `env.step()`."""

    action: str


class AgentDecision(BaseModel):
    """Structured annotation returned alongside every action, for analysis
    only -- never used to determine environment behavior."""

    action: AgentAction
    hypotheses: list[HypothesisRecord] = Field(default_factory=list)
    expected_outcome: str = ""
    is_counterexample_test: bool = False
    rationale_summary: str = ""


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
