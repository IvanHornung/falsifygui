#!/usr/bin/env python3
"""Does the yoking rule actually decouple the marker from true progress?

    python scripts/check_placebo_independence.py

Design: designs/placebo_progress_feedback.md.

An a-priori check, run BEFORE the placebo sweep costs anything. It takes the
truthful arm's real episodes -- their true progress sequences, exactly as they
happened -- applies the yoking rule from
`falsifygui.environments.form_rules.placebo`, and cross-tabulates what each
episode WOULD have been shown against what was actually true for it.

This is a counterfactual, not the experiment: in the real placebo sweep the
agents behave differently and produce their own true-progress sequences. But
it tests the one thing that must hold before the sweep is worth running -- that
the assignment rule is a derangement and that replaying a donor's markers
against a different episode's trajectory produces independence rather than a
disguised copy.

Also prints the three matching properties the design claims: no episode yoked
to itself, every donor used exactly once, and a shown-marker rate equal to the
truthful arm's own rate. And it reports the expected AGREEMENT under
independence, because agreement here is around 65%, not 50%, and a reader who
expects 50% will misread a correct control as a leak.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rulecount_table import fisher  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from falsifygui.environments.form_rules.placebo import PlaceboPool  # noqa: E402


def true_sequences(arm_root: str, opacity: int) -> tuple[dict[str, list[bool]], dict[str, str]]:
    """episode -> its true progress flags for failures 2..n, and episode -> task."""
    seq: dict[str, list[bool]] = defaultdict(list)
    task_of: dict[str, str] = {}
    prefix = arm_root.rstrip("/") + "/"
    for path in glob.glob(f"{arm_root}/**/events.jsonl", recursive=True):
        if not path.startswith(prefix):
            continue
        for line in open(path):
            if not line.strip():
                continue
            e = json.loads(line)
            if e["event_type"] != "submission_failed":
                continue
            if e["payload"].get("feedback_opacity") != opacity:
                continue
            flag = e["payload"].get("progress")
            if flag is not None:
                seq[e["episode_id"]].append(bool(flag))
            task_of[e["episode_id"]] = e["task_id"]
    return dict(seq), task_of


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", default="outputs/rulecount_billing/grok/2rule_progress")
    ap.add_argument("--pool", default="configs/placebo_pool_billing_2rule.json")
    ap.add_argument("--opacity", type=int, default=9)
    args = ap.parse_args()

    pool = PlaceboPool.from_file(args.pool)
    seq, task_of = true_sequences(args.arm, args.opacity)

    cells = {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    strata: dict[tuple[str, int], dict] = defaultdict(
        lambda: {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    )
    self_yoked = fallback = wrapped = 0
    donors_used: dict[str, int] = defaultdict(int)

    for episode_id, truth in sorted(seq.items()):
        if not truth:
            continue
        for ordinal, true_flag in enumerate(truth, start=2):
            draw = pool.draw(episode_id, task_of[episode_id], ordinal)
            assert draw.marker is not None
            cells[(true_flag, draw.marker)] += 1
            strata[(task_of[episode_id], ordinal)][(true_flag, draw.marker)] += 1
            wrapped += draw.wrapped
            fallback += draw.fallback
            self_yoked += draw.donor_episode_id == episode_id
            if ordinal == 2:
                donors_used[draw.donor_episode_id or "?"] += 1

    def table(c: dict) -> tuple[float, int, float]:
        """(Fisher p, n, chance-agreement) for one 2x2 of true x yoked."""
        n = sum(c.values())
        p = fisher(c[(True, True)], c[(True, False)], c[(False, True)], c[(False, False)])
        row = (c[(True, True)] + c[(True, False)]) / n
        col = (c[(True, True)] + c[(False, True)]) / n
        return p, n, row * col + (1 - row) * (1 - col)

    n = sum(cells.values())
    print(f"\nPLACEBO INDEPENDENCE -- simulated over {args.arm}\n")
    print("POOLED\n")
    print(f"    {'':<22}{'yoked: progress made':>22}{'yoked: no progress':>21}")
    for truth in (True, False):
        label = "TRUE progress made" if truth else "TRUE no progress"
        print(f"    {label:<22}{cells[(truth, True)]:>22}{cells[(truth, False)]:>21}")

    p, _, chance = table(cells)
    agree = cells[(True, True)] + cells[(False, False)]
    row = (cells[(True, True)] + cells[(True, False)]) / n
    col = (cells[(True, True)] + cells[(False, True)]) / n
    print(f"\n    Fisher p = {p:.4f}   (a null is what a working control looks like)")
    print(f"    observed agreement {agree}/{n} ({100 * agree / n:.0f}%)"
          f"   vs {100 * chance:.0f}% expected under independence at these margins")
    print(f"    true progress-made rate  {100 * row:.0f}%")
    print(f"    yoked progress-made rate {100 * col:.0f}%")
    print("      (equal by construction at ordinal 2, where the assignment is a bijection;"
          "\n       wrapping re-serves early markers and pulls the yoked rate a little"
          "\n       above the true one, which is why these are printed rather than assumed)")

    # A pooled null can hide two strata pulling opposite ways, and the two
    # things the design deliberately matches on -- task and failure ordinal --
    # are common causes of both margins. Stratifying on them is the test with
    # teeth; the pooled table above is the headline a reader will quote.
    print("\nSTRATIFIED BY TASK x FAILURE ORDINAL\n")
    print(f"    {'task':<24}{'ord':>4}{'n':>5}{'TT':>5}{'TF':>4}{'FT':>4}{'FF':>4}{'Fisher':>9}")
    mh_num = mh_den = 0.0
    suspicious = []
    big = [k for k in strata if sum(strata[k].values()) >= 20]
    for key in sorted(strata):
        c = strata[key]
        sp, sn, _ = table(c)
        print(f"    {key[0]:<24}{key[1]:>4}{sn:>5}{c[(True, True)]:>5}{c[(True, False)]:>4}"
              f"{c[(False, True)]:>4}{c[(False, False)]:>4}{sp:>9.3f}")
        mh_num += c[(True, True)] * c[(False, False)] / sn
        mh_den += c[(True, False)] * c[(False, True)] / sn
        if key in big and sp < 0.05 / max(1, len(big)):
            suspicious.append(f"{key[0]} ordinal {key[1]} (p={sp:.4f})")
    mh = mh_num / mh_den if mh_den else float("inf")
    print(f"\n    Mantel-Haenszel OR = {mh:.2f}   (1.00 is conditional independence;"
          "\n      sparse strata make this noisy -- it is a diagnostic, not the test)")

    print(f"\n    episodes simulated: {len(seq)}   markers drawn: {n}")
    print(f"    episodes yoked to themselves: {self_yoked}   (must be 0)")
    print(f"    donors drawn by hash fallback: {fallback}   (must be 0 for this arm)")
    print(f"    draws served from a wrapped donor sequence: {wrapped}")
    reused = {d: c for d, c in donors_used.items() if c > 1}
    print(f"    distinct donors at ordinal 2: {len(donors_used)}"
          f"   reused more than once: {len(reused)}   (must be 0 -- the map is a bijection)\n")

    failures = []
    if self_yoked:
        failures.append("an episode was yoked to itself")
    if fallback:
        failures.append("a donor was drawn by the hash fallback")
    if reused:
        failures.append("the donor assignment is not a bijection")
    if p < 0.05:
        failures.append(f"pooled: true and yoked markers are not independent (p={p:.4f})")
    if suspicious:
        failures.append("stratum-level dependence: " + ", ".join(suspicious))
    if failures:
        print("FAILED: " + "; ".join(failures) + "\n")
        return 1
    print("OK: the yoking rule decouples the marker from true progress.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
