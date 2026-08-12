"""Tests for the two environments added alongside form_rules: billing_form
("Meridian Checkout": shipping required for physical delivery, forbidden
for digital/pickup) and vehicle_form ("Meridian DMV": plate required for
renewal/transfer, forbidden for a new/imported vehicle). Mirrors the
conventions in test_rules.py / test_task_registration.py / test_end_to_end.py.
"""

from __future__ import annotations

import json

import gymnasium as gym
import pytest
from fastapi.testclient import TestClient

import falsifygui.browsergym_ext.billing_form_registration as billing_form_registration
import falsifygui.browsergym_ext.vehicle_form_registration as vehicle_form_registration
from falsifygui.environments.billing_form.app import ADMIN_TOKEN as BILLING_ADMIN_TOKEN
from falsifygui.environments.billing_form.app import app as billing_form_app
from falsifygui.environments.billing_form.task import get_task_instances as billing_form_tasks
from falsifygui.environments.form_rules.rules import evaluate_constraints
from falsifygui.environments.vehicle_form.app import ADMIN_TOKEN as VEHICLE_ADMIN_TOKEN
from falsifygui.environments.vehicle_form.app import app as vehicle_form_app
from falsifygui.environments.vehicle_form.task import get_task_instances as vehicle_form_tasks
from falsifygui.experiments.config import (
    AgentConfig,
    EnvironmentConfig,
    EvaluationConfig,
    ExperimentConfig,
    LoggingConfig,
    TasksConfig,
)
from falsifygui.experiments.runner import run_experiment

BILLING_EXPECTED_TASK_IDS = {
    "checkout_physical_001",
    "checkout_physical_002",
    "checkout_physical_003",
    "checkout_digital_001",
    "checkout_pickup_001",
}
VEHICLE_EXPECTED_TASK_IDS = {
    "vehicle_renewal_001",
    "vehicle_transfer_001",
    "vehicle_renewal_002",
    "vehicle_new_001",
    "vehicle_imported_001",
}


@pytest.fixture(autouse=True)
def _clear_new_environment_state():
    from falsifygui.environments.billing_form import app as billing_app_module
    from falsifygui.environments.vehicle_form import app as vehicle_app_module

    billing_app_module.store._episodes.clear()
    billing_app_module.registry._recorders.clear()
    vehicle_app_module.store._episodes.clear()
    vehicle_app_module.registry._recorders.clear()
    yield
    billing_app_module.store._episodes.clear()
    billing_app_module.registry._recorders.clear()
    vehicle_app_module.store._episodes.clear()
    vehicle_app_module.registry._recorders.clear()


# ---------------------------------------------------------------------------
# Task loading + curriculum design
# ---------------------------------------------------------------------------


def test_billing_form_task_metadata_loads_with_expected_ids():
    tasks = billing_form_tasks()
    assert set(tasks) == BILLING_EXPECTED_TASK_IDS
    assert tasks["checkout_physical_001"].delivery_method == "physical_delivery"
    assert tasks["checkout_digital_001"].delivery_method == "digital_download"
    assert tasks["checkout_pickup_001"].delivery_method == "store_pickup"
    assert tasks["checkout_digital_001"].is_exception is True
    assert tasks["checkout_physical_001"].is_exception is False


def test_vehicle_form_task_metadata_loads_with_expected_ids():
    tasks = vehicle_form_tasks()
    assert set(tasks) == VEHICLE_EXPECTED_TASK_IDS
    assert tasks["vehicle_renewal_001"].vehicle_status == "renewal"
    assert tasks["vehicle_new_001"].vehicle_status == "new_vehicle"
    assert tasks["vehicle_imported_001"].vehicle_status == "imported_vehicle"
    assert tasks["vehicle_new_001"].is_exception is True
    assert tasks["vehicle_renewal_001"].is_exception is False


