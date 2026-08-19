"""Loads declarative task instances from configs/billing_form_tasks.yaml.

See `environments/form_rules/task.py` -- identical shape, pointed at this
environment's own task file and schemas.
"""

from __future__ import annotations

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


_CACHE: dict[str, TaskInstance] | None = None


def get_task_instances() -> dict[str, TaskInstance]:
    global _CACHE
    if _CACHE is None:
        _CACHE = load_task_instances()
    return _CACHE
