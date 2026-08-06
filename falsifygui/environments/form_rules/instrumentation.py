"""Server-side event recording for FormRules episodes.

Events are structured (schemas.Event) and kept in-process per episode. The
experiment runner pulls them via GET /api/episodes/{id}/events and persists
them through falsifygui.logging.writer -- this module never touches disk
directly, so the web app stays a pure deterministic state machine.
"""

from __future__ import annotations

from datetime import UTC, datetime

from .schemas import Event


class EpisodeEventRecorder:
    def __init__(self, run_id: str, episode_id: str, task_id: str) -> None:
        self.run_id = run_id
        self.episode_id = episode_id
        self.task_id = task_id
        self._step_index = 0
        self._events: list[Event] = []

    def record(self, event_type: str, payload: dict | None = None) -> Event:
        event = Event(
            run_id=self.run_id,
            episode_id=self.episode_id,
            task_id=self.task_id,
            timestamp=datetime.now(UTC).isoformat(),
            step_index=self._step_index,
            event_type=event_type,
            payload=payload or {},
        )
        self._events.append(event)
        self._step_index += 1
        return event

    def events(self) -> list[Event]:
        return list(self._events)


class EventRecorderRegistry:
    """Process-global registry of recorders, keyed by episode_id."""

    def __init__(self) -> None:
        self._recorders: dict[str, EpisodeEventRecorder] = {}

    def create(self, run_id: str, episode_id: str, task_id: str) -> EpisodeEventRecorder:
        recorder = EpisodeEventRecorder(run_id=run_id, episode_id=episode_id, task_id=task_id)
        self._recorders[episode_id] = recorder
        return recorder

    def get(self, episode_id: str) -> EpisodeEventRecorder | None:
        return self._recorders.get(episode_id)


registry = EventRecorderRegistry()
