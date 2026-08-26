"""The human-baseline harness: same episode plumbing agent runs use."""

from __future__ import annotations

import json

import pytest

from falsifygui.experiments.play import play_episode


def test_play_runs_a_full_episode(tmp_path, monkeypatch):
    # A human who submits nothing: the episode still resets, evaluates, and
    # records through the same endpoints agent runs use.
    monkeypatch.setattr("builtins.input", lambda *a: "")
    record_path = play_episode(
        "form_rules",
        "organization_exception_001",
        participant="test-subject",
        feedback_opacity=9,
        output_dir=str(tmp_path),
        open_browser=False,
    )
    record = json.loads(record_path.read_text())
    assert record["agent_type"] == "human"
    assert record["feedback_opacity"] == 9
    assert record["evaluation"]["success"] is False
    assert record["evaluation"]["submission_attempts"] == 0


def test_second_attempt_by_same_participant_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda *a: "")
    kwargs = dict(
        participant="repeat-subject",
        feedback_opacity=9,
        output_dir=str(tmp_path),
        open_browser=False,
    )
    play_episode("form_rules", "organization_exception_001", **kwargs)
    with pytest.raises(SystemExit, match="memory-reset"):
        play_episode("form_rules", "organization_exception_001", **kwargs)


def test_unknown_task_is_rejected_with_the_known_list(tmp_path):
    with pytest.raises(ValueError, match="individual_001"):
        play_episode("form_rules", "nope", participant="x", output_dir=str(tmp_path))
