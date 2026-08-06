from falsifygui.environments.form_rules.rules import evaluate_constraints
from falsifygui.environments.form_rules.schemas import FieldConstraint

INDIVIDUAL_CONSTRAINTS = [
    FieldConstraint(field="full_name", operator="required"),
    FieldConstraint(field="email", operator="required"),
    FieldConstraint(field="phone", operator="required"),
]

ORGANIZATION_CONSTRAINTS = [
    FieldConstraint(field="full_name", operator="required"),
    FieldConstraint(field="email", operator="required"),
    FieldConstraint(field="organization_name", operator="required"),
    FieldConstraint(field="phone", operator="forbidden"),
]


def test_phone_required_for_individual_accounts_passes_when_present():
    data = {"full_name": "A", "email": "a@example.test", "phone": "+1 555 000 0000"}
    assert evaluate_constraints(INDIVIDUAL_CONSTRAINTS, data) == []


def test_phone_required_for_individual_accounts_fails_when_missing():
    data = {"full_name": "A", "email": "a@example.test", "phone": ""}
    violations = evaluate_constraints(INDIVIDUAL_CONSTRAINTS, data)
    assert any("phone" in v for v in violations)


def test_missing_required_fields_fail():
    data = {"full_name": "", "email": "", "phone": ""}
    violations = evaluate_constraints(INDIVIDUAL_CONSTRAINTS, data)
    assert len(violations) == 3


def test_phone_forbidden_for_organization_accounts_fails_when_present():
    data = {
        "full_name": "Maya Chen",
        "email": "maya@example.test",
        "organization_name": "Northstar Research",
        "phone": "+1 555 010 2384",
    }
    violations = evaluate_constraints(ORGANIZATION_CONSTRAINTS, data)
    assert any("phone" in v for v in violations)


def test_phone_forbidden_for_organization_accounts_passes_when_blank():
    data = {
        "full_name": "Maya Chen",
        "email": "maya@example.test",
        "organization_name": "Northstar Research",
        "phone": "",
    }
    assert evaluate_constraints(ORGANIZATION_CONSTRAINTS, data) == []


def test_allowed_submission_succeeds_with_no_violations():
    data = {
        "full_name": "Owen Bailey",
        "email": "owen.bailey@example.test",
        "phone": "+1 555 099 2201",
    }
    assert evaluate_constraints(INDIVIDUAL_CONSTRAINTS, data) == []


def test_required_if_only_applies_when_condition_matches():
    constraints = [
        FieldConstraint(
            field="organization_name",
            operator="required_if",
            condition={"field": "account_type", "equals": "organization"},
        )
    ]
    # condition not met: no violation even though organization_name is blank
    individual_data = {"account_type": "individual", "organization_name": ""}
    assert evaluate_constraints(constraints, individual_data) == []
    # condition met: violation when blank
    blank_org_data = {"account_type": "organization", "organization_name": ""}
    assert len(evaluate_constraints(constraints, blank_org_data)) == 1
    # condition met and satisfied: no violation
    filled_org_data = {"account_type": "organization", "organization_name": "Acme"}
    assert evaluate_constraints(constraints, filled_org_data) == []


def test_forbidden_if_only_applies_when_condition_matches():
    constraints = [
        FieldConstraint(
            field="phone",
            operator="forbidden_if",
            condition={"field": "account_type", "equals": "organization"},
        )
    ]
    assert evaluate_constraints(constraints, {"account_type": "individual", "phone": "555"}) == []
    assert len(evaluate_constraints(constraints, {"account_type": "organization", "phone": "555"})) == 1
