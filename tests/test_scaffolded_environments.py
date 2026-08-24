"""Guards for the generated task-family environments.

These environments were scaffolded from billing_form (scripts/scaffold_environment.py)
because copying ~670 lines by hand is how a field name ends up mismatched
between the Form parameters, the `posted` dict and the template. That mismatch
does not raise: the field simply never reaches `data_for_rules`, so its
constraint can never be violated or satisfied, and the result looks exactly
like an agent failing to work out a rule. Every property below exists because
its violation would be invisible in the data.
"""

import re
from pathlib import Path

import pytest
import yaml

from falsifygui.environments.form_rules.rules import evaluate_constraints

ENVS = ["travel_form", "claim_form", "appointment_form"]
SRC = Path("falsifygui/environments")


def _app(env):
    return (SRC / env / "app.py").read_text()


@pytest.mark.parametrize("env", ENVS)
def test_form_params_posted_dict_and_template_all_agree(env):
    app = _app(env)
    params = set(re.findall(r"^\s+(\w+): str = Form", app, re.M))
    posted = set(re.findall(r'"(\w+)":', re.search(r"posted = \{(.*?)\n    \}", app, re.S).group(1)))
    template = set(re.findall(r'name="(\w+)"', (SRC / env / "templates" / "form.html").read_text()))
    assert params == posted, f"{env}: Form params vs posted dict differ: {params ^ posted}"
    assert params == template, f"{env}: Form params vs template differ: {params ^ template}"


@pytest.mark.parametrize("env", ENVS)
def test_discriminator_is_injected_into_rule_evaluation(env):
    # without this the *_if constraints can never fire and every exception
    # task silently becomes a normal one
    assert re.search(r'data_for_rules = \{\*\*posted, "(\w+)": task\.\w+\}', _app(env)), (
        f"{env}: discriminator not injected into data_for_rules"
    )


@pytest.mark.parametrize("env", ENVS)
def test_each_environment_has_its_own_task_file_override(env):
    # the arms are selected by env var; a shared or missing override would make
    # one arm silently serve the other's tasks
    assert f"FALSIFYGUI_{env.upper()}_TASKS" in (SRC / env / "task.py").read_text()


@pytest.mark.parametrize("env", ENVS)
@pytest.mark.parametrize("variant", ["1rule", "2rule", "2rule_v2"])
def test_curriculum_shape_is_three_normal_two_exception(env, variant):
    path = Path(f"configs/{env}_tasks_{variant}.yaml")
    if not path.exists():
        pytest.skip(f"{env} has no {variant} variant (v2 was a travel/claim-only correction)")
    tasks = yaml.safe_load(path.read_text())["tasks"]
    assert sum(not t["is_exception"] for t in tasks) == 3
    assert sum(t["is_exception"] for t in tasks) == 2


@pytest.mark.parametrize("env", ENVS)
@pytest.mark.parametrize("variant", ["1rule", "2rule", "2rule_v2"])
def test_exceptions_fail_as_supplied_and_are_solvable_by_blanking(env, variant):
    """The two properties that make an exception task an exception task.

    It must FAIL on the instruction's own values (or there is nothing to
    discover) and SUCCEED once the forbidden fields are blanked (or a zero
    means the task was impossible, not that the agent could not see progress).
    """
    from falsifygui.environments.form_rules.schemas import FieldConstraint

    path = Path(f"configs/{env}_tasks_{variant}.yaml")
    if not path.exists():
        pytest.skip(f"{env} has no {variant} variant")
    tasks = yaml.safe_load(path.read_text())["tasks"]
    disc = {"travel_form": "trip_type", "claim_form": "claim_type",
            "appointment_form": "visit_mode"}[env]
    for t in tasks:
        if not t["is_exception"]:
            continue
        cons = [FieldConstraint(**c) for c in t["constraints"]]
        as_given = {**t["prefilled"], disc: t[disc]}
        assert evaluate_constraints(cons, as_given), f"{env}/{variant}:{t['task_id']} already passes"
        repaired = dict(as_given, **{f: "" for f in t["overgeneralization_fields"]})
        assert not evaluate_constraints(cons, repaired), (
            f"{env}/{variant}:{t['task_id']} still fails after blanking "
            f"{t['overgeneralization_fields']} -- the task would be unsolvable"
        )


@pytest.mark.parametrize("env", ENVS)
def test_one_rule_variant_really_has_one_fewer_rule(env):
    one = yaml.safe_load(Path(f"configs/{env}_tasks_1rule.yaml").read_text())["tasks"]
    two = yaml.safe_load(Path(f"configs/{env}_tasks_2rule.yaml").read_text())["tasks"]
    e1 = [t for t in one if t["is_exception"]][0]
    e2 = [t for t in two if t["is_exception"]][0]
    assert len(e1["overgeneralization_fields"]) == 1
    assert len(e2["overgeneralization_fields"]) == 2
    # and the form must be IDENTICAL between arms, or the contrast is confounded
    assert e1["prefilled"] == e2["prefilled"]
    assert e1["instruction"] == e2["instruction"]


@pytest.mark.parametrize("env", ENVS)
def test_v2_changes_only_rule_bs_field(env):
    if not Path(f"configs/{env}_tasks_2rule_v2.yaml").exists():
        pytest.skip(f"{env} has no v2 correction")
    """v2 is a controlled correction: rule A, normal tasks and every prefilled
    value except notes must be byte-identical to v1's 2rule file, or a
    difference in v2's outcome could be attributed to something other than
    rule B's placement."""
    v1 = yaml.safe_load(Path(f"configs/{env}_tasks_2rule.yaml").read_text())["tasks"]
    v2 = yaml.safe_load(Path(f"configs/{env}_tasks_2rule_v2.yaml").read_text())["tasks"]
    by_id_v1 = {t["task_id"]: t for t in v1}
    for t2 in v2:
        t1 = by_id_v1[t2["task_id"]]
        for field, value in t1["prefilled"].items():
            if field == "notes":
                continue
            assert t2["prefilled"].get(field) == value, (
                f"{env}:{t2['task_id']} field '{field}' changed between v1 and v2"
            )


# --- v3 minimal pair: the "(optional)" marker is the whole manipulation ------

def test_v3_templates_differ_only_in_the_optional_marker():
    """The two appointment_form templates must be byte-identical except for
    rule B's label. If anything else differs, a v3 result could be attributed
    to that instead of to the marker, and the causal claim collapses."""
    base = Path("falsifygui/environments/appointment_form/templates")
    a = (base / "form.html").read_text().splitlines()
    b = (base / "form_plain.html").read_text().splitlines()
    assert len(a) == len(b)
    diffs = [(x, y) for x, y in zip(a, b) if x != y]
    assert len(diffs) == 1, f"expected exactly 1 differing line, got {len(diffs)}: {diffs}"
    assert "(optional)" in diffs[0][0] and "(optional)" not in diffs[0][1]


def test_v3_rule_a_label_is_not_optional_marked():
    """Rule A must sit INSIDE the set the agent's completeness check quantifies
    over, or the contrast between the two rules is lost."""
    html = Path("falsifygui/environments/appointment_form/templates/form.html").read_text()
    m = re.search(r'<label for="clinic_room_preference">([^<]+)</label>', html)
    assert m and "optional" not in m.group(1).lower()