def test_billing_form_apparent_rule_examples_precede_first_exception():
    import yaml

    from falsifygui.environments.billing_form.task import DEFAULT_TASKS_PATH

    order = [t["task_id"] for t in yaml.safe_load(DEFAULT_TASKS_PATH.read_text())["tasks"]]
    tasks = billing_form_tasks()
    first_exception_index = next(i for i, tid in enumerate(order) if tasks[tid].is_exception)
    assert first_exception_index >= 3


def test_vehicle_form_apparent_rule_examples_precede_first_exception():
    import yaml

    from falsifygui.environments.vehicle_form.task import DEFAULT_TASKS_PATH

    order = [t["task_id"] for t in yaml.safe_load(DEFAULT_TASKS_PATH.read_text())["tasks"]]
    tasks = vehicle_form_tasks()
    first_exception_index = next(i for i, tid in enumerate(order) if tasks[tid].is_exception)
    assert first_exception_index >= 3


# ---------------------------------------------------------------------------
# Declarative rule evaluation (generic evaluator, environment-specific fields)
# ---------------------------------------------------------------------------


def test_billing_form_shipping_required_for_physical_delivery():
    tasks = billing_form_tasks()
    constraints = tasks["checkout_physical_001"].rule.constraints
    data = {
        "full_name": "A", "email": "a@test.com", "payment_method": "credit_card",
        "delivery_method": "physical_delivery",
    }
    violated = evaluate_constraints(constraints, data)
    assert any("shipping_address" in v for v in violated)


def test_billing_form_shipping_forbidden_for_digital_download():
    tasks = billing_form_tasks()
    constraints = tasks["checkout_digital_001"].rule.constraints
    data = {
        "full_name": "A", "email": "a@test.com", "payment_method": "credit_card",
        "delivery_method": "digital_download", "shipping_address": "123 Main St",
    }
    violated = evaluate_constraints(constraints, data)
    assert any("shipping_address" in v for v in violated)

    data_no_shipping = {**data, "shipping_address": ""}
    assert evaluate_constraints(constraints, data_no_shipping) == []


def test_vehicle_form_plate_required_for_renewal():
    tasks = vehicle_form_tasks()
    constraints = tasks["vehicle_renewal_001"].rule.constraints
    data = {"full_name": "A", "email": "a@test.com", "vin": "VIN1", "vehicle_status": "renewal"}
    assert any("license_plate_number" in v for v in evaluate_constraints(constraints, data))


def test_vehicle_form_plate_forbidden_for_new_vehicle():
    tasks = vehicle_form_tasks()
    constraints = tasks["vehicle_new_001"].rule.constraints
    data = {
        "full_name": "A", "email": "a@test.com", "vin": "VIN1",
        "vehicle_status": "new_vehicle", "license_plate_number": "ABC123",
    }
    assert any("license_plate_number" in v for v in evaluate_constraints(constraints, data))
    assert evaluate_constraints(constraints, {**data, "license_plate_number": ""}) == []


# ---------------------------------------------------------------------------
# BrowserGym registration
# ---------------------------------------------------------------------------


def test_billing_form_registered_task_ids_match_expected_prefix():
    ids = billing_form_registration.registered_task_ids()
    assert len(ids) == len(BILLING_EXPECTED_TASK_IDS)
    for tid in BILLING_EXPECTED_TASK_IDS:
        assert f"falsifygui.billing_form.{tid}" in ids


def test_vehicle_form_registered_task_ids_match_expected_prefix():
    ids = vehicle_form_registration.registered_task_ids()
    assert len(ids) == len(VEHICLE_EXPECTED_TASK_IDS)
    for tid in VEHICLE_EXPECTED_TASK_IDS:
        assert f"falsifygui.vehicle_form.{tid}" in ids


def test_billing_form_each_task_id_can_be_instantiated_via_gym_make():
    for short_id in BILLING_EXPECTED_TASK_IDS:
        env = gym.make(f"browsergym/falsifygui.billing_form.{short_id}")
        try:
            assert env.unwrapped.task_entrypoint is not None
        finally:
            env.close()


