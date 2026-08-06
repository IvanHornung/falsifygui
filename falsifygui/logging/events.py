"""Agent-side event construction.

The FormRules app emits its own server-side events directly (task_started,
page_loaded, field_focused, field_changed, submit_attempted,
constraint_violated, submission_failed, submission_succeeded) via
falsifygui.environments.form_rules.instrumentation. This module builds the
agent-side counterparts using the *same* Event schema (agent_action,
agent_observation, agent_hypothesis, agent_confidence, counterexample_test,
hypothesis_revised, episode_terminated), so the runner can merge both
streams into one chronological per-episode event log.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from falsifygui.environments.form_rules.schemas import Event


def make_event(
    run_id: str,
    episode_id: str,
    task_id: str,
    step_index: int,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> Event:
    return Event(
        run_id=run_id,
        episode_id=episode_id,
        task_id=task_id,
        timestamp=datetime.now(UTC).isoformat(),
        step_index=step_index,
        event_type=event_type,
        payload=payload or {},
    )
