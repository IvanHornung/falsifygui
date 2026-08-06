import gymnasium as gym

import falsifygui.browsergym_ext.registration as registration
from falsifygui.environments.form_rules.task import get_task_instances

EXPECTED_TASK_IDS = {
    "individual_001",
    "contractor_001",
    "student_001",
    "organization_exception_001",
    "organization_transfer_001",
}


def test_task_metadata_loads_with_expected_ids_and_account_types():
    tasks = get_task_instances()
    assert set(tasks) == EXPECTED_TASK_IDS
    assert tasks["individual_001"].account_type == "individual"
    assert tasks["organization_exception_001"].account_type == "organization"
    assert tasks["organization_transfer_001"].account_type == "nonprofit"


def test_apparent_rule_examples_precede_first_exception_in_default_curriculum():
    import yaml

    from falsifygui.environments.form_rules.task import DEFAULT_TASKS_PATH

    order = [t["task_id"] for t in yaml.safe_load(DEFAULT_TASKS_PATH.read_text())["tasks"]]
    tasks = get_task_instances()
    first_exception_index = next(i for i, tid in enumerate(order) if tasks[tid].is_exception)
    assert first_exception_index >= 3  # three normal tasks come first


def test_registered_task_ids_match_expected_prefix():
    ids = registration.registered_task_ids()
    assert len(ids) == len(EXPECTED_TASK_IDS)
    for tid in EXPECTED_TASK_IDS:
        assert f"falsifygui.form_rules.{tid}" in ids


def test_each_task_id_can_be_instantiated_via_gym_make():
    for short_id in EXPECTED_TASK_IDS:
        env = gym.make(f"browsergym/falsifygui.form_rules.{short_id}")
        try:
            assert env.unwrapped.task_entrypoint is not None
        finally:
            env.close()


def test_task_rule_hidden_endpoint_requires_admin_token(client):
    client.post(
        "/api/episodes/ep1/reset",
        json={"task_id": "organization_exception_001", "run_id": "test"},
        headers={"X-Falsify-Admin": "dev-admin-token"},
    )
    r = client.get("/api/tasks/organization_exception_001/rule")
    assert r.status_code == 403

    r_ok = client.get(
        "/api/tasks/organization_exception_001/rule", headers={"X-Falsify-Admin": "dev-admin-token"}
    )
    assert r_ok.status_code == 200
    assert any(c["operator"] == "forbidden" for c in r_ok.json()["constraints"])
