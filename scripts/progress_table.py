#!/usr/bin/env python3
"""Progress feedback: plain `Error.` vs yoked placebo vs truthful vs exact count.

    python scripts/progress_table.py [--model grok]

Design and pre-registered predictions: designs/binary_progress_feedback.md for
the truthful arm, designs/placebo_progress_feedback.md for the yoked control.

Four arms of one cell in billing_form's two-rule condition at opacity 9,
identical except for the feedback channel:

    2rule           "Error."                       nothing
    2rule_placebo   "Error. (progress made)"       YOKED -- same form, another
                                                   episode's signal, decoupled
                                                   from this agent's progress
    2rule_progress  "Error. (progress made)"       truthful progress
    2rule_count     "Error. (4 issues remaining)"  progress + cardinality

Two questions, in order of what they can overturn:

MECHANISM -- placebo vs truthful. The truthful marker changed two things at
once: it carries a true bit, and the message stopped being byte-identical. The
placebo holds the second fixed and destroys the first. If the placebo matches
the truthful arm, the binary-progress result is salience, not information, and
the mechanism claim is falsified.

DOSE -- plain vs progress, and progress vs count. Does knowing whether the last
edit helped restore recovery at all, and does the exact number add anything
beyond that. The second is an equivalence-flavoured question asked with a
difference test, so a null there is "no evidence of a gap", never "evidence of
no gap"; the fraction-of-effect-recovered figure is described rather than
estimated.

Also prints everything that would make the headline untrustworthy: the
prompting-condition null that licenses pooling, the reversion measure (the
behavioural signature the mechanism predicts), a channel audit that reads back
what the agent was actually shown, and -- for the placebo arm specifically --
the independence audit that the whole control rests on.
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
    ("2rule_placebo", "yoked placebo (decoupled)"),
    ("2rule_progress", "truthful binary progress"),
    ("2rule_count", "exact count"),
)
# the three arms the "fraction of the count's effect recovered" figure is about,
# named separately so adding the placebo column did not silently change it
DOSE_ARMS = ("2rule", "2rule_progress", "2rule_count")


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
            # marker fidelity: does the rendered text match the flag the arm
            # claims to be rendering? Logged separately from the text so the
            # two can disagree and be caught. In the truthful arm the flag is
            # `progress`; in the yoked arm the rendered flag is
            # `placebo_progress` and `progress` is the latent truth it is
            # supposed to be independent of -- checking the text against
            # `progress` there would measure the placebo's accidental agreement
            # with the truth and report it as an integrity failure.
            shown = e["payload"].get("placebo_progress", e["payload"].get("progress"))
            if shown is not None:
                fidelity_total += 1
                fidelity_hits += ("progress made" in msg) == bool(shown)
    return {
        "messages": dict(sorted(seen.items(), key=lambda kv: -kv[1])),
        "first_failure_marked": first_failure_marked,
        "messages_with_digits": digits,
        "marker_fidelity": (fidelity_hits, fidelity_total),
    }


def placebo_audit(path: str) -> dict:
    """The independence check the yoked control rests on.

    Reads every non-first failure in the arm and cross-tabulates the marker the
    agent was SHOWN against the progress the agent actually MADE. The
    pre-registered expectation is a null: the shown marker is a function of
    (donor episode, failure ordinal) and of nothing about this episode, so the
    2x2 should look like independence.

    Note that independence does NOT mean disagreement. Both margins sit near
    77% `progress made`, so chance agreement is about 0.77^2 + 0.23^2 = 65%.
    Observed agreement is printed next to that expectation precisely so a
    reader does not mistake "they agree most of the time" for a leak. What
    would be a leak is a significant Fisher, an episode yoked to itself, or a
    donor drawn by the hash fallback.
    """
    cells = {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    strata: dict[tuple[str, int], dict] = defaultdict(
        lambda: {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    )
    by_condition: dict[str, dict] = defaultdict(
        lambda: {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    )
    self_yoked = fallback = crossed = wrapped = shown_true = shown_total = 0
    wrapped_episodes: set[str] = set()
    donors: set[str] = set()
    for f in glob.glob(f"{path}/*/opacity_9/**/events.jsonl", recursive=True):
        condition = "standard" if "/standard/" in f else "falsification"
        ordinal_seen = 0
        for line in open(f):
            if not line.strip():
                continue
            e = json.loads(line)
            if e["event_type"] != "submission_failed":
                continue
            ordinal_seen += 1
            payload = e["payload"]
            shown = payload.get("placebo_progress")
            if shown is None:
                continue
            shown_total += 1
            shown_true += bool(shown)
            truth = payload.get("progress")
            if truth is not None:
                cells[(bool(truth), bool(shown))] += 1
                strata[(e["task_id"], ordinal_seen)][(bool(truth), bool(shown))] += 1
                by_condition[condition][(bool(truth), bool(shown))] += 1
            if payload.get("placebo_donor_episode_id") == e["episode_id"]:
                self_yoked += 1
            if payload.get("placebo_donor_by_fallback"):
                fallback += 1
            if payload.get("placebo_donor_task_mismatch"):
                crossed += 1
            if payload.get("placebo_wrapped"):
                wrapped += 1
                wrapped_episodes.add(e["episode_id"])
            donors.add(payload.get("placebo_donor_episode_id") or "")
    return {
        "cells": cells,
        "strata": strata,
        "by_condition": by_condition,
        "self_yoked": self_yoked,
        "fallback": fallback,
        "crossed_task": crossed,
        "wrapped_messages": wrapped,
        "wrapped_episodes": wrapped_episodes,
        "distinct_donors": len(donors - {""}),
        "shown_rate": (shown_true, shown_total),
    }


def solve_excluding(path: str, exclude: set[str]) -> tuple[int, int]:
    """Solve rate over exception episodes whose ids are not in `exclude`.

    Used for the pre-declared robustness check that drops every episode whose
    donor sequence had to wrap.
    """
    k = n = 0
    for ep in exception_episodes(path):
        if ep.get("episode_id") in exclude:
            continue
        k += _solved(ep)
        n += 1
    return k, n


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

    print(f"\nPROGRESS FEEDBACK, FOUR ARMS -- billing_form 2-rule, opacity 9, {m}")
    print("(pre-registration: designs/binary_progress_feedback.md,"
          " designs/placebo_progress_feedback.md)\n")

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

    compare("2rule_placebo", "2rule_progress",
            "MECHANISM -- yoked placebo vs truthful progress (is the marker's TRUTH doing it?)")
    compare("2rule", "2rule_placebo",
            "MECHANISM -- plain vs yoked placebo (how much is salience alone worth?)")
    compare("2rule", "2rule_progress", "DOSE -- plain vs truthful binary progress")
    compare("2rule_progress", "2rule_count", "DOSE -- truthful binary progress vs exact count")
    compare("2rule", "2rule_count", "reference -- plain vs exact count (already published)")

    if all(a in rates for a in DOSE_ARMS):
        (kp, np_), (kb, nb), (kc, nc) = (rates[a] for a in DOSE_ARMS)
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
            print(f"    marker matches the flag this arm renders: {fid[0]}/{fid[1]}")
        print()

    pa = placebo_audit(root(m, "2rule_placebo"))
    if pa["shown_rate"][1]:
        print("\nPLACEBO INDEPENDENCE AUDIT -- the check the control rests on")
        print("(pre-registration: designs/placebo_progress_feedback.md section 4)\n")
        c = pa["cells"]
        n = sum(c.values())
        print(f"    {'':<22}{'shown: progress made':>22}{'shown: no progress':>21}")
        for truth in (True, False):
            label = "TRUE progress made" if truth else "TRUE no progress"
            print(f"    {label:<22}{c[(truth, True)]:>22}{c[(truth, False)]:>21}")
        p_ind = fisher(c[(True, True)], c[(True, False)], c[(False, True)], c[(False, False)])
        agree = c[(True, True)] + c[(False, False)]
        row = (c[(True, True)] + c[(True, False)]) / n if n else 0.0
        col = (c[(True, True)] + c[(False, True)]) / n if n else 0.0
        chance = row * col + (1 - row) * (1 - col)
        print(f"\n    Fisher p = {p_ind:.4f}   (a NULL is the pre-registered expectation:"
              "\n      the marker is a function of the donor, not of this episode)")
        print(f"    observed agreement {agree}/{n} ({100 * agree / n:.0f}%)"
              f"   vs {100 * chance:.0f}% expected under independence at these margins")
        st, sn = pa["shown_rate"]
        print(f"    markers shown: {st}/{sn} progress-made ({100 * st / sn:.0f}%)"
              "   -- compare the donor pool's 77%")
        print(f"    distinct donors used: {pa['distinct_donors']}"
              f"   episodes yoked to themselves: {pa['self_yoked']} (must be 0)")
        print(f"    donors drawn by hash fallback: {pa['fallback']}"
              "   -- expected for the few episodes whose truthful counterpart"
              "\n      failed fewer than twice and so left no donor in the pool")
        print(f"    donors crossed from another task: {pa['crossed_task']}"
              "   -- only legitimate on non-exception tasks,"
              "\n      which are outside the headline; on an exception task this invalidates the cell")
        print(f"    messages served from a wrapped donor sequence: {pa['wrapped_messages']}"
              f"   in {len(pa['wrapped_episodes'])} episode(s)")
        if pa["wrapped_episodes"] and "2rule_placebo" in rates:
            kx, nx = solve_excluding(root(m, "2rule_placebo"), pa["wrapped_episodes"])
            k0, n0 = rates["2rule_placebo"]
            print(f"    solve rate excluding wrapped episodes: {kx}/{nx}"
                  f" ({100 * kx / nx:.0f}%)   vs {k0}/{n0} ({100 * k0 / n0:.0f}%) overall")

        # A pooled null can hide two strata pulling opposite ways, or a
        # marginal pooled significance that is entirely a length/ordinal
        # artifact of one prompting condition. Both are checked, because a
        # pooled Fisher alone is not enough to trust or distrust this arm.
        print("\n    -- stratified by task x failure ordinal --")
        mh_num = mh_den = 0.0
        sig_strata = []
        big = [k for k in pa["strata"] if sum(pa["strata"][k].values()) >= 15]
        for key in sorted(pa["strata"]):
            sc = pa["strata"][key]
            sn = sum(sc.values())
            sp = fisher(sc[(True, True)], sc[(True, False)], sc[(False, True)], sc[(False, False)])
            mh_num += sc[(True, True)] * sc[(False, False)] / sn
            mh_den += sc[(True, False)] * sc[(False, True)] / sn
            if key in big and sp < 0.05:
                sig_strata.append(f"{key[0]} ordinal {key[1]} (p={sp:.3f}, n={sn})")
        mh = mh_num / mh_den if mh_den else float("inf")
        print(f"    Mantel-Haenszel OR = {mh:.2f} across {len(pa['strata'])} strata "
              "(1.00 is conditional independence)")
        print(f"    strata with n>=15 reaching p<0.05 individually: {sig_strata or 'none'}")

        print("\n    -- split by prompting condition --")
        for cond, cc in sorted(pa["by_condition"].items()):
            cn = sum(cc.values())
            if not cn:
                continue
            cp = fisher(cc[(True, True)], cc[(True, False)], cc[(False, True)], cc[(False, False)])
            cagree = cc[(True, True)] + cc[(False, False)]
            print(f"    {cond:<15} n={cn:<4} Fisher p={cp:.4f}   "
                  f"agreement {cagree}/{cn} ({100 * cagree / cn:.0f}%)")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
