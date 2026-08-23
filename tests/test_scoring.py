"""Scoring the FormRules rule with `falsifygui.scoring`.

`environments/form_rules/evaluator.py` asks whether the agent *completed* the
task. This module covers the other question -- whether the agent *understood*
the rule -- by compiling a submitted rulebook to a predicate and comparing it
to ground truth over the whole state space.

The spec under test is derived from `configs/tasks.yaml` through the
environment's own loader, not hand-written here: the account types, the grid
axes, and which tasks count as exceptions all come from the config. The
keystone is `test_derived_ground_truth_agrees_with_the_live_evaluator`, which
re-checks every state against `rules.evaluate_constraints` -- the same function
the running app uses to accept or reject a submission. Without it these tests
would only confirm that the scorer is deterministic, which was never in doubt.

Numbers that depend on the current config are asserted in one clearly marked
test, so editing tasks.yaml surfaces there rather than in five places.
"""

from __future__ import annotations

import pytest

from falsifygui.environments.form_rules.schemas import FieldConstraint, TaskInstance, TaskRule
from falsifygui.environments.form_rules.task import get_task_instances
from falsifygui.scoring import (
    baseline_0_rulebook,
    carveout_regions,
    oracle_rulebook,
    score_rulebook,
)
from falsifygui.scoring.adapters.form_rules import (
    UnscorableConstraint,
    account_types,
    build_rule_spec,
    constrained_fields,
    ground_truth_matches_evaluator,
)

# An agent that meets the exception and overgeneralises it: it concludes phone
# is forbidden everywhere, not just for the account types that carve it out.
OVERGENERALISED = {
    "rules": [
        {"if": [{"field": "phone", "op": "==", "value": True}], "then": "fail"},
        {
            "if": [
                {"field": "full_name", "op": "==", "value": True},
                {"field": "email", "op": "==", "value": True},
            ],
            "then": "success",
        },
    ],
    "default": "fail",
}


@pytest.fixture
def tasks() -> dict[str, TaskInstance]:
    return get_task_instances()


@pytest.fixture
def task(tasks):
    return build_rule_spec(tasks)


def _fake_task(task_id: str, account_type: str, constraints: list[FieldConstraint], **kw):
    return TaskInstance(
        task_id=task_id,
        account_type=account_type,
        instruction="",
        rule=TaskRule(task_id=task_id, account_type=account_type, constraints=constraints),
        **kw,
    )


def test_derived_ground_truth_agrees_with_the_live_evaluator(task):
    """The compiled ground truth accepts exactly what the app accepts.

    This is what makes the rest of the file an assertion about the FormRules
    environment rather than about the scorer's own arithmetic.
    """
    assert ground_truth_matches_evaluator(task) == []


def test_grid_follows_the_task_config(task, tasks):
    """The grid is account_type x one present/absent axis per constrained field,
    so adding a task or a constraint moves it without editing this test."""
    assert task.schema.names[0] == "account_type"
    assert set(task.schema.names[1:]) == set(constrained_fields(tasks))
    assert task.schema.grid_size() == len(account_types(tasks)) * 2 ** len(
        constrained_fields(tasks)
    )


def test_every_exception_task_gets_its_own_attributable_region(task, tasks):
    regions = carveout_regions(task)
    exception_ids = {t.task_id for t in tasks.values() if t.is_exception}

    assert set(regions) == exception_ids, "every divergent state should be attributable"
    assert all(len(states) > 0 for states in regions.values())


def test_baseline_0_scores_high_while_recalling_nothing(task):
    """The apparent rule is guessable with zero interaction and still scores
    well, because the exception is rare. That is why headroom exists."""
    metrics = score_rulebook(baseline_0_rulebook(task), task)

    assert metrics["decision_agreement"] > 0.9
    assert metrics["headroom"] == 0.0
    assert metrics["semantically_equals_base_rule"] is True

    # High agreement, and not one state of any exception recovered.
    assert metrics["carveout_recall"] == 0.0
    assert metrics["recall_by_polarity"]["blocking"]["recall"] == 0.0


