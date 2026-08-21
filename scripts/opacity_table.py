#!/usr/bin/env python3
"""Exception-task solve rate by opacity, per environment and model.

    python scripts/opacity_table.py            # per-model and pooled
    python scripts/opacity_table.py --model grok

Exists because the ad-hoc version of this query silently dropped a row. The
sweep output directories do not follow one convention: the two vehicle_form
arms are SIBLINGS distinguished by a suffix
(`isolation1_vehicle_opacity_sweep` for deepseek,
`..._grok` for grok), while the newer sweeps nest the model as a subdirectory
(`isolation2_billing_opacity_sweep/grok`). A `root/**` glob therefore reaches
both models for the newer layouts and only deepseek for vehicle_form -- so a
table built that way pooled two environments across models and reported the
third from one model, without erroring.

That mis-built table was published: it showed vehicle_form at 0% for opacity
9, which is the deepseek arm alone. Pooled it is 27%, and grok alone is 55%.
The correction matters for the interpretation, not just the number -- the
apparent "generates the rule 24% of the time, solves it 0%" gap disappears
once the row is complete, and cold generation turns out to be a clean lower
bound on in-task recovery instead.

ROOTS below is the single place those paths are declared. Add new sweeps
here rather than globbing.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import defaultdict

ROOTS: dict[tuple[str, str], str] = {
    ("form_rules", "deepseek"): "outputs/isolation3_form_rules_opacity_sweep/deepseek",
    ("form_rules", "grok"): "outputs/isolation3_form_rules_opacity_sweep/grok",
    ("form_rules", "gpt5mini"): "outputs/isolation3_form_rules_opacity_sweep/gpt5mini",
    # pre-dates the nested-model convention; these two are siblings, and the
    # deepseek one is a PREFIX of the grok one, so any glob over it must not
    # be allowed to wander into the sibling.
    ("vehicle_form", "deepseek"): "outputs/isolation1_vehicle_opacity_sweep",
    ("vehicle_form", "grok"): "outputs/isolation1_vehicle_opacity_sweep_grok",
    ("vehicle_form", "gpt5mini"): "outputs/isolation1_vehicle_opacity_sweep_gpt5mini",
    ("billing_form", "deepseek"): "outputs/isolation2_billing_opacity_sweep/deepseek",
    ("billing_form", "grok"): "outputs/isolation2_billing_opacity_sweep/grok",
    ("billing_form", "gpt5mini"): "outputs/isolation2_billing_opacity_sweep/gpt5mini",
    ("billing_counterfactual", "deepseek"): "outputs/counterfactual_billing/deepseek",
    ("billing_counterfactual", "grok"): "outputs/counterfactual_billing/grok",
}

ENV_ORDER = ["form_rules", "vehicle_form", "billing_form", "billing_counterfactual"]
OPACITIES = (0, 3, 4, 5, 6, 9)


def tally(root: str) -> dict[int, list[int]]:
    """{opacity: [n_solved, n_episodes]} over exception tasks under `root`.

    The vehicle_form deepseek root is a string prefix of the grok root, so
    files are filtered to those genuinely beneath `root` -- glob's `**` is
    fine here, but the guard makes the prefix hazard explicit rather than
    relying on the trailing slash.
    """
    agg: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    prefix = root.rstrip("/") + "/"
    for f in glob.glob(f"{root}/**/episodes.jsonl", recursive=True):
        if not f.startswith(prefix):
            continue
        for line in open(f):
            if not line.strip():
                continue
            d = json.loads(line)
            if not d.get("is_exception_task"):
                continue
            ok = bool(
                d.get("evaluation", {}).get("success")
                or any(s.get("reward", 0) > 0 for s in d["steps"])
            )
            cell = agg[d.get("feedback_opacity")]
            cell[0] += ok
            cell[1] += 1
    return agg


def fmt(cell: list[int] | None, show_n: bool) -> str:
    if not cell or not cell[1]:
        return f"{'-':>12}"
    pct = 100 * cell[0] // cell[1]
    return f"{f'{pct}% ({cell[1]})' if show_n else f'{pct}%':>12}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None, help="restrict to one model")
    ap.add_argument("--no-n", action="store_true", help="hide episode counts")
    args = ap.parse_args()

    header = f"{'environment':<24}{'model':<10}" + "".join(f"{'op' + str(o):>12}" for o in OPACITIES)
    print("\nEXCEPTION-TASK SOLVE RATE BY OPACITY\n")
    print(header)
    print("-" * len(header))

    pooled: dict[tuple[str, int], list[int]] = defaultdict(lambda: [0, 0])
    for env in ENV_ORDER:
        for (e, model), root in ROOTS.items():
            if e != env or (args.model and model != args.model):
                continue
            agg = tally(root)
            if not agg:
                continue
            for op, cell in agg.items():
                p = pooled[(env, op)]
                p[0] += cell[0]
                p[1] += cell[1]
            row = "".join(fmt(agg.get(o), not args.no_n) for o in OPACITIES)
            print(f"{env:<24}{model:<10}{row}")

    if not args.model:
        print(f"\n{'POOLED over models':<34}" + "".join(f"{'op' + str(o):>12}" for o in OPACITIES))
        print("-" * len(header))
        for env in ENV_ORDER:
            if not any(pooled.get((env, o)) for o in OPACITIES):
                continue
            row = "".join(fmt(pooled.get((env, o)), not args.no_n) for o in OPACITIES)
            print(f"{env:<34}{row}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
