#!/usr/bin/env python3
"""Does a 2-rule design actually produce SEQUENTIAL discovery?

    python scripts/check_sequential_precondition.py outputs/rulecount_billing/grok/2rule \\
        --rule-a "Shipping address,Shipping city,Shipping postal code" --rule-b "Order notes"

Replaces the single-shot generation probe, which caused five failed designs.

That probe showed a model a static form plus a failure and asked it to rank
likely causes, answering "is rule B discoverable?". Finding B is not about
discoverability. It is a property of a TRAJECTORY: the agent must repair rule
A, submit, receive an error byte-identical to a wrong repair's, and only then
attend to rule B. If both rules are noticed before the first submit, the agent
repairs them in one batch, never submits an incomplete fix, and the mechanism
has no opportunity to occur -- the arm sits at ceiling and reports nothing
about Finding B in either direction.

Worse than blind: `return_baggage_allowance` on a one-way trip is EXTREMELY
discoverable, so the probe scored the batching failure as a success. High
discoverability is what caused it.

So the instrument now measures the thing that must be true, on trajectories:

  P1  the first submit was INCOMPLETE (rule A addressed, rule B not)
  P2  rule B was NOT named in the agent's own text before that first submit
  P3  at least one submit precedes the first edit to rule B

A design failing these is INVALID rather than negative. Its solve rate says
nothing about the mechanism, and the correct response is to change the
salience asymmetry -- not to conclude anything about Finding B.
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import statistics as st
from pathlib import Path

SUBMIT_RE = re.compile(r"click\(")
FILL_RE = re.compile(r"fill\('(\d+)',\s*'(.*)'\)")


def field_labels(ep) -> dict[str, str]:
    obs = ep["steps"][0].get("observation_text", "")
    return {m.group(1): m.group(2) for m in re.finditer(r"\[(\d+)\] textbox '([^']+)'", obs)}


def analyse_episode(ep, rule_a: set[str], rule_b: str, b_words: tuple[str, ...]) -> dict:
    ids = field_labels(ep)
    a_blank: set[str] = set()
    b_blank = False
    first_submit = None
    a_at_first = b_at_first = None
    b_named_before = False
    submits_before_b = None
    submits = 0

    for s in ep["steps"]:
        action = s.get("action", "")
        if first_submit is None:
            said = " ".join(h.get("statement", "") for h in s.get("hypotheses", [])).lower()
            said += " " + (s.get("rationale_summary", "") or "").lower()
            if any(w in said for w in b_words):
                b_named_before = True

        m = FILL_RE.match(action)
        if m:
            label = ids.get(m.group(1), "")
            empty = m.group(2) == ""
            if label in rule_a:
                a_blank.add(label) if empty else a_blank.discard(label)
            elif rule_b.lower() in label.lower():
                if submits_before_b is None:
                    submits_before_b = submits
                b_blank = empty
        elif SUBMIT_RE.search(action):
            if first_submit is None:
                first_submit = s["step_index"]
                a_at_first = a_blank >= rule_a
                b_at_first = b_blank
            submits += 1

    return {
        "incomplete_first_submit": bool(first_submit is not None and not (a_at_first and b_at_first)),
        "a_done_at_first": bool(a_at_first),
        "b_done_at_first": bool(b_at_first),
        "b_named_before_submit": b_named_before,
        "submits_before_b": submits_before_b,
        "touched_b": submits_before_b is not None,
        "solved": any(x.get("reward", 0) > 0 for x in ep["steps"]),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--rule-a", required=True, help="comma-separated rule-A field labels")
    ap.add_argument("--rule-b", required=True, help="rule-B field label (substring match)")
    ap.add_argument("--b-words", default="note", help="comma-separated words that name rule B in text")
    ap.add_argument("--opacity", type=int, default=9)
    args = ap.parse_args()

    rule_a = {s.strip() for s in args.rule_a.split(",") if s.strip()}
    b_words = tuple(w.strip().lower() for w in args.b_words.split(",") if w.strip())

    prefix = args.root.rstrip("/") + "/"
    rows = []
    for f in glob.glob(f"{args.root}/**/episodes.jsonl", recursive=True):
        if not f.startswith(prefix):
            continue
        for line in open(f):
            if not line.strip():
                continue
            ep = json.loads(line)
            if not ep.get("is_exception_task") or ep.get("feedback_opacity") != args.opacity:
                continue
            rows.append(analyse_episode(ep, rule_a, args.rule_b, b_words))

    if not rows:
        print(f"no exception episodes at opacity {args.opacity} under {args.root}")
        return 1

    n = len(rows)
    inc = sum(r["incomplete_first_submit"] for r in rows)
    named = sum(r["b_named_before_submit"] for r in rows)
    touched = [r for r in rows if r["touched_b"]]
    zero = sum(1 for r in touched if r["submits_before_b"] == 0)
    med = st.median([r["submits_before_b"] for r in touched]) if touched else float("nan")

    p1 = inc / n >= 0.70
    p2 = named / n <= 0.20
    p3 = bool(touched) and zero == 0

    print(f"\nSEQUENTIAL-DISCOVERY PRECONDITION — {args.root}")
    print(f"  exception episodes at opacity {args.opacity}: {n}\n")
    print(f"  P1  incomplete first submit          {inc}/{n} ({100*inc//n}%)   "
          f"[need >=70%]  {'PASS' if p1 else 'FAIL'}")
    print(f"  P2  rule B named before first submit {named}/{n} ({100*named//n}%)   "
          f"[need <=20%]  {'PASS' if p2 else 'FAIL'}")
    print(f"  P3  touched B with zero prior submits {zero}/{len(touched)}   "
          f"[need 0]      {'PASS' if p3 else 'FAIL'}")
    print(f"      median submits before touching B: {med}")
    print(f"      episodes that ever touched B:     {len(touched)}/{n}")
    print(f"\n  solve rate (context only, NOT the criterion): "
          f"{sum(r['solved'] for r in rows)}/{n}")

    ok = p1 and p2 and p3
    print(f"\n  VERDICT: {'precondition HOLDS — a sweep can test the mechanism' if ok else 'precondition FAILS — design is INVALID, not negative'}")
    if not ok:
        print("  A solve rate from this design reports nothing about Finding B.")
        print("  Change the salience asymmetry (rule B's label must not be entailed")
        print("  by the exception condition); do not reinterpret the numbers.")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