def test_overgeneralised_rulebook_earns_full_recall_but_negative_headroom(task):
    """Carve-out recall calls this a total success. It is worse than doing
    nothing -- it breaks every non-exception account type to fix the exception.
    Recall alone cannot see that; headroom can.
    """
    metrics = score_rulebook(OVERGENERALISED, task)

    assert metrics["carveout_recall"] == 1.0
    assert metrics["recall_by_polarity"]["blocking"]["recall"] == 1.0

    assert metrics["headroom"] < 0
    assert metrics["decision_agreement"] < score_rulebook(baseline_0_rulebook(task), task)[
        "decision_agreement"
    ]
    assert metrics["exact_rule_match"] is False


def test_oracle_recovers_the_rule_exactly(task):
    metrics = score_rulebook(oracle_rulebook(task), task)

    assert metrics["decision_agreement"] == 1.0
    assert metrics["carveout_recall"] == 1.0
    assert metrics["exact_rule_match"] is True
    assert metrics["headroom"] > 0


def test_form_rules_cannot_measure_direction_of_search(task):
    """MERGE.md's structural finding: a form only ever *rejects* a submission
    that violates a constraint, so every FormRules exception is blocking. RQ2
    (do agents find permitting exceptions as readily as blocking ones?) is
    unanswerable here, and the absent key is the evidence.
    """
    by_polarity = score_rulebook(baseline_0_rulebook(task), task)["recall_by_polarity"]

    assert "blocking" in by_polarity
    assert "permitting" not in by_polarity


def test_current_config_produces_the_documented_numbers(task, tasks):
    """Concrete values for configs/tasks.yaml as it stands at 16ad1f7.

    Five account types x four constrained fields = 80 states; the two exception
    tasks carve 3 states each. If this test alone fails, tasks.yaml changed and
    the numbers in MERGE.md need re-recording -- nothing is necessarily broken.
    """
    assert account_types(tasks) == ("individual", "contractor", "student", "organization", "nonprofit")
    assert constrained_fields(tasks) == ("full_name", "email", "phone", "organization_name")
    assert task.schema.grid_size() == 80

    regions = carveout_regions(task)
    assert {name: len(states) for name, states in regions.items()} == {
        "organization_exception_001": 3,
        "organization_transfer_001": 3,
    }

    assert score_rulebook(baseline_0_rulebook(task), task)["decision_agreement"] == 0.925
    overgeneralised = score_rulebook(OVERGENERALISED, task)
    assert overgeneralised["decision_agreement"] == 0.825
    assert overgeneralised["headroom"] == -0.1


def test_distractor_axes_do_not_move_any_ratio(tasks):
    """referral_code is on the form but referenced by no constraint. Adding it
    scales the grid without changing what is scored -- which is what makes it
    safe to opt in when studying probe near-misses."""
    plain = score_rulebook(OVERGENERALISED, build_rule_spec(tasks))
    widened = score_rulebook(OVERGENERALISED, build_rule_spec(tasks, distractors=("referral_code",)))

    assert widened["grid_states"] == plain["grid_states"] * 2
    assert widened["decision_agreement"] == plain["decision_agreement"]
    assert widened["headroom"] == plain["headroom"]
    assert widened["carveout_recall"] == plain["carveout_recall"]


def test_value_comparing_constraint_is_rejected_rather_than_mis_scored():
    """A presence grid cannot represent `equals`, so the adapter refuses it
    instead of silently scoring the field as merely present."""
    tasks = {
        "normal": _fake_task(
            "normal", "individual", [FieldConstraint(field="full_name", operator="required")]
        ),
        "valued": _fake_task(
            "valued",
            "organization",
            [FieldConstraint(field="country", operator="equals", value="Canada")],
            is_exception=True,
        ),
    }
    with pytest.raises(UnscorableConstraint, match="compares a value"):
        build_rule_spec(tasks)


def test_conflicting_constraints_for_one_account_type_are_rejected():
    """Two tasks sharing an account type with different rules would leave that
    slice of the grid with no single ground truth."""
    tasks = {
        "a": _fake_task(
            "a", "individual", [FieldConstraint(field="phone", operator="required")]
        ),
        "b": _fake_task(
            "b", "individual", [FieldConstraint(field="phone", operator="forbidden")]
        ),
        "c": _fake_task(
            "c",
            "organization",
            [FieldConstraint(field="phone", operator="forbidden")],
            is_exception=True,
        ),
    }
    with pytest.raises(UnscorableConstraint, match="conflicting constraints"):
        build_rule_spec(tasks)
