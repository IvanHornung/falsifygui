"""End-to-end wiring for the yoked/placebo arm, through the real app.

The unit tests pin the yoking rule. These pin the thing the experiment rests
on: that the marker rendered on the page comes from the donor sequence and NOT
from this episode's violation set, while every other byte of the page, and
every latent column the analysis uses, is identical to the truthful arm.

Deliberately mirrors tests/test_progress_feedback_app.py submission for
submission, so the two arms can be read side by side.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from falsifygui.environments.billing_form.app import ADMIN_TOKEN, app
from falsifygui.environments.form_rules import placebo as placebo_mod

ADMIN = {"X-Falsify-Admin": ADMIN_TOKEN}
TASK = "checkout_digital_001"
ALL_BLANK = {
    "full_name": "Dana Whitfield",
    "email": "dana.whitfield@example.test",
    "shipping_address": "",
    "shipping_city": "",
    "shipping_postal_code": "",
    "payment_method": "credit_card",
    "notes": "",
}
SHIPPING = {
    "shipping_address": "482 Larkspur Ave",
    "shipping_city": "Madison",
    "shipping_postal_code": "53703",
}


@pytest.fixture
def pool_file(tmp_path):
    # ep-placebo-1 is deliberately given the sequence that is WRONG about its
    # own trajectory: the donor says "no progress" exactly where this episode
    # really made progress, and vice versa.
    path = tmp_path / "pool.json"
    path.write_text(
        json.dumps(
            {
                "donors": [
                    {"episode_id": "ep-placebo-1", "task_id": TASK, "markers": [True, True, True]},
                    {"episode_id": "ep-placebo-2", "task_id": TASK, "markers": [True, False, True]},
                ]
            }
        )
    )
    return str(path)


@pytest.fixture
def client(monkeypatch, pool_file):
    monkeypatch.setenv("FALSIFYGUI_BILLING_FORM_TASKS", "configs/billing_form_tasks_2rule.yaml")
    monkeypatch.setenv("FALSIFYGUI_SHOW_PLACEBO_PROGRESS", "1")
    monkeypatch.setenv(placebo_mod.POOL_ENV, pool_file)
    monkeypatch.delenv("FALSIFYGUI_SHOW_PROGRESS", raising=False)
    monkeypatch.delenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", raising=False)
    placebo_mod._POOL_CACHE.clear()
    return TestClient(app)


def _reset(client, episode: str) -> None:
    r = client.post(
        f"/api/episodes/{episode}/reset",
        json={"task_id": TASK, "run_id": "test-placebo", "feedback_opacity": 9},
        headers=ADMIN,
    )
    assert r.status_code == 200


def _submit(client, episode: str, **overrides) -> str:
    return client.post(f"/episodes/{episode}/submit", data={**ALL_BLANK, **overrides}).text


def _failures(client, episode: str) -> list[dict]:
    events = client.get(f"/api/episodes/{episode}/events", headers=ADMIN).json()
    return [e["payload"] for e in events if e["event_type"] == "submission_failed"]


def _four_submissions(client, episode: str) -> list[dict]:
    """The same trajectory the truthful-arm test drives: 4 -> 4 -> 1 -> 4."""
    _reset(client, episode)
    _submit(client, episode, **SHIPPING, notes="Leave with the concierge.")
    _submit(client, episode, **SHIPPING, notes="Leave with the concierge.")
    _submit(client, episode, notes="Leave with the concierge.")
    _submit(client, episode, **SHIPPING, notes="Leave with the concierge.")
    return _failures(client, episode)


def test_marker_comes_from_the_donor_not_from_this_episode(client):
    payloads = _four_submissions(client, "ep-placebo-1")

    # ep-placebo-1 is yoked to ep-placebo-2's [True, False, True]
    assert [p["message"] for p in payloads] == [
        "Error.",
        "Error. (progress made)",
        "Error. (no progress)",
        "Error. (progress made)",
    ]
    # ...while its OWN progress went the other way on two of the three
    assert [p["progress"] for p in payloads] == [None, False, True, False]
    assert [p["placebo_progress"] for p in payloads] == [None, True, False, True]
    assert all(p["placebo_donor_episode_id"] in (None, "ep-placebo-2") for p in payloads)


def test_latent_columns_match_the_truthful_arm(client):
    payloads = _four_submissions(client, "ep-placebo-1")
    assert [p["n_violations"] for p in payloads] == [4, 4, 1, 4]
    assert [p["n_violations_previous"] for p in payloads] == [None, 4, 4, 1]


def test_first_failure_is_bare_and_unattributed(client):
    _reset(client, "ep-placebo-1")
    _submit(client, "ep-placebo-1", **SHIPPING)
    first = _failures(client, "ep-placebo-1")[0]
    assert first["message"] == "Error."
    assert first["placebo_progress"] is None
    assert first["placebo_donor_episode_id"] is None


def test_marker_survives_a_correct_submission_being_impossible_to_predict(client):
    # two episodes with identical trajectories get DIFFERENT markers, because
    # the marker is a property of the donor, not of the trajectory. This is the
    # single clearest expression of what the control does.
    a = [p["message"] for p in _four_submissions(client, "ep-placebo-1")]
    b = [p["message"] for p in _four_submissions(client, "ep-placebo-2")]
    assert a != b


def test_wrapping_is_recorded(client):
    _reset(client, "ep-placebo-1")
    for _ in range(5):  # donor has 3 markers; failures 2..6 need 5
        _submit(client, "ep-placebo-1", **SHIPPING)
    payloads = _failures(client, "ep-placebo-1")
    assert [p["placebo_wrapped"] for p in payloads] == [False, False, False, False, True]
    assert [p["placebo_donor_index"] for p in payloads] == [None, 0, 1, 2, 0]


def test_a_correct_submission_still_succeeds(client):
    _reset(client, "ep-placebo-1")
    _submit(client, "ep-placebo-1", **SHIPPING)
    body = _submit(client, "ep-placebo-1")
    assert "Error." not in body
    assert len(_failures(client, "ep-placebo-1")) == 1


def test_health_reports_the_arm(client):
    assert client.get("/health").json()["feedback_arm"] == {
        "show_violation_count": False,
        "show_progress": False,
        "show_placebo_progress": True,
    }
