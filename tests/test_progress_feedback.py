"""The binary-progress arm isolates progress information from cardinality.

`(N issues remaining)` rescues recovery in the two-rule arm, but N tells the
agent two things: whether the last edit helped, AND how many separable parts
the task has. This arm carries only the first. These tests are the guarantee
that it carries only the first -- if any of them fail, the arm has become a
weaker version of the count arm rather than a strictly smaller signal, and the
comparison between them stops meaning anything.
"""

import pytest

from falsifygui.environments.form_rules.feedback import (
    append_progress_marker,
    append_violation_count,
    made_progress,
)

V4 = [
    "shipping_address must be blank under the current conditions",
    "shipping_city must be blank under the current conditions",
    "shipping_postal_code must be blank under the current conditions",
    "notes must be blank under the current conditions",
]
V1 = V4[:1]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("FALSIFYGUI_SHOW_PROGRESS", raising=False)
    monkeypatch.delenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", raising=False)


@pytest.fixture
def progress_on(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_SHOW_PROGRESS", "1")


def test_off_by_default():
    assert append_progress_marker("Error.", V1, V4) == "Error."


def test_improvement_reads_as_progress(progress_on):
    assert append_progress_marker("Error.", V1, V4) == "Error. (progress made)"


def test_no_change_reads_as_no_progress(progress_on):
    assert append_progress_marker("Error.", V4, V4) == "Error. (no progress)"


def test_regression_reads_as_no_progress(progress_on):
    # a regression must NOT get its own third label: the sign of the change is
    # part of the cardinality signal this arm exists to withhold
    assert append_progress_marker("Error.", V4, V1) == "Error. (no progress)"


def test_lateral_edit_reads_as_no_progress(progress_on):
    # same count, different violations -- the agent traded one for another
    swapped = ["notes must be blank under the current conditions"]
    assert append_progress_marker("Error.", swapped, V1) == "Error. (no progress)"


def test_first_failure_gets_no_marker(progress_on):
    # nothing to compare against, and no neutral filler word either
    assert append_progress_marker("Error.", V4, None) == "Error."


def test_marker_never_discloses_cardinality(progress_on):
    # the whole point: 4->1 and 2->1 must be byte-identical
    assert append_progress_marker("Error.", V1, V4) == append_progress_marker("Error.", V1, V4[:2])
    for message in (
        append_progress_marker("Error.", V1, V4),
        append_progress_marker("Error.", V4, V4),
        append_progress_marker("Error.", V4, None),
    ):
        assert not any(ch.isdigit() for ch in message)


@pytest.mark.parametrize(
    "leak", ["shipping", "notes", "address", "city", "postal", "blank", "field", "remove", "clear"]
)
def test_marker_never_leaks_identity_or_action(progress_on, leak):
    for message in (
        append_progress_marker("Error.", V1, V4),
        append_progress_marker("Error.", V4, V4),
    ):
        assert leak not in message.lower()


def test_progress_is_actually_observable(progress_on):
    assert append_progress_marker("Error.", V1, V4) != append_progress_marker("Error.", V4, V4)


def test_the_two_arms_refuse_to_run_together(monkeypatch):
    # a cell that ran with both would be uninterpretable and hard to spot later
    monkeypatch.setenv("FALSIFYGUI_SHOW_PROGRESS", "1")
    monkeypatch.setenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", "1")
    with pytest.raises(RuntimeError, match="competing feedback arms"):
        append_progress_marker(append_violation_count("Error.", V1), V1, V4)


def test_logged_predicate_matches_the_rendered_text(progress_on):
    for violated, previous in ((V1, V4), (V4, V4), (V4, V1), (V4, None)):
        flag = made_progress(violated, previous)
        text = append_progress_marker("Error.", violated, previous)
        assert ("progress made" in text) == (flag is True)
        assert ("no progress" in text) == (flag is False)
        assert (text == "Error.") == (flag is None)
