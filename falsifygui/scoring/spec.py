"""A task's rule structure, independent of how the task is loaded or served.

`grid_scorer` previously imported `TaskInstance` from a loader that imported the
checkout repo's `environment.TransactionRule`. That chain made the scorer
un-portable for no real reason: scoring only ever needs the field schema, the
base rule, and the carve-outs.

`RuleSpec` is that minimum. `TaskInstance` is kept as a Protocol so the checkout
benchmark's richer task object still satisfies it structurally, without either
repo importing the other.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from .fields import FieldSchema

Polarity = Literal["blocking", "permitting"]


@dataclass(frozen=True)
class CarveOut:
    """A named exception to the base rule.

    `polarity` is the load-bearing field: a *blocking* carve-out rejects an
    input the base rule accepts, a *permitting* one accepts an input the base
    rule rejects. Recall is reported split by it.
    """

    name: str
    polarity: Polarity
    rules: list[dict[str, Any]]
    prior: str = "neutral"


@runtime_checkable
class TaskInstance(Protocol):
    schema: FieldSchema
    base_rule: dict[str, Any]
    carveouts: Sequence[CarveOut]

    def ground_truth_rulebook(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class RuleSpec:
    """Concrete minimal implementation, for environments with no task object of
    their own -- e.g. building a spec straight from a form's constraints."""

    schema: FieldSchema
    base_rule: dict[str, Any]
    carveouts: tuple[CarveOut, ...] = field(default_factory=tuple)

    def ground_truth_rulebook(self) -> dict[str, Any]:
        rules: list[dict[str, Any]] = []
        for carveout in self.carveouts:
            rules.extend(carveout.rules)
        rules.extend(self.base_rule["rules"])
        return {"rules": rules, "default": self.base_rule.get("default", "fail")}
