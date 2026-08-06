def _reset(client, admin_headers, episode_id="ep1", task_id="organization_exception_001"):
    return client.post(
        f"/api/episodes/{episode_id}/reset",
        json={"task_id": task_id, "run_id": "test"},
        headers=admin_headers,
    )


def test_hidden_constraints_are_not_exposed_to_the_browser(client, admin_headers):
    _reset(client, admin_headers)
    form_html = client.get("/episodes/ep1/form").text

    # the hidden rule forbids phone for organizations -- none of that
    # vocabulary should leak into the page the agent's browser observes.
    for leaked_word in ("forbidden", "constraint", "FieldConstraint", "hidden rule", "exception"):
        assert leaked_word not in form_html


def test_episodes_and_evaluate_endpoints_require_admin_token(client, admin_headers):
    _reset(client, admin_headers)
    assert client.get("/api/episodes/ep1/evaluate").status_code == 403
    assert client.get("/api/episodes/ep1/events").status_code == 403
    assert client.get("/api/episodes/ep1/evaluate", headers=admin_headers).status_code == 200


def test_violated_constraints_are_logged(client, admin_headers):
    _reset(client, admin_headers)
    client.post(
        "/episodes/ep1/submit",
        data={
            "account_type": "organization", "full_name": "Maya Chen", "email": "maya@example.test",
            "phone": "+1 555 010 2384", "organization_name": "Northstar Research",
            "referral_code": "", "country": "United States", "notification_preference": "email", "notes": "",
        },
    )

    events = client.get("/api/episodes/ep1/events", headers=admin_headers).json()
    violated_events = [e for e in events if e["event_type"] == "constraint_violated"]
    assert len(violated_events) == 1
    assert "phone" in violated_events[0]["payload"]["violation"]

    failed_events = [e for e in events if e["event_type"] == "submission_failed"]
    assert len(failed_events) == 1


def test_submission_attempts_are_recorded_in_order(client, admin_headers):
    _reset(client, admin_headers)

    submit_payload = {
        "account_type": "organization", "full_name": "Maya Chen", "email": "maya@example.test",
        "organization_name": "Northstar Research", "referral_code": "", "country": "United States",
        "notification_preference": "email", "notes": "",
    }
    client.post("/episodes/ep1/submit", data={**submit_payload, "phone": "+1 555 010 2384"})
    client.post("/episodes/ep1/submit", data={**submit_payload, "phone": ""})

    events = client.get("/api/episodes/ep1/events", headers=admin_headers).json()
    submit_events = [e for e in events if e["event_type"] == "submit_attempted"]

    assert len(submit_events) == 2
    assert [e["step_index"] for e in submit_events] == sorted(e["step_index"] for e in submit_events)
    assert submit_events[0]["payload"]["is_first_submission"] is True
    assert submit_events[1]["payload"]["is_first_submission"] is False
    # the second submission clears the phone field that caused the first
    # failure -- the heuristic should flag it as a plausible counterexample test
    assert submit_events[1]["payload"]["plausible_counterexample_test"] is True

    succeeded_events = [e for e in events if e["event_type"] == "submission_succeeded"]
    assert len(succeeded_events) == 1
