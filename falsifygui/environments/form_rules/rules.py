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


def evaluate_constraints(constraints: list[FieldConstraint], data: dict[str, str]) -> list[str]:
    """Return a list of human-readable descriptions of every violated constraint.

    `data` is the flat dict of submitted field values (including account_type).
    """
    violations: list[str] = []

    for constraint in constraints:
        field = constraint.field
        value = data.get(field, "")

        if constraint.operator == "required":
            if _is_blank(value):
                violations.append(f"{field} is required")

        elif constraint.operator == "forbidden":
            if not _is_blank(value):
                violations.append(f"{field} must be blank")

        elif constraint.operator == "equals":
            if value != constraint.value:
                violations.append(f"{field} must equal {constraint.value!r}")

        elif constraint.operator == "not_equals":
            if value == constraint.value:
                violations.append(f"{field} must not equal {constraint.value!r}")

        elif constraint.operator == "required_if":
            if _condition_met(constraint.condition, data) and _is_blank(value):
                violations.append(f"{field} is required under the current conditions")

        elif constraint.operator == "forbidden_if":
            if _condition_met(constraint.condition, data) and not _is_blank(value):
                violations.append(f"{field} must be blank under the current conditions")

    return violations
