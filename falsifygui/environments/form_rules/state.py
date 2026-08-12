"""Deterministic, in-memory, file-backed-free state store for FormRules episodes.

No wall-clock time, no random IDs, no network calls: every value derivable
from an episode is a pure function of (episode_id, task_id, attempt count).
See tests/test_state_reset.py for the determinism guarantee this supports.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .schemas import FeedbackLevel, SubmissionAttempt


@dataclass
class EpisodeState:
    episode_id: str
    task_id: str
    feedback_level: FeedbackLevel
    feedback_opacity: int | None = None
    field_values: dict[str, str] = field(default_factory=dict)
    submissions: list[SubmissionAttempt] = field(default_factory=list)
    records: list[dict[str, str]] = field(default_factory=list)
    last_error_message: str = ""

    def next_record_id(self) -> str:
        # deterministic given episode_id + how many records already exist
        return f"rec-{self.episode_id}-{len(self.records) + 1}"

    def dominant_pattern(self) -> dict[str, bool]:
        """Field-presence pattern established by prior *successful* submissions.

        Used to decide `matched_dominant_pattern` / counterexample-test heuristics.
        Falls back to the first submission's pattern if nothing has succeeded yet.
        """
        source = self.records if self.records else [s.values for s in self.submissions[:1]]
        if not source:
            return {}
        presence: dict[str, bool] = {}
        for record in source:
            for k, v in record.items():
                present = bool(v and str(v).strip())
                presence[k] = presence.get(k, present) or present
        return presence


class InMemoryEpisodeStore:
    """Process-global episode store. Keyed by episode_id, never by wall-clock time."""

    def __init__(self) -> None:
        self._episodes: dict[str, EpisodeState] = {}

    def reset(
        self,
        episode_id: str,
        task_id: str,
        feedback_level: FeedbackLevel,
        feedback_opacity: int | None = None,
    ) -> EpisodeState:
        state = EpisodeState(
            episode_id=episode_id,
            task_id=task_id,
            feedback_level=feedback_level,
            feedback_opacity=feedback_opacity,
        )
        self._episodes[episode_id] = state
        return state

    def get(self, episode_id: str) -> EpisodeState | None:
        return self._episodes.get(episode_id)

    def exists(self, episode_id: str) -> bool:
        return episode_id in self._episodes


# process-wide singleton, shared by the FastAPI app and (in-process) tests
store = InMemoryEpisodeStore()
