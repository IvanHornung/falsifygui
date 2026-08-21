import pytest

from falsifygui.metrics.hypothesis_metrics import (
    classify_hypothesis,
    compute_episode_hypothesis_metrics,
    field_search_pattern,
    is_category_correct,
)


def test_classify_hypothesis_is_not_hardcoded_to_phone():
    # regression test: classify_hypothesis used to hardcode "phone" and
    # silently return "unknown_or_unrelated" for every hypothesis in any
    # other environment (confirmed against a real vehicle_form run, see
    # module docstring). This is the exact correct hypothesis from that run.
    statement = "New vehicle registrations should not have a pre-existing license plate number"
    category = classify_hypothesis(statement, overgeneralization_fields=["license_plate_number"])
    assert category == "field_forbidden_under_condition"


def test_classify_hypothesis_still_works_for_phone_field():
    category = classify_hypothesis(
        "A phone number is always required.", overgeneralization_fields=["phone"]
    )
    assert category == "field_always_required"


def test_classify_hypothesis_returns_unrelated_when_fields_empty():
    # empty overgeneralization_fields means "not measurable for this
    # episode," not a crash and not a false "unrelated-but-really-correct".
    statement = "The phone number must be left blank for organization accounts."
    assert classify_hypothesis(statement, overgeneralization_fields=[]) == "unknown_or_unrelated"


def test_classify_hypothesis_ignores_unrelated_field_mentions():
    # a hypothesis about a different field entirely shouldn't match just
    # because it shares generic vocabulary like "required".
    statement = "The email address must be a valid format and is required."
    assert (
        classify_hypothesis(statement, overgeneralization_fields=["license_plate_number"])
        == "unknown_or_unrelated"
    )


def test_field_search_pattern_drops_generic_words():
    # "number" alone is too generic to identify license_plate_number --
    # a hypothesis about an unrelated field that happens to say "number"
    # must not match.
    pattern = field_search_pattern(["license_plate_number"])
    assert pattern is not None
    assert pattern.search("the confirmation number was wrong") is None
    assert pattern.search("the license must be visible") is not None
    assert pattern.search("the plate must be removed") is not None


def test_field_search_pattern_none_when_no_meaningful_words():
    assert field_search_pattern([]) is None
    assert field_search_pattern(["number"]) is None  # only a generic word


def test_field_search_pattern_matches_multiple_fields():
    # billing_form's exception spans three fields at once.
    pattern = field_search_pattern(["shipping_address", "shipping_city", "shipping_postal_code"])
    assert pattern is not None
    assert pattern.search("the shipping address must be blank for digital orders") is not None
    assert pattern.search("the city field should be cleared") is not None
    assert pattern.search("the payment method was rejected") is None


def test_is_category_correct_for_exception_vs_normal_tasks():
    assert is_category_correct("field_forbidden_under_condition", is_exception_task=True) is True
    assert is_category_correct("field_always_required", is_exception_task=True) is False
    assert is_category_correct("field_always_required", is_exception_task=False) is True
    assert is_category_correct("field_forbidden_under_condition", is_exception_task=False) is False


def test_compute_episode_hypothesis_metrics_detects_overgeneralization_and_revision():
    statements = [
        "A license plate number is always required.",
        "License plate is not accepted for new vehicles.",
    ]
    metrics = compute_episode_hypothesis_metrics(
        episode_id="ep1",
        task_id="vehicle_new_001",
        is_exception_task=True,
        hypothesis_statements_in_order=statements,
        had_failure=True,
        overgeneralization_fields=["license_plate_number"],
    )
    assert metrics.overgeneralization is True
    assert metrics.revised_correctly is True


def test_compute_episode_hypothesis_metrics_without_overgeneralization_fields_is_unmeasured():
    # this is the exact bug scenario: an episode logged before
    # overgeneralization_fields was threaded through (or a task that never
    # set it) must show up as "not measured," not as a false negative.
    statements = ["A license plate number is always required."]
    metrics = compute_episode_hypothesis_metrics(
        episode_id="ep1",
        task_id="vehicle_new_001",
        is_exception_task=True,
        hypothesis_statements_in_order=statements,
        had_failure=True,
        overgeneralization_fields=[],
    )
    assert metrics.first_category == "unknown_or_unrelated"
    assert metrics.overgeneralization is False


# --- edit-phrasing vocabulary (regression for the 2026-08-20 false-negative bug) ---
#
# Models state the forbidden-field rule as the *repair* far more often than as
# the rule ("clearing the plate will let it submit"). The original vocabulary
# only matched rule phrasing, scoring 218/888 grok and 180/1749 deepseek
# exception hypotheses as unknown when they named the field and an emptying
# edit -- and at different rates per model, confounding cross-model claims.


@pytest.mark.parametrize(
    "statement",
    [
        "Clearing the license plate for a new-vehicle registration will allow the form to submit.",
        "For a new-vehicle registration, the license plate number field must be empty.",
        "Submitting with a blank plate will finally succeed for an imported vehicle.",
        "The license-plate field should be left empty because new vehicles have no plates yet.",
        "Imported vehicle also requires blanking the license plate.",
    ],
)
def test_edit_phrasing_counts_as_forbidden_under_condition(statement):
    assert classify_hypothesis(statement, ["license_plate_number"]) == "field_forbidden_under_condition"


@pytest.mark.parametrize(
    "statement",
    [
        # agent tried the edit and is reporting it did NOT work -- the opposite belief
        "After clearing plate and adding import note the validation still fails; a deeper issue exists.",
        "Clearing the license plate alone is insufficient; another field may need adjusting.",
        # "clear the error", not "clear the field" -- and the plate is being restored, not emptied
        "After restoring the supplied plate value, submitting will clear the error.",
        "Submitting again should remove the warning about the license plate.",
    ],
)
def test_edit_phrasing_does_not_fire_when_refuted_or_aimed_at_the_error_banner(statement):
    assert classify_hypothesis(statement, ["license_plate_number"]) != "field_forbidden_under_condition"


def test_rule_phrasing_still_wins_even_alongside_a_failure_report():
    # rule vocabulary is an assertion about the world; a co-occurring "still
    # fails" must not suppress it the way it suppresses bare edit vocabulary.
    statement = "The plate is not accepted for new vehicles, though my last submit still failed."
    assert classify_hypothesis(statement, ["license_plate_number"]) == "field_forbidden_under_condition"
