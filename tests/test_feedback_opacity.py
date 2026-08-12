from falsifygui.environments.form_rules.feedback import (
    MAX_OPACITY,
    MIN_OPACITY,
    graded_feedback_message,
)
from falsifygui.environments.form_rules.rules import first_violated_constraint
from falsifygui.environments.form_rules.schemas import FieldConstraint

PHONE_FORBIDDEN = FieldConstraint(
    field="phone",
    operator="forbidden_if",
    condition={"field": "account_type", "equals": "organization"},
)


def test_all_ten_levels_are_distinct():
    messages = [graded_feedback_message(PHONE_FORBIDDEN, level) for level in range(10)]
    assert messages[-1] == "Error."
    assert len(set(messages)) == 10


def test_most_opaque_level_names_no_field():
    message = graded_feedback_message(PHONE_FORBIDDEN, MAX_OPACITY)
    assert "phone" not in message.lower()


def test_most_explicit_level_names_field_and_condition_and_fix():
    message = graded_feedback_message(PHONE_FORBIDDEN, MIN_OPACITY).lower()
    assert "phone" in message
    assert "organization" in message
    assert "remove" in message


def test_opacity_out_of_range_is_clamped_not_raised():
    assert graded_feedback_message(PHONE_FORBIDDEN, -5) == graded_feedback_message(PHONE_FORBIDDEN, 0)
    assert graded_feedback_message(PHONE_FORBIDDEN, 99) == graded_feedback_message(PHONE_FORBIDDEN, 9)


def test_required_operator_uses_required_vocabulary_not_forbidden():
    required = FieldConstraint(field="email", operator="required")
    message = graded_feedback_message(required, 0).lower()
    assert "required" in message or "provide" in message
    assert "forbidden" not in message


def test_first_violated_constraint_returns_the_first_offending_field_in_order():
    constraints = [
        FieldConstraint(field="full_name", operator="required"),
        FieldConstraint(field="phone", operator="forbidden"),
    ]
    data = {"full_name": "Maya Chen", "phone": "+15550102384"}
    result = first_violated_constraint(constraints, data)
    assert result is not None
    assert result.field == "phone"


def test_first_violated_constraint_is_none_when_nothing_violated():
    constraints = [FieldConstraint(field="phone", operator="forbidden")]
    assert first_violated_constraint(constraints, {"phone": ""}) is None
