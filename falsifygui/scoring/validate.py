"""Structural checks on a task's carve-out regions.

The confound these exist to catch: on the original checkout carve-out task the
blocking region covered 40 states and the permitting region 5 -- an 8x size
difference -- so any recall gap between them measured rarity as much as
direction of search. Region sizes are a *consequence* of the task's rules, not
a declared number, so the only reliable guard is computing them from the grid
and failing loudly when a polarity pair is unbalanced.

Environment-agnostic: works on anything satisfying `spec.TaskInstance`.
"""

from __future__ import annotations

from dataclasses import dataclass

from .grid_scorer import carveout_regions
from .spec import TaskInstance


@dataclass(frozen=True)
class RegionBalanceReport:
    sizes: dict[str, int]                 # region size per carve-out
    polarity_states: dict[str, int]       # total states per polarity
    unattributed: int                     # divergent states no carve-out claims
    ratio: float | None                   # larger-polarity / smaller, None if one-sided
    balanced: bool

    def describe(self) -> str:
        parts = [f"{name}: {size}" for name, size in sorted(self.sizes.items())]
        by_polarity = ", ".join(f"{p}={n}" for p, n in sorted(self.polarity_states.items()))
        ratio = "one-sided" if self.ratio is None else f"{self.ratio:.2f}:1"
        return f"regions [{', '.join(parts)}]; polarity totals [{by_polarity}]; ratio {ratio}"


def check_region_balance(task: TaskInstance, tolerance: float = 1.25) -> RegionBalanceReport:
    """Compute per-polarity region sizes; `balanced` requires both polarities
    present, every divergent state attributed, and the size ratio within
    `tolerance` (1.25 allows small grid-granularity slack, not an 8x skew)."""
    regions = carveout_regions(task)
    unattributed = len(regions.pop("_unattributed", ()))
    polarity_of = {c.name: c.polarity for c in task.carveouts}

    sizes = {name: len(states) for name, states in regions.items()}
    polarity_states: dict[str, int] = {}
    for name, size in sizes.items():
        polarity_states[polarity_of[name]] = polarity_states.get(polarity_of[name], 0) + size

    blocking = polarity_states.get("blocking", 0)
    permitting = polarity_states.get("permitting", 0)
    if blocking and permitting:
        ratio = max(blocking, permitting) / min(blocking, permitting)
    else:
        ratio = None

    balanced = ratio is not None and ratio <= tolerance and unattributed == 0
    return RegionBalanceReport(
        sizes=sizes,
        polarity_states=polarity_states,
        unattributed=unattributed,
        ratio=ratio,
        balanced=balanced,
    )


def assert_region_balance(task: TaskInstance, tolerance: float = 1.25) -> None:
    """The hard-error form, for task-validation suites and CI."""
    report = check_region_balance(task, tolerance)
    if not report.balanced:
        raise ValueError(f"carve-out regions are not polarity-balanced: {report.describe()}")
