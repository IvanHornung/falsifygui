"""The counterfactual billing task set is the within-environment control.

A between-environment comparison confounds rule plausibility with field type,
form layout and vocabulary. This task set flips ONLY the rule's semantic
direction, so anything it changes is attributable to plausibility. These tests
guard the two properties that make it a valid control: that it really is a
minimal pair with the original, and that loading one set never serves the
other's tasks (the loader caches globally, and a leak here would silently
grade one condition against the other's rule).
"""

import os
from pathlib import Path

import pytest
import yaml

ORIGINAL = Path("configs/billing_form_tasks.yaml")
COUNTERFACTUAL = Path("configs/billing_form_tasks_counterfactual.yaml")
SHIPPING = ("shipping_address", "shipping_city", "shipping_postal_code")


def _tasks(path):
    return {t["task_id"]: t for t in yaml.safe_load(path.read_text())["tasks"]}


def _shipping_ops(task):
    return {
        (c["operator"], c["condition"]["equals"])
        for c in task["constraints"]
        if c["field"] in SHIPPING and c.get("condition")
    }


def test_rule_direction_is_actually_inverted():
    orig = _shipping_ops(_tasks(ORIGINAL)["checkout_physical_001"])
    cf = _shipping_ops(_tasks(COUNTERFACTUAL)["checkout_physical_001"])
    assert ("required_if", "physical_delivery") in orig
    assert ("forbidden_if", "digital_download") in orig
    # counterfactual: physical delivery is the case that must be blank
    assert ("forbidden_if", "physical_delivery") in cf
    assert ("required_if", "digital_download") in cf


def test_is_a_minimal_pair_on_everything_except_the_rule():
    orig, cf = _tasks(ORIGINAL), _tasks(COUNTERFACTUAL)
    shared = set(orig) & set(cf)
    assert len(shared) >= 4, "should reuse the original task ids"
    for tid in shared:
        # the form the agent sees must be identical -- same instruction text and
        # same prefilled values -- or the contrast is not attributable to the rule
        assert orig[tid]["instruction"] == cf[tid]["instruction"], tid
        assert orig[tid]["prefilled"] == cf[tid]["prefilled"], tid
        assert orig[tid]["delivery_method"] == cf[tid]["delivery_method"], tid


def test_curriculum_shape_matches_the_original_three_normal_two_exception():
    cf = _tasks(COUNTERFACTUAL)
    assert sum(not t["is_exception"] for t in cf.values()) == 3
    assert sum(t["is_exception"] for t in cf.values()) == 2
    # and the exceptions must be the shipping-forbidden case
    for t in cf.values():
        if t["is_exception"]:
            assert t["delivery_method"] == "physical_delivery"


def test_task_set_override_does_not_leak_between_sets(monkeypatch):
    import falsifygui.environments.billing_form.task as mod

    monkeypatch.setenv("FALSIFYGUI_BILLING_FORM_TASKS", str(COUNTERFACTUAL))
    assert mod.get_task_instances()["checkout_physical_001"].is_exception is True
    monkeypatch.delenv("FALSIFYGUI_BILLING_FORM_TASKS")
    assert mod.get_task_instances()["checkout_physical_001"].is_exception is False
