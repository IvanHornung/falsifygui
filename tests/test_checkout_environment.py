"""The ported checkout environment: Karthik's pilot behind the shared engine.

Three promises under test: every shipped task still loads and scores through
`falsifygui.scoring` (the pilot's own engine, extracted); the original
carve-out task's 8:1 region imbalance is *detected* rather than repeated; and
the new matched task pins blocking and permitting at exactly 20 states each,
making it the first task where direction-of-search is measurable unconfounded
by rarity.
"""

from __future__ import annotations

import pytest

from falsifygui.environments.checkout.app import app
from falsifygui.environments.checkout.environment import Transaction, transaction_succeeds
from falsifygui.environments.checkout.task_loader import list_tasks, load_task
from falsifygui.scoring import (
    assert_region_balance,
    baseline_0_rulebook,
    carveout_regions,
    check_region_balance,
    compile_rulebook,
    oracle_rulebook,
    score_rulebook,
)
from falsifygui.scoring.spec import TaskInstance as ScoringTaskInstance

LEGACY_TASKS = 9
CARVEOUT_TASKS = {"carveout_1", "carveout_1_swapped", "carveout_2_matched"}


def test_all_shipped_tasks_load_and_satisfy_the_scoring_protocol():
    task_ids = set(list_tasks())
    assert CARVEOUT_TASKS <= task_ids
    assert len(task_ids) == LEGACY_TASKS + len(CARVEOUT_TASKS)
    for task_id in task_ids:
        task = load_task(task_id)
        assert isinstance(task, ScoringTaskInstance)


def test_legacy_rulebook_conversion_matches_the_original_engine():
    """The generalised engine must be a strict superset of the pilot's
    behaviour: identical verdicts on every state of a legacy task's grid."""
    task = load_task("transaction_medium_001")
    assert task.is_legacy()
    predicate = compile_rulebook(task.ground_truth_rulebook(), task.schema)
    for state in task.schema.grid():
        via_original = transaction_succeeds(
            Transaction(state["amount"], state["verified"], state["frozen"], state["premium"]),
            task.rule,
        )
        assert predicate(state) == via_original, state


def test_carveout_1_imbalance_is_detected_not_inherited():
    """The defect that motivated the redesign, kept as a regression sentinel:
    if this starts passing balance, someone silently changed Karthik's task."""
    report = check_region_balance(load_task("carveout_1"))
    assert report.sizes == {"A_api_ceiling": 40, "B_mobile_micro": 5}
    assert report.ratio == 8.0
    assert not report.balanced
    with pytest.raises(ValueError, match="not polarity-balanced"):
        assert_region_balance(load_task("carveout_1"))


def test_matched_task_pins_both_polarities_at_equal_size():
    task = load_task("carveout_2_matched")
    regions = carveout_regions(task)
    assert {name: len(states) for name, states in regions.items()} == {
        "A_api_ceiling": 20,
        "B_mobile_micro": 20,
    }
    report = check_region_balance(task)
    assert report.balanced and report.ratio == 1.0
    assert_region_balance(task)  # must not raise


def test_matched_task_exposes_both_polarities_to_the_scorer():
    """The point of the redesign: recall_by_polarity carries BOTH keys at
    equal n -- direction-of-search, unconfounded. No form task can do this."""
    task = load_task("carveout_2_matched")
    metrics = score_rulebook(baseline_0_rulebook(task), task)

    by_polarity = metrics["recall_by_polarity"]
    assert set(by_polarity) == {"blocking", "permitting"}
    assert by_polarity["blocking"]["n_states"] == by_polarity["permitting"]["n_states"] == 20
    assert by_polarity["blocking"]["recall"] == by_polarity["permitting"]["recall"] == 0.0

    oracle = score_rulebook(oracle_rulebook(task), task)
    assert oracle["exact_rule_match"] is True
    assert oracle["carveout_recall"] == 1.0


def test_matched_task_shares_grid_and_base_rule_with_carveout_1():
    """Counterfactual-pair discipline: only the carve-out conditions moved."""
    original, matched = load_task("carveout_1"), load_task("carveout_2_matched")
    assert matched.schema.grid_size() == original.schema.grid_size() == 1224
    assert matched.base_rule == original.base_rule
    assert [f.public() for f in matched.schema.fields] == [
        f.public() for f in original.schema.fields
    ]


def test_app_serves_and_runs_an_experiment():
    client = app.test_client()
    assert client.get("/health").status_code == 200

    response = client.post("/api/reset/carveout_2_matched")
    assert response.status_code == 200

    client.post(
        "/experiment",
        data={"amount": "30", "verified": "on", "channel": "mobile", "region": "domestic"},
    )
    state = client.get("/api/state").get_json()
    assert len(state["history"]) == 1
    # amount 30, verified, not frozen, mobile: inside the permitting carve-out.
    assert state["history"][0]["result"] == "Transaction succeeded"

    # Rulebook submission is validated for syntax only.
    client.post("/hypothesis", data={"rulebook": '{"rules": "nope"}'})
    assert client.get("/api/state").get_json()["rulebook"] is None
    good = (
        '{"rules": [{"if": [{"field": "amount", "op": ">=", "value": 50}],'
        ' "then": "success"}], "default": "fail"}'
    )
    client.post("/hypothesis", data={"rulebook": good})
    assert client.get("/api/state").get_json()["rulebook"] is not None


def test_browsergym_task_module_imports_and_builds_goals():
    from falsifygui.environments.checkout.browsergym_task import CarveOutTransactionTask  # noqa: F401
    from falsifygui.environments.checkout.goals import build_goal

    goal = build_goal(load_task("carveout_2_matched"))
    assert "rulebook" in goal.lower()
    assert "15 experiments" in goal