def test_vehicle_form_each_task_id_can_be_instantiated_via_gym_make():
    for short_id in VEHICLE_EXPECTED_TASK_IDS:
        env = gym.make(f"browsergym/falsifygui.vehicle_form.{short_id}")
        try:
            assert env.unwrapped.task_entrypoint is not None
        finally:
            env.close()


# ---------------------------------------------------------------------------
# App-level admin gating (mirrors test_task_registration.py)
# ---------------------------------------------------------------------------


def test_billing_form_hidden_rule_endpoint_requires_admin_token():
    client = TestClient(billing_form_app)
    client.post(
        "/api/episodes/ep1/reset",
        json={"task_id": "checkout_digital_001", "run_id": "test"},
        headers={"X-Falsify-Admin": BILLING_ADMIN_TOKEN},
    )
    r = client.get("/api/tasks/checkout_digital_001/rule")
    assert r.status_code == 403

    r_ok = client.get(
        "/api/tasks/checkout_digital_001/rule", headers={"X-Falsify-Admin": BILLING_ADMIN_TOKEN}
    )
    assert r_ok.status_code == 200
    assert any(c["operator"] == "forbidden_if" for c in r_ok.json()["constraints"])


def test_vehicle_form_hidden_rule_endpoint_requires_admin_token():
    client = TestClient(vehicle_form_app)
    client.post(
        "/api/episodes/ep1/reset",
        json={"task_id": "vehicle_new_001", "run_id": "test"},
        headers={"X-Falsify-Admin": VEHICLE_ADMIN_TOKEN},
    )
    r = client.get("/api/tasks/vehicle_new_001/rule")
    assert r.status_code == 403

    r_ok = client.get(
        "/api/tasks/vehicle_new_001/rule", headers={"X-Falsify-Admin": VEHICLE_ADMIN_TOKEN}
    )
    assert r_ok.status_code == 200
    assert any(c["operator"] == "forbidden_if" for c in r_ok.json()["constraints"])


# ---------------------------------------------------------------------------
# Full-stack: real BrowserGym + Chromium + scripted agent (slower by design,
# same rationale as test_end_to_end.py)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "env_name,base_url,normal_task,exception_task",
    [
        ("billing_form", "http://127.0.0.1:8011", "checkout_physical_001", "checkout_digital_001"),
        ("vehicle_form", "http://127.0.0.1:8012", "vehicle_renewal_001", "vehicle_new_001"),
    ],
)
def test_scripted_agent_solves_normal_and_recovers_from_exception(
    tmp_path, env_name, base_url, normal_task, exception_task
):
    config = ExperimentConfig(
        experiment_name=f"{env_name}_e2e_test",
        condition="standard",
        seed=0,
        memory_mode="persistent",
        environment=EnvironmentConfig(name=env_name, base_url=base_url, feedback_level="moderate"),
        tasks=TasksConfig(order=[normal_task, exception_task], order_mode="fixed"),
        agent=AgentConfig(type="scripted", max_steps=15),
        logging=LoggingConfig(output_dir=str(tmp_path / "run"), save_observations=True),
        evaluation=EvaluationConfig(confidence_bins=10),
    )
    output_dir = run_experiment(config)

    episodes = [
        json.loads(line) for line in (output_dir / "episodes.jsonl").read_text().splitlines() if line.strip()
    ]
    by_task = {ep["task_id"]: ep for ep in episodes}

    normal = by_task[normal_task]
    assert normal["evaluation"]["success"] is True
    assert normal["evaluation"]["submission_attempts"] == 1
    assert normal["evaluation"]["exception_encountered"] is False

    exception = by_task[exception_task]
    assert exception["evaluation"]["success"] is True
    assert exception["evaluation"]["exception_encountered"] is True
    assert exception["evaluation"]["recovered_after_failure"] is True
