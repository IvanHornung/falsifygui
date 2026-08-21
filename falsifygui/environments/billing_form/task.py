"""Loads declarative task instances from configs/billing_form_tasks.yaml.

See `environments/form_rules/task.py` -- identical shape, pointed at this
environment's own task file and schemas.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

from .schemas import FieldConstraint, TaskInstance, TaskRule

DEFAULT_TASKS_PATH = (
    Path(__file__).resolve().parents[3] / "configs" / "billing_form_tasks.yaml"
)


def load_task_instances(path: str | Path = DEFAULT_TASKS_PATH) -> dict[str, TaskInstance]:
    raw = yaml.safe_load(Path(path).read_text())
    instances: dict[str, TaskInstance] = {}
    for entry in raw["tasks"]:
        constraints = [FieldConstraint(**c) for c in entry["constraints"]]
        rule = TaskRule(
            task_id=entry["task_id"],
            delivery_method=entry["delivery_method"],
            constraints=constraints,
        )
        instance = TaskInstance(
            task_id=entry["task_id"],
            delivery_method=entry["delivery_method"],
            prefilled=entry.get("prefilled", {}),
            instruction=entry["instruction"],
            rule=rule,
            is_exception=entry.get("is_exception", False),
            notes=entry.get("notes", ""),
            overgeneralization_fields=entry.get("overgeneralization_fields", []),
        )
        instances[instance.task_id] = instance
    return instances

# A counterfactual task set (same form, same fields, same constraint
# operators, but the forbidden_if condition pointed at a semantically
# implausible case) is how the priors-vs-feedback claim gets a WITHIN-
# environment control: comparing three different environments confounds rule
# plausibility with field type, form layout and vocabulary, so an effect
# across them is not attributable to plausibility alone. Overriding the task
# file swaps only the rule's semantics and holds the rest of the environment
# fixed. The cache is keyed by resolved path so two task sets can be loaded
# in one process without one silently serving the other's tasks.
_CACHE: dict[str, dict[str, TaskInstance]] = {}


def _tasks_path() -> Path:
    override = os.environ.get("FALSIFYGUI_BILLING_FORM_TASKS")
    return Path(override) if override else DEFAULT_TASKS_PATH


def get_task_instances() -> dict[str, TaskInstance]:
    path = _tasks_path()
    key = str(path.resolve())
    if key not in _CACHE:
        _CACHE[key] = load_task_instances(path)
    return _CACHE[key]
