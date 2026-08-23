"""Derive a scorable `RuleSpec` from the real FormRules task definitions.

This is the integration step MERGE.md calls "next": rather than hand-writing a
form-shaped spec, read `configs/tasks.yaml` through the environment's own
loader and compile its `FieldConstraint` lists into the rulebook DSL.

Two things make this an assertion about Ivan's environment rather than about
itself:

* the grid, the base rule and the carve-outs are all *derived* -- the account
  types come from the tasks, the axes come from the fields the constraints
  actually reference, and which tasks are exceptions comes from the `is_exception`
  annotation already in the YAML;
* `ground_truth_matches_evaluator` re-checks every state of that grid against
  `rules.evaluate_constraints`, so the compiled predicate is pinned to the same
  function the running app uses to accept or reject a submission.

Scope: the FormRules constraints in `configs/tasks.yaml` are all presence-based
(`required` / `forbidden`), so the grid models each field as present/absent.
`equals` and `not_equals` compare a field to a *value*, which a presence grid
cannot represent; a task using them raises `UnscorableConstraint` rather than
being silently mis-scored.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..fields import FieldSchema, State, parse_field
from ..rulebook import compile_rulebook
from ..spec import CarveOut, RuleSpec

if TYPE_CHECKING:  # avoid importing pydantic schemas at module import time
    from falsifygui.environments.form_rules.schemas import FieldConstraint, TaskInstance

# Any non-blank string works: the evaluator's `required`/`forbidden` operators
# only ask whether the value is blank (see rules._is_blank).
PRESENT_VALUE = "x"
ABSENT_VALUE = ""

PRESENCE_OPERATORS = frozenset({"required", "forbidden", "required_if", "forbidden_if"})


class UnscorableConstraint(ValueError):
    """A constraint the presence grid cannot represent without mis-scoring it."""


def _account_type_is(account_type: str) -> dict[str, Any]:
    return {"field": "account_type", "op": "==", "value": account_type}


def _satisfied(constraint: FieldConstraint) -> dict[str, Any]:
    """The condition under which `constraint` is *not* violated."""
    if constraint.operator not in PRESENCE_OPERATORS:
        raise UnscorableConstraint(
            f"{constraint.field}: operator {constraint.operator!r} compares a value, "
            "which a presence grid cannot represent"
        )
    # `required_if` / `forbidden_if` are only conditional on account_type, which
    # is already pinned per carve-out, so within that scope they behave as the
    # unconditional operators.
    wants_present = constraint.operator in ("required", "required_if")
    return {"field": constraint.field, "op": "==", "value": wants_present}


def _success_conjunction(constraints: list[FieldConstraint]) -> list[dict[str, Any]]:
    return [_satisfied(c) for c in constraints]


def constrained_fields(tasks: dict[str, TaskInstance]) -> tuple[str, ...]:
    """Every form field any task's constraints mention, in first-seen order."""
    seen: dict[str, None] = {}
    for task in tasks.values():
        for constraint in task.rule.constraints:
            seen.setdefault(constraint.field, None)
    return tuple(seen)


