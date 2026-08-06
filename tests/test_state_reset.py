from falsifygui.environments.form_rules.schemas import SubmissionAttempt
from falsifygui.environments.form_rules.state import EpisodeState, InMemoryEpisodeStore


def _snapshot(state: EpisodeState) -> tuple:
    return (dict(state.field_values), list(state.submissions), list(state.records), state.last_error_message)


def test_repeated_resets_produce_identical_state():
    store = InMemoryEpisodeStore()

    state1 = store.reset("ep1", "individual_001", "moderate")
    snapshot1 = _snapshot(state1)

    state1.field_values["full_name"] = "mutated"
    state1.submissions.append(
        SubmissionAttempt(
            attempt_index=0, values={}, violated_constraints=[], success=True,
            is_first_submission=True, matched_dominant_pattern=True, plausible_counterexample_test=False,
        )
    )

    state2 = store.reset("ep1", "individual_001", "moderate")
    snapshot2 = _snapshot(state2)

    assert snapshot1 == snapshot2
    assert state2.field_values == {}
    assert state2.submissions == []
    assert state2.records == []


def test_one_episode_does_not_contaminate_the_next():
    store = InMemoryEpisodeStore()

    ep1 = store.reset("ep1", "organization_exception_001", "moderate")
    ep1.records.append({"id": "rec-ep1-1", "full_name": "Maya Chen"})
    ep1.field_values["phone"] = "+1 555 010 2384"

    ep2 = store.reset("ep2", "individual_001", "moderate")

    assert ep2.records == []
    assert ep2.field_values == {}
    assert ep2.task_id == "individual_001"
    # the first episode's state object is untouched by the second reset
    assert store.get("ep1").records == [{"id": "rec-ep1-1", "full_name": "Maya Chen"}]


def test_reset_via_app_endpoint_is_deterministic(client, admin_headers):
    body = {"task_id": "individual_001", "run_id": "test"}

    r1 = client.post("/api/episodes/epX/reset", json=body, headers=admin_headers)
    r2 = client.post("/api/episodes/epX/reset", json=body, headers=admin_headers)

    assert r1.status_code == 200
    assert r1.json() == r2.json()

    form1 = client.get("/episodes/epX/form").text
    form2 = client.get("/episodes/epX/form").text
    assert form1 == form2
