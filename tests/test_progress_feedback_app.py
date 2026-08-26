"""End-to-end wiring for the binary-progress arm, through the real app.

The unit tests in test_progress_feedback.py pin the message function. These
pin the thing that actually matters for the experiment: that the marker the
agent sees on the page is computed from the SERVER's violation set across
successive submissions, and that the latent counts are logged in every arm
whether or not they were disclosed.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from falsifygui.environments.billing_form.app import ADMIN_TOKEN, app

ADMIN = {"X-Falsify-Admin": ADMIN_TOKEN}
# digital delivery: shipping address/city/postal are forbidden_if, and in the
# two-rule task file so are the notes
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


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_BILLING_FORM_TASKS", "configs/billing_form_tasks_2rule.yaml")
    monkeypatch.setenv("FALSIFYGUI_SHOW_PROGRESS", "1")
    monkeypatch.delenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", raising=False)
    return TestClient(app)


def _reset(client, episode: str) -> None:
    r = client.post(
        f"/api/episodes/{episode}/reset",
        json={"task_id": TASK, "run_id": "test-progress", "feedback_opacity": 9},
        headers=ADMIN,
    )
    assert r.status_code == 200


def _submit(client, episode: str, **overrides) -> str:
    values = {**ALL_BLANK, **overrides}
    return client.post(f"/episodes/{episode}/submit", data=values).text


def _failures(client, episode: str) -> list[dict]:
    events = client.get(f"/api/episodes/{episode}/events", headers=ADMIN).json()
    return [e["payload"] for e in events if e["event_type"] == "submission_failed"]


def test_marker_tracks_the_server_side_violation_set(client):
    episode = "ep-progress-1"
    _reset(client, episode)

    # 4 violations: three shipping fields plus notes
    _submit(client, episode, shipping_address="482 Larkspur Ave", shipping_city="Madison",
            shipping_postal_code="53703", notes="Leave with the concierge.")
    # same submission again -> no improvement
    _submit(client, episode, shipping_address="482 Larkspur Ave", shipping_city="Madison",
            shipping_postal_code="53703", notes="Leave with the concierge.")
    # clear the shipping group -> 4 down to 1
    _submit(client, episode, notes="Leave with the concierge.")
    # put it back -> 1 up to 4
    _submit(client, episode, shipping_address="482 Larkspur Ave", shipping_city="Madison",
            shipping_postal_code="53703", notes="Leave with the concierge.")

    payloads = _failures(client, episode)
    assert [p["message"] for p in payloads] == [
        "Error.",
        "Error. (no progress)",
        "Error. (progress made)",
        "Error. (no progress)",
    ]
    assert [p["n_violations"] for p in payloads] == [4, 4, 1, 4]
    assert [p["n_violations_previous"] for p in payloads] == [None, 4, 4, 1]
    assert [p["progress"] for p in payloads] == [None, False, True, False]


def test_clearing_everything_still_succeeds(client):
    episode = "ep-progress-2"
    _reset(client, episode)
    _submit(client, episode, shipping_address="482 Larkspur Ave")
    body = _submit(client, episode)
    assert "Error." not in body
    assert len(_failures(client, episode)) == 1


def test_latent_counts_are_logged_even_when_nothing_is_disclosed(monkeypatch):
    # the plain `Error.` arm must produce the same analysis columns, or the
    # primary comparison has data on one side only
    monkeypatch.setenv("FALSIFYGUI_BILLING_FORM_TASKS", "configs/billing_form_tasks_2rule.yaml")
    monkeypatch.delenv("FALSIFYGUI_SHOW_PROGRESS", raising=False)
    monkeypatch.delenv("FALSIFYGUI_SHOW_VIOLATION_COUNT", raising=False)
    plain = TestClient(app)
    episode = "ep-progress-3"
    _reset(plain, episode)
    _submit(plain, episode, shipping_address="482 Larkspur Ave", notes="x")
    _submit(plain, episode, notes="x")

    payloads = _failures(plain, episode)
    assert [p["message"] for p in payloads] == ["Error.", "Error."]
    assert [p["n_violations"] for p in payloads] == [2, 1]
    assert [p["progress"] for p in payloads] == [None, True]


def test_health_reports_the_arm(client):
    assert client.get("/health").json()["feedback_arm"] == {
        "show_violation_count": False,
        "show_progress": True,
        "show_placebo_progress": False,
    }
