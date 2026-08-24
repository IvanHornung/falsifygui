"""Every task in every billing task file must be solvable.

The two-concept arm adds "payment_method must be blank for store_pickup"
alongside the base file's unconditional "payment_method is required". Those two
are jointly unsatisfiable for a pickup order -- every possible value violates
one of them -- so the exception task would have been impossible rather than
hard, and a 0% result would have looked exactly like the predicted collapse.
Caught before running; this guards the whole family against a repeat.
"""

from pathlib import Path

import pytest
import yaml

from falsifygui.environments.billing_form.schemas import FieldConstraint
from falsifygui.environments.form_rules.rules import evaluate_constraints

TASK_FILES = sorted(Path("configs").glob("billing_form_tasks*.yaml"))
VEHICLE_FILES = sorted(Path("configs").glob("vehicle_form_tasks*.yaml"))
TRAVEL_FILES = sorted(Path("configs").glob("travel_form_tasks*.yaml"))
BASE = {"full_name": "X", "email": "x@y.z", "shipping_address": "", "shipping_city": "",
        "shipping_postal_code": "", "payment_method": "", "notes": ""}


def _candidate_solutions(delivery_method):
    """Field assignments a competent agent could plausibly submit."""
    for ship in ("", "A"):
        for pay in ("", "credit_card"):
            for note in ("", "n"):
                d = dict(BASE, delivery_method=delivery_method, payment_method=pay, notes=note)
                if ship:
                    d.update(shipping_address="A", shipping_city="B", shipping_postal_code="C")
                yield d


@pytest.mark.parametrize("path", TASK_FILES, ids=lambda p: p.name)
def test_every_task_has_at_least_one_satisfying_assignment(path):
    tasks = yaml.safe_load(path.read_text())["tasks"]
    assert tasks, f"{path} has no tasks"
    for t in tasks:
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        solvable = any(
            not evaluate_constraints(cons, d) for d in _candidate_solutions(t["delivery_method"])
        )
        assert solvable, (
            f"{path.name}:{t['task_id']} is UNSATISFIABLE -- no assignment of "
            "blank/filled shipping, payment and notes clears every constraint. "
            "A 0% result here would be indistinguishable from a real collapse."
        )


@pytest.mark.parametrize("path", TASK_FILES, ids=lambda p: p.name)
def test_exception_tasks_actually_fail_on_the_supplied_data(path):
    # the curriculum only works if submitting the instruction's own values
    # fails on the exception tasks -- otherwise there is no exception to find
    tasks = yaml.safe_load(path.read_text())["tasks"]
    for t in tasks:
        if not t.get("is_exception"):
            continue
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        as_given = dict(BASE, **t.get("prefilled", {}), delivery_method=t["delivery_method"])
        assert evaluate_constraints(cons, as_given), (
            f"{path.name}:{t['task_id']} is marked is_exception but submitting the "
            "supplied values as-is already succeeds"
        )


# --- vehicle_form port of the rule-count manipulation ---------------------
#
# Same guard, different field set. The billing pair caught an unsatisfiable
# constraint set before it ran (payment_method required AND forbidden for the
# same order type), where a 0% result would have been indistinguishable from
# the predicted collapse. The vehicle port gets the same protection.

VEH_BASE = {"full_name": "X", "email": "x@y.z", "vin": "V", "vehicle_make_model": "M",
            "license_plate_number": "", "notes": ""}


def _vehicle_candidates(status):
    for plate in ("", "ABC123"):
        for note in ("", "n"):
            yield dict(VEH_BASE, vehicle_status=status, license_plate_number=plate, notes=note)


@pytest.mark.parametrize("path", VEHICLE_FILES, ids=lambda p: p.name)
def test_every_vehicle_task_is_satisfiable(path):
    for t in yaml.safe_load(path.read_text())["tasks"]:
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        assert any(not evaluate_constraints(cons, d) for d in _vehicle_candidates(t["vehicle_status"])), (
            f"{path.name}:{t['task_id']} is UNSATISFIABLE"
        )


@pytest.mark.parametrize("path", VEHICLE_FILES, ids=lambda p: p.name)
def test_vehicle_exceptions_fail_on_supplied_data(path):
    for t in yaml.safe_load(path.read_text())["tasks"]:
        if not t.get("is_exception"):
            continue
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        as_given = dict(VEH_BASE, **t.get("prefilled", {}), vehicle_status=t["vehicle_status"])
        assert evaluate_constraints(cons, as_given), (
            f"{path.name}:{t['task_id']} marked is_exception but the supplied values already pass"
        )


# --- travel_form sequential-discovery design -----------------------------
TRAVEL_BASE = {"passenger_name": "P", "email": "p@q.r", "origin": "A", "destination": "B",
               "departure_date": "2026-01-01", "return_date": "", "return_baggage_allowance": "",
               "notes": ""}


def _travel_candidates(trip_type):
    for ret in ("", "2026-01-08"):
        for bag in ("", "23 kg"):
            for note in ("", "n"):
                yield dict(TRAVEL_BASE, trip_type=trip_type, return_date=ret,
                           return_baggage_allowance=bag, notes=note)


@pytest.mark.parametrize("path", TRAVEL_FILES, ids=lambda p: p.name)
def test_every_travel_task_is_satisfiable(path):
    for t in yaml.safe_load(path.read_text())["tasks"]:
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        assert any(not evaluate_constraints(cons, d) for d in _travel_candidates(t["trip_type"])), (
            f"{path.name}:{t['task_id']} is UNSATISFIABLE"
        )


@pytest.mark.parametrize("path", TRAVEL_FILES, ids=lambda p: p.name)
def test_travel_exceptions_fail_on_supplied_data(path):
    for t in yaml.safe_load(path.read_text())["tasks"]:
        if not t.get("is_exception"):
            continue
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        as_given = dict(TRAVEL_BASE, **t.get("prefilled", {}), trip_type=t["trip_type"])
        assert evaluate_constraints(cons, as_given), (
            f"{path.name}:{t['task_id']} marked is_exception but supplied values already pass"
        )
