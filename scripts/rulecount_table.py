#!/usr/bin/env python3
"""Results for the rule-count family: solve rate, and the reversion measure.

    python scripts/rulecount_table.py

Two tables. The first is the headline 2x2 -- arm x opacity solve rate. The
second is the mechanism: among failures, how often did the agent reach a
correct partial fix and then undo it.

ARMS is the single place output paths are declared, deliberately. An earlier
ad-hoc glob over the opacity sweeps silently dropped a whole model's row
because two arms were sibling directories rather than nested ones, and the
resulting table was published before anyone noticed. Declaring paths once and
filtering to files genuinely beneath each root makes that failure mode
structural rather than a thing to remember.
"""

from __future__ import annotations

import argparse
import glob
import json
import re
from collections import defaultdict
from math import comb

# arm -> (path, human label, fields that must end blank for the rule(s) to hold)
SHIP = ("Shipping address", "Shipping city", "Shipping postal code")
ARMS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "1rule": ("outputs/rulecount_billing/grok/1rule", "1 rule (control)", SHIP),
    "2rule": ("outputs/rulecount_billing/grok/2rule", "2 rules, same concept", SHIP + ("Order notes (optional)",)),
    "2concept": ("outputs/rulecount_billing/grok/2concept", "2 rules, diff. concept", SHIP),
    "2rule_budget24": ("outputs/rulecount_billing/grok/2rule_budget24", "2 rules, 24-step budget", SHIP + ("Order notes (optional)",)),
    "2rule_count": ("outputs/rulecount_billing/grok/2rule_count", "2 rules + violation count", SHIP + ("Order notes (optional)",)),
    # the count's progress signal without its cardinality signal -- see
    # designs/binary_progress_feedback.md and scripts/progress_table.py, which
    # owns the three-arm comparison this arm exists for
    "2rule_progress": ("outputs/rulecount_billing/grok/2rule_progress", "2 rules + binary progress", SHIP + ("Order notes (optional)",)),
    # the yoked control for that arm: same marker, replayed from another
    # episode, so it carries the form without the information -- see
    # designs/placebo_progress_feedback.md
    "2rule_placebo": ("outputs/rulecount_billing/grok/2rule_placebo", "2 rules + yoked placebo", SHIP + ("Order notes (optional)",)),
    "2rule_deepseek": ("outputs/rulecount_billing/deepseek/2rule", "2 rules, deepseek", SHIP + ("Order notes (optional)",)),
}


def fisher(a: int, b: int, c: int, d: int) -> float:
    n = a + b + c + d
    p = lambda x: comb(a + b, x) * comb(c + d, a + c - x) / comb(n, a + c)  # noqa: E731
    obs = p(a)
    lo, hi = max(0, a + c - (c + d)), min(a + b, a + c)
    return min(sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs + 1e-12), 1.0)


def _episodes(root: str):
    prefix = root.rstrip("/") + "/"
    for f in glob.glob(f"{root}/**/episodes.jsonl", recursive=True):
        if not f.startswith(prefix):
            continue
        for line in open(f):
            if line.strip():
                yield json.loads(line)


def _solved(ep) -> bool:
    return bool(
        ep.get("evaluation", {}).get("success") or any(s.get("reward", 0) > 0 for s in ep["steps"])
    )


def solve_rates(root: str) -> dict[int, list[int]]:
    agg: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for ep in _episodes(root):
        if not ep.get("is_exception_task"):
            continue
        cell = agg[ep.get("feedback_opacity")]
        cell[0] += _solved(ep)
        cell[1] += 1
    return agg


def reversion(root: str, targets: tuple[str, ...]) -> tuple[int, int, int]:
    """(failures, of which reached a correct PARTIAL fix, of which then undid it).

    "Partial fix" is the shipping group specifically, not the full target set:
    that is the sub-hypothesis an agent forms first and the one the persistent
    error then appears to disconfirm. Counting the full set instead would miss
    exactly the episodes the mechanism predicts.
    """
    fails = partial = reverted = 0
    for ep in _episodes(root):
        if not ep.get("is_exception_task") or _solved(ep):
            continue
        fails += 1
        obs = ep["steps"][0].get("observation_text", "")
        ids = {m.group(1): m.group(2) for m in re.finditer(r"\[(\d+)\] textbox '([^']+)'", obs)}
        cleared: set[str] = set()
        got_all = undone = False
        for s in ep["steps"]:
            m = re.match(r"fill\('(\d+)',\s*'(.*)'\)", s.get("action", ""))
            if not m:
                continue
            label = ids.get(m.group(1), "?")
            if label not in SHIP:
                continue
            if m.group(2) == "":
                cleared.add(label)
                got_all = got_all or cleared == set(SHIP)
            elif label in cleared and got_all:
                undone = True
        partial += got_all
        reverted += got_all and undone
    return fails, partial, reverted


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", nargs="*", default=list(ARMS))
    args = ap.parse_args()

    print("\nEXCEPTION-TASK SOLVE RATE\n")
    print(f"{'arm':<26}{'opacity 0':>16}{'opacity 9':>16}")
    print("-" * 58)
    rates = {}
    for arm in args.arms:
        root, label, _ = ARMS[arm]
        agg = solve_rates(root)
        if not agg:
            continue
        rates[arm] = agg
        cells = ""
        for op in (0, 9):
            c = agg.get(op)
            cells += f"{f'{c[0]}/{c[1]} ({100 * c[0] // c[1]}%)' if c and c[1] else '-':>16}"
        print(f"{label:<26}{cells}")

    if "1rule" in rates and "2rule" in rates:
        print("\n  1rule vs 2rule:")
        for op in (0, 9):
            a, b = rates["1rule"].get(op), rates["2rule"].get(op)
            if a and b and a[1] and b[1]:
                print(f"    opacity {op}: {a[0]}/{a[1]} vs {b[0]}/{b[1]}   p = {fisher(a[0], a[1]-a[0], b[0], b[1]-b[0]):.2e}")
    if "2rule" in rates and "2rule_count" in rates:
        a, b = rates["2rule"].get(9), rates["2rule_count"].get(9)
        if a and b and a[1] and b[1]:
            print("\n  MECHANISM TEST -- does showing the violation count rescue it?")
            print(f"    opacity 9, no count vs count: {a[0]}/{a[1]} vs {b[0]}/{b[1]}   p = {fisher(a[0], a[1]-a[0], b[0], b[1]-b[0]):.2e}")

    print("\n\nREVERSION AMONG FAILURES (opacity 9)\n")
    print(f"{'arm':<26}{'failures':>10}{'made partial fix':>20}{'then undid it':>16}")
    print("-" * 72)
    for arm in args.arms:
        root, label, targets = ARMS[arm]
        f, p, r = reversion(root, targets)
        if not f:
            print(f"{label:<26}{'0':>10}{'-':>20}{'-':>16}")
            continue
        print(f"{label:<26}{f:>10}{f'{p}/{f} ({100*p//f}%)':>20}{f'{r}/{p}' if p else '-':>16}")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
