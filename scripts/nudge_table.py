#!/usr/bin/env python3
"""Harness nudge exposure across the corpus, and the ablation that measures it.

    python scripts/nudge_table.py                    # exposure + worst-case bound
    python scripts/nudge_table.py --cell vehicle     # + the ablation table

Design and pre-registered predictions: designs/harness_nudge_ablation.md.

`llm_agent.py` injects text into the agent's context that no experimental
condition asked for. This script answers two questions about it.

**Exposure** (always printed): where does the nudge actually fire? It reads
`TrajectoryStep.harness_nudges` when present, and otherwise REPLAYS the firing
rule over the logged action sequence -- every episode logged before that field
existed, which is the whole published corpus, needs the replay path. The replay
is the same predicate `LLMAgent.act` applies, kept here rather than imported so
this stays a read-only audit of what the agent *would have* been shown; the
`--verify-replay` mode checks the two agree on runs that carry both.

**Worst-case bound** (always printed): before the ablation exists, how much
COULD the nudge be worth? Assume every nudged episode that solved would have
failed without it. That is not plausible -- the nudge fires on already-stuck
episodes, most of which fail regardless -- but it is a hard lower bound, and a
claim that survives it is not at risk from the nudge at all. Most of the corpus
survives it; the datasets that do not are listed so they can be re-stated or
re-run rather than quietly relied on.

**Ablation** (with --cell): nudges on vs off, crossed with the prompting
condition, at every opacity rung the cell ran. The headline for the rulecount
cell is the difference-in-differences, because P1 is about whether the nudge is
a partial substitute for the falsification prompt -- not about either arm's
level. The vehicle cell also carries an opacity-3 rung, which asks the P3
question instead: does the "one fact is worth as much as four" ceiling survive
when the harness stops naming the repair.

Nothing here globs a parent directory to find its cells: the ablation roots are
declared below. This project has already published a wrong number produced by a
glob matching a sibling directory (PAPER.md 2.2, claim 4).
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import defaultdict
from math import comb, sqrt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rulecount_table import _episodes, _solved, fisher  # noqa: E402

# Declared, never globbed. Each cell maps to the root its runner writes.
CELLS = {
    # The only cell still part of the plan: the cliff (op9) and PAPER 4.1's
    # within-region null (op3). See designs/harness_nudge_ablation.md.
    "vehicle": "outputs/nudge_ablation/vehicle_form_grok",
    # RETIRED, not run: 67% of this dataset's solves were nudged (all 6 of the
    # vehicle_form ones), and the claim it supported (PAPER 5.4's zero-shot
    # vehicle/billing rates, the "+40 constant") was retired outright rather
    # than ablated -- the generation probe (PAPER 4.2b) already answers the
    # same question and cannot be touched by this nudge. Kept only in case
    # that resolution is ever revisited.
    "zeroshot": "outputs/nudge_ablation/zeroshot_grok",
    # Never needed: zero nudged-and-solved episodes, so its numbers cannot
    # move by construction. Kept only in case a future claim about that
    # family needs it.
    "rulecount": "outputs/nudge_ablation/rulecount_billing_2rule_deepseek",
}

NUDGE_RESUBMIT_LOOP = "repeated_single_field_resubmit"


# --- the replay path, for episodes logged before harness_nudges existed ----


def _edited_bid(action: str) -> str | None:
    for prefix in ("fill('", "select_option('"):
        if action.startswith(prefix):
            end = action.find("'", len(prefix))
            if end != -1:
                return action[len(prefix) : end]
    return None


def replayed_resubmit_nudge_steps(ep: dict) -> list[int]:
    """Step indices at which _RESUBMIT_LOOP_NUDGE would have been appended.

    Mirrors llm_agent.act: the nudge fires when the last two COMPLETED submit
    cycles each edited exactly the same single field. click(...) is the submit
    proxy the agent itself uses (all other controls go through
    fill/select_option), so the same caveat applies here as there.
    """
    fired, recent, edited = [], [], set()
    for step in ep.get("steps", []):
        if len(recent) >= 2 and recent[-1] == recent[-2] and len(recent[-1]) == 1:
            fired.append(step.get("step_index", len(fired)))
        action = step.get("action", "")
        if action.startswith("click("):
            recent.append(frozenset(edited))
            edited = set()
        else:
            bid = _edited_bid(action)
            if bid:
                edited.add(bid)
    return fired


def was_nudged(ep: dict) -> bool:
    """True if this episode saw _RESUBMIT_LOOP_NUDGE at least once.

    Prefers the logged field. Note the asymmetry: a logged run with no nudges
    and a run with nudges DISABLED both record empty lists, so absence of the
    field is not the same as absence of the nudge -- only the manifest's
    `harness_arm` distinguishes those, which is why the ablation table reads
    the arm from the directory the runner wrote and verifies it against the
    manifest rather than inferring it from the steps.
    """
    steps = ep.get("steps", [])
    if any("harness_nudges" in s for s in steps):
        return any(NUDGE_RESUBMIT_LOOP in (s.get("harness_nudges") or []) for s in steps)
    return bool(replayed_resubmit_nudge_steps(ep))


def gave_up(ep: dict) -> bool:
    return bool(ep.get("gave_up")) or any(
        "Stopped (" in (s.get("rationale_summary") or "") for s in ep.get("steps", [])
    )


# --- exposure audit --------------------------------------------------------


def exposure() -> int:
    """Where the nudge fires, across every episode in outputs/.

    Deliberately a wide glob, unlike the ablation roots: the question here is
    "what is our total exposure", and a declared registry would answer a
    narrower question than the one asked. Nothing downstream depends on which
    directories it happens to find.
    """
    by_op: dict[object, list[int]] = defaultdict(lambda: [0, 0, 0, 0])  # nudged, n, solved, gaveup
    by_cond: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    total = exceptions = 0
    for path in sorted(glob.glob("outputs/**/episodes.jsonl", recursive=True)):
        for line in open(path):
            if not line.strip():
                continue
            ep = json.loads(line)
            total += 1
            if not ep.get("is_exception_task"):
                continue
            exceptions += 1
            nudged = was_nudged(ep)
            cell = by_op[ep.get("feedback_opacity")]
            cell[0] += nudged
            cell[1] += 1
            cell[2] += _solved(ep)
            cell[3] += gave_up(ep)
            cond = by_cond[ep.get("condition", "?")]
            cond[0] += nudged
            cond[1] += 1

    print(f"# Harness nudge exposure ({total} episodes, {exceptions} on exception tasks)\n")
    print("Episodes in which _RESUBMIT_LOOP_NUDGE fired at least once.\n")
    print("| opacity | n | nudged | nudged % | solved | gave up |")
    print("|---|---|---|---|---|---|")
    tiers = {"fact (0-3)": [0, 0], "zero-fact (4-9)": [0, 0]}
    for op in sorted(by_op, key=lambda o: (o is None, o)):
        k, n, s, g = by_op[op]
        print(f"| {op} | {n} | {k} | {100 * k / n:.1f}% | {s}/{n} | {g} |")
        if isinstance(op, int):
            tier = tiers["fact (0-3)"] if op <= 3 else tiers["zero-fact (4-9)"]
            tier[0] += k
            tier[1] += n
    print()
    for name, (k, n) in tiers.items():
        if n:
            print(f"  {name:16s} {k}/{n} = {100 * k / n:.1f}%")

    print("\n## Differential exposure across the prompting conditions\n")
    print("The nudge paraphrases the paragraph that distinguishes the falsification")
    print("prompt from the standard one, and is delivered condition-blind. If the")
    print("control arm receives it MORE often, the standard-vs-falsification contrast")
    print("is attenuated toward the null by construction.\n")
    arms = [(c, by_cond[c]) for c in ("standard", "falsification") if c in by_cond]
    for c, (k, n) in arms:
        print(f"  {c:14s} {k}/{n} = {100 * k / n:.1f}%")
    if len(arms) == 2:
        (_, (a, na)), (_, (c, nc)) = arms
        print(f"\n  Fisher exact p = {fisher(a, na - a, c, nc - c):.4f}")
    return 0


# --- worst-case bound -----------------------------------------------------

# Datasets a published claim rests on, and the PAPER.md section that rests on
# it. Declared, not globbed, for the reason in the module docstring. A dataset
# absent from this list still shows up in the exposure table above; this list
# is only about which claims get a bound printed next to them.
CLAIM_DATASETS = (
    ("4.1 cliff / ladder", "PAPER 4.1", ("outputs/isolation1_vehicle_opacity_sweep",
                                         "outputs/isolation1_vehicle_opacity_sweep_grok")),
    ("4.2 minimal pair", "PAPER 4.2", ("outputs/counterfactual_billing",)),
    ("4.3/4.4 rule-count (billing)", "PAPER 4.3/4.4", ("outputs/rulecount_billing",)),
    ("4.3 rule-count (vehicle port)", "PAPER 4.3", ("outputs/rulecount_vehicle",)),
    ("4.5 task-family generalisation", "PAPER 4.5", ("outputs/taskfamily", "outputs/travel_v3", "outputs/v3")),
    # RETIRED from PAPER 5.4, not merely caveated -- kept in this table only
    # so the retirement stays visible as a bound, not a claim still relied on.
    ("5.4 zero-shot control (RETIRED, see PAPER 5.7)", "n/a", ("outputs/zeroshot_control_v2",)),
    ("opacity-2 replicates", "PAPER 2.2", ("outputs/opacity2_replicates",)),
)


def worst_case() -> int:
    print("\n\n## Worst-case bound: what if every nudged solve were really a failure?\n")
    print("Deliberately hostile and not plausible -- the nudge fires on episodes that")
    print("are ALREADY stuck, most of which fail either way -- but it is a hard lower")
    print("bound. A claim whose numbers do not move here is not at risk from the nudge,")
    print("whatever the ablation finds.\n")
    print("| dataset | claim | solved | worst case | at risk |")
    print("|---|---|---|---|---|")
    flagged = []
    for label, claim, roots in CLAIM_DATASETS:
        solved = n = nudged_solved = 0
        for root in roots:
            prefix = root.rstrip("/") + "/"
            for path in sorted(glob.glob(f"{root}/**/episodes.jsonl", recursive=True)):
                if not path.startswith(prefix):  # sibling-directory guard
                    continue
                for line in open(path):
                    if not line.strip():
                        continue
                    ep = json.loads(line)
                    if not ep.get("is_exception_task"):
                        continue
                    hit = _solved(ep)
                    solved += hit
                    n += 1
                    nudged_solved += hit and was_nudged(ep)
        if not n:
            continue
        # "At risk" = the nudge could account for a non-trivial share of the
        # solves this claim rests on. 10% is a reporting threshold, not a test.
        share = nudged_solved / solved if solved else 0.0
        risk = "**yes**" if share >= 0.10 else "no"
        if share >= 0.10:
            flagged.append((label, claim, nudged_solved, solved))
        print(f"| {label} | {claim} | {solved}/{n} | {solved - nudged_solved}/{n} | {risk} ({100 * share:.0f}% of solves nudged) |")
    if flagged:
        print("\nRe-state or re-run before relying on (or confirm already retired/caveated):")
        for label, claim, k, s in flagged:
            print(f"  - {label} ({claim}): {k} of {s} solves happened in nudged episodes")
    else:
        print("\nNo claim dataset has >=10% of its solves in nudged episodes.")
    return 0


# --- ablation --------------------------------------------------------------


def _arm_from_manifest(episodes_path: str) -> bool | None:
    """The nudge arm the run actually recorded, not the one its path implies."""
    manifest = os.path.join(os.path.dirname(episodes_path), "run_manifest.json")
    if not os.path.exists(manifest):
        return None
    try:
        return json.load(open(manifest))["harness_arm"]["nudges_enabled"]
    except (KeyError, ValueError):
        return None


def _wilson(k: int, n: int) -> tuple[float, float]:
    if not n:
        return (0.0, 0.0)
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def ablation(cell: str) -> int:
    root = CELLS[cell]
    if not os.path.isdir(root):
        print(f"\n(no data yet at {root} -- run scripts/run_nudge_ablation_sweep.sh with CELL={cell})")
        return 0

    # (opacity, arm, condition) -> [solved, n, gave_up]
    agg: dict[tuple[int, str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    mismatches = 0
    for arm in ("on", "off"):
        arm_root = f"{root}/nudges_{arm}"
        prefix = arm_root.rstrip("/") + "/"
        for path in sorted(glob.glob(f"{arm_root}/**/episodes.jsonl", recursive=True)):
            if not path.startswith(prefix):  # sibling-directory guard, see module docstring
                continue
            recorded = _arm_from_manifest(path)
            if recorded is not None and recorded != (arm == "on"):
                print(f"  ARM MISMATCH (excluded): {path} recorded nudges_enabled={recorded}")
                mismatches += 1
                continue
            for line in open(path):
                if not line.strip():
                    continue
                ep = json.loads(line)
                if not ep.get("is_exception_task"):
                    continue
                c = agg[(ep.get("feedback_opacity"), arm, ep.get("condition", "?"))]
                c[0] += _solved(ep)
                c[1] += 1
                c[2] += gave_up(ep)

    print(f"\n\n# Nudge ablation: {cell} ({root})\n")
    if mismatches:
        print(f"**{mismatches} run(s) excluded for recording the wrong arm.**\n")
    if not agg:
        print("(no exception episodes found)")
        return 0

    for opacity in sorted({k[0] for k in agg}, reverse=True):
        print(f"\n## opacity {opacity}\n")
        print("| nudges | condition | solved | rate | 95% CI | gave up |")
        print("|---|---|---|---|---|---|")
        for arm in ("on", "off"):
            for cond in ("standard", "falsification"):
                k, n, g = agg[(opacity, arm, cond)]
                if not n:
                    continue
                lo, hi = _wilson(k, n)
                print(f"| {arm} | {cond} | {k}/{n} | {k / n:.2f} | [{lo:.2f}, {hi:.2f}] | {g} |")

        def gap(arm: str, _op=opacity) -> tuple[float, str] | None:
            ks, ns, _ = agg[(_op, arm, "standard")]
            kf, nf, _ = agg[(_op, arm, "falsification")]
            if not ns or not nf:
                return None
            return (kf / nf - ks / ns, f"p = {fisher(ks, ns - ks, kf, nf - kf):.4f}")

        print("\n**P1 -- does removing the nudge widen the standard/falsification gap?**")
        print("Directional prediction: yes. The nudge is a partial substitute for the")
        print("falsification prompt and is delivered preferentially to `standard`.\n")
        on, off = gap("on"), gap("off")
        for label, g in (("nudges on ", on), ("nudges off", off)):
            print(f"  {label}  falsification - standard = {g[0]:+.3f}  ({g[1]})" if g else f"  {label}  (no data)")
        if on and off:
            print(f"\n  difference-in-differences = {off[0] - on[0]:+.3f}")
            print("  (P1 is falsified if this is <= 0, or if its CI covers 0 -- see the design doc.)")

        label = "P3" if opacity is not None and opacity <= 3 else "P2"
        question = (
            "does the one-fact ceiling survive without the harness naming the repair?"
            if label == "P3"
            else "does zero-fact recovery fall without the nudge?"
        )
        print(f"\n**{label} -- {question}**\n")
        for cond in ("standard", "falsification"):
            kon, non, _ = agg[(opacity, "on", cond)]
            koff, noff, _ = agg[(opacity, "off", cond)]
            if non and noff:
                p = fisher(kon, non - kon, koff, noff - koff)
                print(f"  {cond:14s} on {kon}/{non} vs off {koff}/{noff}   p = {p:.4f}")
        kon = sum(agg[(opacity, "on", c)][0] for c in ("standard", "falsification"))
        non = sum(agg[(opacity, "on", c)][1] for c in ("standard", "falsification"))
        koff = sum(agg[(opacity, "off", c)][0] for c in ("standard", "falsification"))
        noff = sum(agg[(opacity, "off", c)][1] for c in ("standard", "falsification"))
        if non and noff:
            # Pooled across conditions ONLY as a secondary line: the whole point of
            # P1 is that pooling may not be licensed here, so it is never the headline.
            print(f"  {'pooled':14s} on {kon}/{non} vs off {koff}/{noff}   p = {fisher(kon, non - kon, koff, noff - koff):.4f}")
        if label == "P3":
            print("\n  If this falls, PAPER.md 4.1's 'four facts vs one fact, p = 1.000'")
            print("  is measuring the harness as much as the ladder. Compare against the")
            print("  op0 cells, which were 0/40 nudged and so need no ablation.")
        else:
            print("\n  A flat result here is the GOOD outcome and must be reported as a")
            print("  measured null, not assumed. A RISE without the nudge points at the")
            print("  hard stop truncating recoverable episodes -- check the gave-up column.")
    return 0


def verify_replay() -> int:
    """Cross-check the replay predicate against runs that logged the real thing."""
    agree = disagree = checked = 0
    for path in sorted(glob.glob("outputs/**/episodes.jsonl", recursive=True)):
        for line in open(path):
            if not line.strip():
                continue
            ep = json.loads(line)
            steps = ep.get("steps", [])
            if not any("harness_nudges" in s for s in steps):
                continue
            if _arm_from_manifest(path) is False:
                continue  # nudges disabled: nothing fired by construction, replay would still predict
            checked += 1
            logged = sorted(
                s.get("step_index", i)
                for i, s in enumerate(steps)
                if NUDGE_RESUBMIT_LOOP in (s.get("harness_nudges") or [])
            )
            if logged == sorted(replayed_resubmit_nudge_steps(ep)):
                agree += 1
            else:
                disagree += 1
                print(f"  MISMATCH {ep.get('episode_id')}: logged {logged} replayed {replayed_resubmit_nudge_steps(ep)}")
    if not checked:
        print("(no episodes carry harness_nudges yet -- nothing to verify against)")
    else:
        print(f"replay vs logged: {agree}/{checked} agree, {disagree} disagree")
    return 1 if disagree else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cell", choices=sorted(CELLS))
    ap.add_argument("--verify-replay", action="store_true")
    args = ap.parse_args()
    if args.verify_replay:
        return verify_replay()
    rc = exposure()
    rc |= worst_case()
    if args.cell:
        rc |= ablation(args.cell)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
