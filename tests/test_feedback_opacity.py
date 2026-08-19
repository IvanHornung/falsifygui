import re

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
    # forbidden(_if) has no register-only-duplicate rung (unlike equals/
    # not_equals, see test_equals_ladder_has_one_documented_duplicate_rung
    # below), so all 10 remain textually distinct for this operator.
    messages = [graded_feedback_message(PHONE_FORBIDDEN, level) for level in range(10)]
    assert messages[-1] == "Error."
    assert len(set(messages)) == 10


def _fact_presence(messages: list[str], field: str, condition_keyword: str) -> dict[str, list[bool]]:
    lowered = [m.lower() for m in messages]
    return {
        "FIELD": [field in m for m in lowered],
        "COND": [condition_keyword in m for m in lowered],
    }


def test_forbidden_ladder_facts_disappear_monotonically_and_never_reappear():
    messages = [graded_feedback_message(PHONE_FORBIDDEN, level) for level in range(10)]
    facts = _fact_presence(messages, "phone", "organization")
    for name, presence in facts.items():
        assert presence == sorted(presence, reverse=True), f"{name} reappeared after disappearing"
    # per the module docstring's fact matrix: both facts are gone by level 4,
    # and levels 4-9 disclose zero facts (register/vagueness only).
    assert not any(facts["FIELD"][4:])
    assert not any(facts["COND"][4:])


def test_forbidden_ladder_rule_and_action_words_present_only_at_documented_levels():
    messages = [graded_feedback_message(PHONE_FORBIDDEN, level).lower() for level in range(5)]
    # RULE ("forbidden") is disclosed only at level 0.
    assert "forbidden" in messages[0]
    assert all("forbidden" not in m for m in messages[1:])
    # ACTION ("remove") is disclosed at levels 0-1, dropped from level 2 on.
    assert "remove" in messages[0]
    assert "remove" in messages[1]
    assert all("remove" not in m for m in messages[2:])


def test_no_level_references_a_specific_agent_failure_strategy():
    # regression test: level 1 used to say "this is not a formatting issue,"
    # a hint about how agents tend to get it wrong rather than a fact about
    # the rule -- see module docstring. No level, in any operator family,
    # should mention formatting (or any other failure-strategy vocabulary).
    for operator, constraint in [
        ("forbidden_if", PHONE_FORBIDDEN),
        ("required", FieldConstraint(field="email", operator="required")),
        (
            "not_equals",
            FieldConstraint(
                field="country",
                operator="not_equals",
                value="US",
                condition={"field": "account_type", "equals": "organization"},
            ),
        ),
    ]:
        messages = [graded_feedback_message(constraint, level).lower() for level in range(10)]
        # \bformat\b, not a bare substring match -- "information" legitimately
        # contains "format" and must not trip this check.
        assert not any(re.search(r"\bformat", m) for m in messages), (
            f"{operator} ladder leaks failure-strategy hint"
        )


def test_equals_ladder_has_one_documented_duplicate_rung_then_drops_facts():
    constraint = FieldConstraint(
        field="country",
        operator="not_equals",
        value="US",
        condition={"field": "account_type", "equals": "organization"},
    )
    messages = [graded_feedback_message(constraint, level) for level in range(5)]
    # levels 0-1 are an intentional register-only restatement (this family
    # has only 3 facts: FIELD, COND, ACTION -- no RULE word), documented in
    # the module docstring rather than silently collapsing.
    assert messages[0] == messages[1]
    facts = _fact_presence(messages, "country", "organization")
    assert not any(facts["FIELD"][4:])
    assert not any(facts["COND"][4:])
    # ACTION ("resubmit") disclosed only at the two duplicate rungs.
    lowered = [m.lower() for m in messages]
    assert "resubmit" in lowered[0]
    assert "resubmit" in lowered[1]
    assert all("resubmit" not in m for m in lowered[2:])


def test_level_four_and_five_transition_is_zero_fact_on_both_sides():
    # the level 4 -> 5 (specific -> generic_tail) transition must not be a
    # bigger information drop than any other adjacent pair: level 4 must
    # already disclose zero facts, matching the fully-generic tail.
    for field_word, constraint in (
        ("phone", PHONE_FORBIDDEN),
        ("email", FieldConstraint(field="email", operator="required")),
    ):
        level_4 = graded_feedback_message(constraint, 4).lower()
        level_5 = graded_feedback_message(constraint, 5).lower()
        assert field_word not in level_4
        assert field_word not in level_5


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


def test_environment_specific_generic_tails_do_not_leak_the_field_name():
    # regression test: vehicle_form's GRADED_GENERIC_TAIL[0] (opacity level
    # 5) used to say "...supplied plate information", leaking the target
    # field name back in one level after graded_feedback_message's own
    # level 4 had already dropped to zero facts -- making level 5 *less*
    # opaque than level 4 in the one sense that matters. The default-tail
    # test above (test_level_four_and_five_transition_is_zero_fact_on_both_sides)
    # didn't catch this because it never exercised any environment's actual
    # override -- this test does, for every environment that defines one.
    from falsifygui.environments.billing_form.app import GRADED_GENERIC_TAIL as billing_tail
    from falsifygui.environments.vehicle_form.app import GRADED_GENERIC_TAIL as vehicle_tail

    for env_name, tail, field, field_words in [
        ("billing_form", billing_tail, "shipping_address", ["shipping", "address"]),
        ("vehicle_form", vehicle_tail, "license_plate_number", ["license", "plate"]),
    ]:
        constraint = FieldConstraint(
            field=field,
            operator="forbidden_if",
            condition={"field": "discriminator", "equals": "value"},
        )
        for level in range(5, 10):
            message = graded_feedback_message(constraint, level, generic_tail=tail).lower()
            for word in field_words:
                assert word not in message, (
                    f"{env_name} opacity {level} leaks field-identifying word {word!r}: {message!r}"
                )