def account_types(tasks: dict[str, TaskInstance]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for task in tasks.values():
        seen.setdefault(task.account_type, None)
    return tuple(seen)


def constraints_by_account_type(
    tasks: dict[str, TaskInstance],
) -> dict[str, list[FieldConstraint]]:
    """One constraint list per account type.

    Each account type must map to exactly one rule. If two tasks ever share an
    account type with different constraints, the grid would have no single
    ground truth for that slice -- so that is an error, not a silent last-wins.
    """
    by_type: dict[str, list[FieldConstraint]] = {}
    owner: dict[str, str] = {}
    for task_id, task in sorted(tasks.items()):
        existing = by_type.get(task.account_type)
        if existing is not None and existing != task.rule.constraints:
            raise UnscorableConstraint(
                f"account_type {task.account_type!r} has conflicting constraints in "
                f"{owner[task.account_type]!r} and {task_id!r}"
            )
        by_type[task.account_type] = task.rule.constraints
        owner[task.account_type] = task_id
    return by_type


def build_schema(tasks: dict[str, TaskInstance], distractors: tuple[str, ...] = ()) -> FieldSchema:
    """account_type, plus one present/absent axis per constrained field.

    `distractors` adds further form fields no constraint references. They do not
    change any ratio, but probe near-miss analysis needs somewhere for an
    irrelevant variation to land, so a caller studying probe coverage can opt in.
    """
    fields = [
        parse_field(
            {"name": "account_type", "type": "categorical", "values": list(account_types(tasks))}
        )
    ]
    names = constrained_fields(tasks) + tuple(
        d for d in distractors if d not in constrained_fields(tasks)
    )
    fields.extend(parse_field({"name": name, "type": "boolean"}) for name in names)
    return FieldSchema(fields)


def apparent_rule(tasks: dict[str, TaskInstance]) -> dict[str, Any]:
    """The rule learnable from the non-exception tasks alone, generalised to
    every account type -- which is exactly the overgeneralisation under study.

    This is the zero-interaction answer, and the floor every episode is scored
    against.
    """
    normal = [t for t in sorted(tasks.values(), key=lambda t: t.task_id) if not t.is_exception]
    if not normal:
        raise UnscorableConstraint("no non-exception task to establish an apparent rule")
    reference = normal[0]
    for task in normal[1:]:
        if task.rule.constraints != reference.rule.constraints:
            raise UnscorableConstraint(
                "non-exception tasks disagree, so there is no single apparent rule: "
                f"{reference.task_id!r} vs {task.task_id!r}"
            )
    return {
        "rules": [{"if": _success_conjunction(reference.rule.constraints), "then": "success"}],
        "default": "fail",
    }


def build_carveouts(tasks: dict[str, TaskInstance]) -> tuple[CarveOut, ...]:
    """One carve-out per exception task, scoped to that task's account type.

    Within the scope the encoding is exact and order-dependent: succeed if every
    constraint holds, otherwise fail. The trailing catch-all is what stops the
    apparent rule from leaking back in for an account type that has its own.

    Polarity is `blocking` for every FormRules exception: a form only ever
    *rejects* a submission that violates a constraint. See MERGE.md -- this is
    why the form cannot answer RQ2.
    """
    carveouts = []
    for task in sorted(tasks.values(), key=lambda t: t.task_id):
        if not task.is_exception:
            continue
        scope = _account_type_is(task.account_type)
        carveouts.append(
            CarveOut(
                name=task.task_id,
                polarity="blocking",
                rules=[
                    {
                        "if": [scope, *_success_conjunction(task.rule.constraints)],
                        "then": "success",
                    },
                    {"if": [scope], "then": "fail"},
                ],
            )
        )
    return tuple(carveouts)


def build_rule_spec(
    tasks: dict[str, TaskInstance] | None = None, distractors: tuple[str, ...] = ()
) -> RuleSpec:
    """The FormRules task set as a scorable spec."""
    if tasks is None:
        from falsifygui.environments.form_rules.task import get_task_instances

        tasks = get_task_instances()
    # Raises if any account type has more than one rule: ground truth for that
    # slice of the grid would otherwise depend on carve-out ordering.
    constraints_by_account_type(tasks)
    return RuleSpec(
        schema=build_schema(tasks, distractors),
        base_rule=apparent_rule(tasks),
        carveouts=build_carveouts(tasks),
    )


def state_to_submission(state: State) -> dict[str, str]:
    """A grid state as the flat form-values dict the evaluator consumes."""
    data: dict[str, str] = {}
    for name, value in state.items():
        if isinstance(value, bool):
            data[name] = PRESENT_VALUE if value else ABSENT_VALUE
        else:
            data[name] = str(value)
    return data


def ground_truth_matches_evaluator(
    task: RuleSpec, tasks: dict[str, TaskInstance] | None = None
) -> list[State]:
    """States where the compiled ground truth disagrees with the live evaluator.

    Empty means the scorer's notion of "correct" is the running app's notion of
    "correct" everywhere on the grid. This is the check that makes the derived
    spec an assertion about the environment rather than about itself.
    """
    from falsifygui.environments.form_rules.rules import evaluate_constraints
    from falsifygui.environments.form_rules.task import get_task_instances

    if tasks is None:
        tasks = get_task_instances()
    by_type = constraints_by_account_type(tasks)
    truth = compile_rulebook(task.ground_truth_rulebook(), task.schema)

    disagreements: list[State] = []
    for state in task.schema.grid():
        data = state_to_submission(state)
        evaluator_accepts = not evaluate_constraints(by_type[state["account_type"]], data)
        if truth(state) != evaluator_accepts:
            disagreements.append(state)
    return disagreements
