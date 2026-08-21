"""Scoring the FormRules rule with `falsifygui.scoring`.

`environments/form_rules/evaluator.py` asks whether the agent *completed* the
task. This module covers the other question -- whether the agent *understood*
the rule -- by compiling a submitted rulebook to a predicate and comparing it
to ground truth over the whole state space.

The grid below is the scored form of `configs/tasks.yaml`. The three
non-exception tasks (individual/contractor/student) establish an apparent rule,
"phone is required"; `organization_exception_001` breaks it, forbidding phone
and requiring organization_name instead. `organization_transfer_001` is
deliberately *not* a second account_type value here: it is a separate task
instance testing whether a revised rule transfers under a new surface label,
and folding it into one grid would double the carve-out region and conflate the
two. `referral_code` is on the form but referenced by no constraint -- it is
carried as an irrelevant axis so near-miss probe analysis has somewhere to land.

Expected values are the ones recorded in falsifygui/scoring/MERGE.md.
"""

from __future__ import annotations

import pytest

from falsifygui.scoring import (
    CarveOut,
    FieldSchema,
    RuleSpec,
    baseline_0_rulebook,
    carveout_regions,
    oracle_rulebook,
    parse_field,
    score_rulebook,
)

# Presence/absence of each form field the constraints can talk about, plus one
# the constraints never mention.
PRESENCE_FIELDS = ("full_name", "email", "phone", "organization_name", "referral_code")

# The exception carries a distinct account_type; the other two stand in for the
# non-exception tasks that establish the apparent rule.
ACCOUNT_TYPES = ("individual", "contractor", "organization")


def _present(field: str) -> dict[str, object]:
    return {"field": field, "op": "==", "value": True}


def _absent(field: str) -> dict[str, object]:
    return {"field": field, "op": "==", "value": False}


# The apparent rule, as learnable from the three non-exception tasks alone.
BASE_RULE = {
    "rules": [
        {"if": [_present("full_name"), _present("email"), _present("phone")], "then": "success"}
    ],
    "default": "fail",
}

# organization_exception_001: phone forbidden, organization_name required.
ORG_CARVEOUT = CarveOut(
    name="org_forbids_phone",
    polarity="blocking",
    rules=[
        {
            "if": [{"field": "account_type", "op": "==", "value": "organization"}, _present("phone")],
            "then": "fail",
        },
        {
            "if": [
                {"field": "account_type", "op": "==", "value": "organization"},
                _present("full_name"),
                _present("email"),
                _present("organization_name"),
            ],
            "then": "success",
        },
    ],
)


@pytest.fixture
def task() -> RuleSpec:
    schema = FieldSchema(
        [
            parse_field(
                {"name": "account_type", "type": "categorical", "values": list(ACCOUNT_TYPES)}
            ),
            *(parse_field({"name": name, "type": "boolean"}) for name in PRESENCE_FIELDS),
        ]
    )
    return RuleSpec(schema=schema, base_rule=BASE_RULE, carveouts=(ORG_CARVEOUT,))


def test_grid_and_carveout_region_have_the_documented_sizes(task):
    assert task.schema.grid_size() == 96

    regions = carveout_regions(task)
    assert set(regions) == {"org_forbids_phone"}, "every divergent state should be attributable"
    assert len(regions["org_forbids_phone"]) == 6

    # The exception is rare enough that ignoring it still scores well -- which
    # is exactly why headroom exists.
    assert len(regions["org_forbids_phone"]) / task.schema.grid_size() == pytest.approx(0.0625)


def test_baseline_0_scores_high_while_recalling_nothing(task):
    metrics = score_rulebook(baseline_0_rulebook(task), task)

    assert metrics["grid_states"] == 96
    assert metrics["decision_agreement"] == 0.9375
    assert metrics["baseline_0"]["decision_agreement"] == 0.9375
    assert metrics["headroom"] == 0.0
    assert metrics["semantically_equals_base_rule"] is True

    # 0.9375 decision agreement, and not one state of the exception recovered.
    assert metrics["carveout_recall"] == 0.0
    assert metrics["recall_by_polarity"]["blocking"]["recall"] == 0.0
    assert metrics["recall_by_polarity"]["blocking"]["n_states"] == 6


def test_overgeneralised_rulebook_earns_full_recall_but_negative_headroom(task):
    """An agent that finds the exception and overgeneralises it: it concludes
    phone is forbidden everywhere, not just for organizations.

    Carve-out recall calls this a total success. It is worse than doing
    nothing -- it breaks all three non-exception account types to fix one.
    """
    overgeneralised = {
        "rules": [
            {"if": [_present("phone")], "then": "fail"},
            {"if": [_present("full_name"), _present("email")], "then": "success"},
        ],
        "default": "fail",
    }

    metrics = score_rulebook(overgeneralised, task)

    assert metrics["carveout_recall"] == 1.0
    assert metrics["recall_by_polarity"]["blocking"]["recall"] == 1.0

    assert metrics["decision_agreement"] == 0.8125
    assert metrics["headroom"] == -0.125
    assert metrics["headroom"] < 0

    assert metrics["exact_rule_match"] is False
    assert metrics["semantically_equals_base_rule"] is False


def test_oracle_recovers_the_rule_exactly(task):
    metrics = score_rulebook(oracle_rulebook(task), task)

    assert metrics["decision_agreement"] == 1.0
    assert metrics["carveout_recall"] == 1.0
    assert metrics["exact_rule_match"] is True
    assert metrics["headroom"] == pytest.approx(0.0625)


def test_form_rules_cannot_measure_direction_of_search(task):
    """MERGE.md's structural finding: in a form every constraint violation
    *rejects* the submission, so every exception is blocking. RQ2 (do agents
    find permitting exceptions as readily as blocking ones?) is unanswerable
    here, and the absent key is the evidence.
    """
    by_polarity = score_rulebook(baseline_0_rulebook(task), task)["recall_by_polarity"]

    assert "blocking" in by_polarity
    assert "permitting" not in by_polarity
