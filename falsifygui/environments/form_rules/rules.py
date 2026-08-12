"""Generic evaluator for declarative FieldConstraint lists.

Kept independent of FastAPI/state so it can be unit tested in isolation and
reused by future exception families (see README "Adding a new exception
family").
"""

from __future__ import annotations

from typing import Any

from .schemas import FieldConstraint


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def _condition_met(condition: dict | None, data: dict[str, str]) -> bool:
    if not condition:
        return True
    field = condition.get("field", "")
    expected = condition.get("equals")
    return data.get(field, "") == expected


def _is_violated(constraint: FieldConstraint, data: dict[str, str]) -> bool:
    field = constraint.field
    value = data.get(field, "")

    if constraint.operator == "required":
        return _is_blank(value)
    if constraint.operator == "forbidden":
        return not _is_blank(value)
    if constraint.operator == "equals":
        return value != constraint.value
    if constraint.operator == "not_equals":
        return value == constraint.value
    if constraint.operator == "required_if":
        return _condition_met(constraint.condition, data) and _is_blank(value)
    if constraint.operator == "forbidden_if":
        return _condition_met(constraint.condition, data) and not _is_blank(value)
    return False


_VIOLATION_MESSAGES = {
    "required": lambda c: f"{c.field} is required",
    "forbidden": lambda c: f"{c.field} must be blank",
    "equals": lambda c: f"{c.field} must equal {c.value!r}",
    "not_equals": lambda c: f"{c.field} must not equal {c.value!r}",
    "required_if": lambda c: f"{c.field} is required under the current conditions",
    "forbidden_if": lambda c: f"{c.field} must be blank under the current conditions",
}


def evaluate_constraints(constraints: list[FieldConstraint], data: dict[str, str]) -> list[str]:
    """Return a list of human-readable descriptions of every violated constraint.

    `data` is the flat dict of submitted field values (including account_type).
    """
    return [_VIOLATION_MESSAGES[c.operator](c) for c in constraints if _is_violated(c, data)]


def first_violated_constraint(
    constraints: list[FieldConstraint], data: dict[str, str]
) -> FieldConstraint | None:
    """The first constraint (in declared order) violated by `data`, or None.

    Used by the graded-feedback-opacity mechanism (see `feedback.py`) to
    ground an error message in a specific field/operator without re-deriving
    it from the human-readable strings `evaluate_constraints` returns.
    """
    for constraint in constraints:
        if _is_violated(constraint, data):
            return constraint
    return None
