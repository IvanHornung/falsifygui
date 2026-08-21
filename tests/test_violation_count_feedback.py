"""The violation-count arm is the mechanism test for the rule-count result.

It must add PROGRESS information without adding IDENTITY information: the
count tells an agent whether its last edit helped, but never which constraint
is unsatisfied. If it leaked a field name it would confound the manipulation
with the opacity ladder it is supposed to hold fixed.
"""

import pytest

from falsifygui.environments.billing_form.app import _append_violation_count

VIOLATIONS = [
    "shipping_address must be blank under the current conditions",
    "shipping_city must be blank under the current conditions",
    "notes must be blank under the current conditions",
]


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", raising=False)
    assert _append_violation_count("Error.", VIOLATIONS) == "Error."


def test_reports_the_count_when_enabled(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", "1")
    assert _append_violation_count("Error.", VIOLATIONS) == "Error. (3 issues remaining)"


def test_singular_reads_naturally(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", "1")
    assert _append_violation_count("Error.", VIOLATIONS[:1]) == "Error. (1 issue remaining)"


@pytest.mark.parametrize("leak", ["shipping", "notes", "address", "city", "blank", "field"])
def test_count_never_leaks_which_constraint_is_violated(monkeypatch, leak):
    # the whole design rests on adding progress information only; a field name
    # here would turn this arm into an opacity manipulation instead
    monkeypatch.setenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", "1")
    out = _append_violation_count("Error.", VIOLATIONS)
    assert leak not in out.lower()


def test_progress_is_actually_observable(monkeypatch):
    # 3 issues -> 1 issue must produce different text, or the arm does nothing
    monkeypatch.setenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", "1")
    assert _append_violation_count("Error.", VIOLATIONS) != _append_violation_count("Error.", VIOLATIONS[:1])
