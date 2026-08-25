#!/usr/bin/env python3
"""Binary-progress feedback vs plain `Error.` vs the exact violation count.

    python scripts/progress_table.py [--model grok]

Design and pre-registered predictions: designs/binary_progress_feedback.md.

Three arms of one cell in billing_form's two-rule condition at opacity 9,
identical except for the feedback channel:

    2rule           "Error."                       nothing
    2rule_progress  "Error. (progress made)"       progress only
    2rule_count     "Error. (4 issues remaining)"  progress + cardinality

PRIMARY comparison is plain vs progress -- does knowing only whether the last
edit helped restore recovery at all. SECONDARY is progress vs count -- does the
exact number add anything beyond that. The second is an equivalence-flavoured
question asked with a difference test, so a null there is "no evidence of a
gap", never "evidence of no gap"; the fraction-of-effect-recovered figure is
reported with a CI rather than as a point claim.

Also prints the three things that would make the headline untrustworthy: the
prompting-condition null that licenses pooling, the reversion measure (the
behavioural signature the mechanism predicts), and a channel audit that reads
back what the agent was actually shown.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict
from math import comb, log, sqrt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rulecount_table import SHIP, _episodes, _solved, fisher, reversion  # noqa: E402

TARGETS = SHIP + ("Order notes (optional)",)
ARMS = (
    ("2rule", 'plain "Error."'),
    ("2rule_progress", "binary progress"),
    ("2rule_count", "exact count"),
)


def root(model: str, arm: str) -> str:
    return f"outputs/rulecount_billing/{model}/{arm}"


def exception_episodes(path: str):
    for ep in _episodes(path):
        if ep.get("is_exception_task") and ep.get("feedback_opacity") == 9:
            yield ep


def solve(path: str) -> tuple[int, int]:
    k = n = 0
    for ep in exception_episodes(path):
        k += _solved(ep)
        n += 1
    return k, n


def by_condition(path: str) -> dict[str, list[int]]:
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for ep in exception_episodes(path):
        cell = agg[ep.get("condition", "?")]
        cell[0] += _solved(ep)
        cell[1] += 1
    return agg


def odds_ratio_ci(a: int, b: int, c: int, d: int) -> tuple[float, float, float] | None:
    """OR and 95% CI with the Haldane-Anscombe 0.5 correction on empty cells."""
    if min(a, b, c, d) == 0:
        a, b, c, d = a + 0.5, b + 0.5, c + 0.5, d + 0.5
    orr = (a * d) / (b * c)
    se = sqrt(1 / a + 1 / b + 1 / c + 1 / d)
    return orr, orr * pow(2.718281828459045, -1.96 * se), orr * pow(2.718281828459045, 1.96 * se)


def wilson(k: int, n: int) -> tuple[float, float]:
    if not n:
        return (0.0, 0.0)
    z, p = 1.96, k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def channel_audit(path: str) -> dict:
    """What the agent was actually shown, read back from the logs.

    A directory name is not evidence of which feedback channel ran. This reads
    every `submission_failed` message in the arm and checks it against what the
    arm is supposed to emit, including the pre-registered invariants: no digits
    in the progress arm, and no marker on a first failure.
    """
    seen: dict[str, int] = defaultdict(int)
    first_failure_marked = digits = 0
    fidelity_hits = fidelity_total = 0
    for f in glob.glob(f"{path}/opacity_9/**/events.jsonl", recursive=True) + glob.glob(
        f"{path}/*/opacity_9/**/events.jsonl", recursive=True
    ):
        per_episode: dict[str, int] = defaultdict(int)
        for line in open(f):
            if not line.strip():
                continue
            e = json.loads(line)
            if e["event_type"] != "submission_failed":
                continue
            msg = e["payload"]["message"]
            seen[msg] += 1
            per_episode[e["episode_id"]] += 1
            if per_episode[e["episode_id"]] == 1 and msg.strip() != "Error.":
                first_failure_marked += 1
            if any(ch.isdigit() for ch in msg):
                digits += 1
            # marker fidelity: does "(progress made)" only ever appear when the
            # latent violation set really shrank? logged separately from the
            # text so the two can disagree and be caught
            progress = e["payload"].get("progress")
            if progress is not None:
                fidelity_total += 1
                fidelity_hits += ("progress made" in msg) == bool(progress)
    return {
        "messages": dict(sorted(seen.items(), key=lambda kv: -kv[1])),
        "first_failure_marked": first_failure_marked,
        "messages_with_digits": digits,
        "marker_fidelity": (fidelity_hits, fidelity_total),
    }


def manifest_arms(path: str) -> dict:
    """Every cell's self-reported feedback arm, from its own manifest."""
    arms: dict[str, int] = defaultdict(int)
    for f in glob.glob(f"{path}/*/opacity_9/**/run_manifest.json", recursive=True):
        arm = json.load(open(f)).get("feedback_arm", "not recorded")
        arms[json.dumps(arm, sort_keys=True)] += 1
    return dict(arms)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="grok")
    args = ap.parse_args()
    m = args.model

    print(f"\nBINARY PROGRESS FEEDBACK -- billing_form 2-rule, opacity 9, {m}")
    print("(pre-registration: designs/binary_progress_feedback.md)\n")

    print(f"{'arm':<20}{'feedback channel':<32}{'exception-task solve rate':>26}{'95% CI':>16}")
    print("-" * 94)
    rates: dict[str, tuple[int, int]] = {}
    for arm, label in ARMS:
        k, n = solve(root(m, arm))
        if not n:
            print(f"{arm:<20}{label:<32}{'(no data)':>26}")
            continue
        rates[arm] = (k, n)
        lo, hi = wilson(k, n)
        print(f"{arm:<20}{label:<32}{f'{k}/{n} ({100*k/n:.0f}%)':>26}{f'[{100*lo:.0f}, {100*hi:.0f}]':>16}")

    def compare(a: str, b: str, title: str) -> None:
        if a not in rates or b not in rates:
            return
        (ka, na), (kb, nb) = rates[a], rates[b]
        p = fisher(ka, na - ka, kb, nb - kb)
        ci = odds_ratio_ci(ka, na - ka, kb, nb - kb)
        print(f"\n  {title}")
        print(f"    {ka}/{na} vs {kb}/{nb}    Fisher p = {p:.4f}"
              + (f"    OR = {ci[0]:.2f} [{ci[1]:.2f}, {ci[2]:.2f}]" if ci else ""))

    compare("2rule", "2rule_progress", "PRIMARY -- plain vs binary progress")
    compare("2rule_progress", "2rule_count", "SECONDARY -- binary progress vs exact count")
    compare("2rule", "2rule_count", "reference -- plain vs exact count (already published)")

    if all(a in rates for a, _ in ARMS):
        (kp, np_), (kb, nb), (kc, nc) = (rates[a] for a, _ in ARMS)
        plain, prog, count = kp / np_, kb / nb, kc / nc
        if count > plain:
            frac = (prog - plain) / (count - plain)
            print(f"\n  Fraction of the count's effect recovered by the binary marker: {frac:.0%}")
            print("    A ratio of two noisy differences -- read it as a description of these"
                  "\n    three cells, not as an estimate with a standard error. The Fisher"
                  "\n    tests above are what carry the claim.")

    print("\n\nPROMPTING CONDITION -- the null that licenses pooling\n")
    print(f"{'arm':<20}{'standard':>14}{'falsification':>16}{'Fisher':>12}")
    print("-" * 62)
    for arm, _ in ARMS:
        agg = by_condition(root(m, arm))
        s, fa = agg.get("standard"), agg.get("falsification")
        if not s or not fa:
            continue
        p = fisher(s[0], s[1] - s[0], fa[0], fa[1] - fa[0])
        print(f"{arm:<20}{f'{s[0]}/{s[1]}':>14}{f'{fa[0]}/{fa[1]}':>16}{f'{p:.3f}':>12}")

    print("\n\nREVERSION AMONG FAILURES -- the behavioural signature\n")
    print(f"{'arm':<20}{'failures':>10}{'made partial fix':>20}{'then undid it':>16}")
    print("-" * 66)
    for arm, _ in ARMS:
        f, pa, r = reversion(root(m, arm), TARGETS)
        if not f:
            print(f"{arm:<20}{'0':>10}{'-':>20}{'-':>16}")
            continue
        print(f"{arm:<20}{f:>10}{f'{pa}/{f} ({100*pa//f}%)':>20}{f'{r}/{pa}' if pa else '-':>16}")

    print("\n\nCHANNEL AUDIT -- what the agent was actually shown\n")
    for arm, _ in ARMS:
        a = channel_audit(root(m, arm))
        if not a["messages"]:
            continue
        print(f"  {arm}")
        print(f"    manifests by arm flag: {manifest_arms(root(m, arm))}")
        for msg, n in list(a["messages"].items())[:6]:
            print(f"    {n:>5}x  {msg!r}")
        fid = a["marker_fidelity"]
        print(f"    first failures carrying a marker: {a['first_failure_marked']}"
              f"   messages containing a digit: {a['messages_with_digits']}")
        if fid[1]:
            print(f"    marker matches the latent progress flag: {fid[0]}/{fid[1]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
