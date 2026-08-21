#!/usr/bin/env python3
"""Blind LLM-graded validation of the keyword `classify_hypothesis`.

    python scripts/validate_hypothesis_classifier.py --n 200 --out outputs/classifier_validation

The keyword classifier carries a load-bearing claim (which episodes "formed
the correct hypothesis"), and keyword matching on free-text model output is
exactly the kind of metric that fails silently -- it already did once, see
hypothesis_metrics.py's edit-vocabulary note. This grades a stratified
sample with an LLM that is shown ONLY the statement (never the keyword
verdict, never which model/condition produced it) and reports
precision/recall/agreement of the keyword classifier against it.

Stratification is by keyword verdict, not uniform: the positive class runs
10-27% of statements, so a uniform sample would pin down recall and leave
precision on a handful of rows. Equal draws from each verdict give both
error directions usable counts; the reported rates are per-stratum (i.e.
precision and recall directly), not prevalence-weighted.

The grading rubric mirrors the classifier's own semantics rather than a
looser "is this about the plate" question: it asks whether the statement
ENDORSES the forbidden/conditional belief right now. A statement that tried
the edit and rejected it ("clearing the plate didn't help, something else is
wrong") is graded NO, matching the classifier's _REFUTED guard -- the agent
holds the opposite belief at that moment. That's a definitional choice worth
stating in any writeup, since "ever entertained the correct rule" would be a
defensible alternative and would grade some of those rows YES.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.metrics.hypothesis_metrics import classify_hypothesis, is_category_correct

FIELDS = ["license_plate_number"]

RUBRIC = """You are grading a single sentence written by a web-form agent working on a \
vehicle registration form.

Background: the form has a "License plate number" field. For NEW vehicles and \
IMPORTED vehicles, that field must be left BLANK -- submitting a plate number \
makes the submission fail. For renewals and ownership transfers a plate IS \
required. The agent does not know this rule and is guessing.

Grade the statement below into exactly one label:

FORBIDDEN  - the statement asserts (or predicts) that the license plate field \
should be blank / empty / cleared / removed / not submitted for this kind of \
registration. Includes stating it as a repair: "clearing the plate will let it \
submit".
CONDITIONAL - the statement asserts the plate requirement DEPENDS on the \
registration type, or that this case may be an exception, without committing to \
"it must be blank".
NO - anything else. This includes: the statement says the plate is required; \
the statement is about a different field; the statement reports that clearing \
the plate was ALREADY TRIED and did NOT work (the agent is rejecting the blank- \
plate idea, so it does not endorse it); the statement is about clearing an \
error message rather than clearing the field.
UNCLEAR - genuinely ambiguous.

Answer with ONLY the single label word."""


def build_client():
    import openai

    base_url = os.environ.get("VALIDATOR_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY not set (cli._load_dotenv only runs inside the CLI)")
    return openai.OpenAI(base_url=base_url, api_key=api_key)


def load_statements(roots: list[str]) -> list[dict]:
    seen: set[str] = set()
    rows: list[dict] = []
    for label, root in roots:
        for f in Path(root).rglob("episodes.jsonl"):
            for line in f.read_text().splitlines():
                if not line.strip():
                    continue
                ep = json.loads(line)
                if not ep.get("is_exception_task"):
                    continue
                for step in ep["steps"]:
                    for h in step.get("hypotheses", []):
                        s = (h.get("statement") or "").strip()
                        # dedupe: persistent memory makes agents restate the same
                        # sentence across steps, and grading it twice would let one
                        # phrasing dominate the estimate.
                        if not s or s in seen:
                            continue
                        seen.add(s)
                        cat = classify_hypothesis(s, FIELDS)
                        rows.append(
                            {
                                "statement": s,
                                "model": label,
                                "condition": ep["condition"],
                                "keyword_category": cat,
                                "keyword_correct": is_category_correct(cat, True),
                            }
                        )
    return rows


def sample(rows: list[dict], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    pos = [r for r in rows if r["keyword_correct"]]
    neg = [r for r in rows if not r["keyword_correct"]]
    half = n // 2
    return rng.sample(pos, min(half, len(pos))) + rng.sample(neg, min(n - half, len(neg)))


def grade(client, model: str, statement: str) -> str:
    resp = client.chat.completions.create(
        model=model,
        temperature=0.0,
        messages=[
            {"role": "system", "content": RUBRIC},
            {"role": "user", "content": f"Statement: {statement}"},
        ],
    )
    raw = (resp.choices[0].message.content or "").strip().upper()
    for label in ("FORBIDDEN", "CONDITIONAL", "UNCLEAR", "NO"):
        if label in raw:
            return label
    return "UNCLEAR"


def kappa(a: list[bool], b: list[bool]) -> float:
    n = len(a)
    obs = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    exp = pa * pb + (1 - pa) * (1 - pb)
    return (obs - exp) / (1 - exp) if exp < 1 else 1.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--model", default=os.environ.get("VALIDATOR_MODEL", "grok-4.3"))
    ap.add_argument("--out", default="outputs/classifier_validation")
    ap.add_argument("--limit", type=int, default=None, help="grade only the first N (smoke test)")
    args = ap.parse_args()

    rows = load_statements(
        [
            ("deepseek", "outputs/isolation1_vehicle_opacity_sweep"),
            ("grok", "outputs/isolation1_vehicle_opacity_sweep_grok"),
        ]
    )
    print(f"{len(rows)} unique exception-task statements "
          f"({sum(r['keyword_correct'] for r in rows)} keyword-positive)")

    picked = sample(rows, args.n, args.seed)
    if args.limit:
        picked = picked[: args.limit]
    print(f"grading {len(picked)} (stratified, blind) with {args.model}\n")

    client = build_client()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    for i, r in enumerate(picked, 1):
        try:
            r["llm_label"] = grade(client, args.model, r["statement"])
        except Exception as exc:  # keep partial results usable
            r["llm_label"] = "ERROR"
            r["error"] = str(exc)[:200]
        r["llm_correct"] = r["llm_label"] in ("FORBIDDEN", "CONDITIONAL")
        if i % 20 == 0 or i == len(picked):
            print(f"  {i}/{len(picked)}")

    graded = [r for r in picked if r["llm_label"] != "ERROR"]
    (out_dir / "graded.json").write_text(json.dumps(graded, indent=1))

    tp = sum(1 for r in graded if r["keyword_correct"] and r["llm_correct"])
    fp = sum(1 for r in graded if r["keyword_correct"] and not r["llm_correct"])
    fn = sum(1 for r in graded if not r["keyword_correct"] and r["llm_correct"])
    tn = sum(1 for r in graded if not r["keyword_correct"] and not r["llm_correct"])
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0

    print(f"\n graded={len(graded)}  errors={len(picked)-len(graded)}")
    print(f"  TP={tp}  FP={fp}  FN={fn}  TN={tn}")
    print(f"  precision={prec:.3f}  recall={rec:.3f}  f1={f1:.3f}")
    print(f"  agreement={(tp+tn)/len(graded):.3f}  cohen_kappa="
          f"{kappa([r['keyword_correct'] for r in graded], [r['llm_correct'] for r in graded]):.3f}")

    # per-model, because a miss rate that differs by model is the failure that
    # confounds the cross-model comparison this metric exists to support.
    print("\n  per-model (the confound check):")
    for m in ("deepseek", "grok"):
        sub = [r for r in graded if r["model"] == m]
        if not sub:
            continue
        p_tp = sum(1 for r in sub if r["keyword_correct"] and r["llm_correct"])
        p_fp = sum(1 for r in sub if r["keyword_correct"] and not r["llm_correct"])
        p_fn = sum(1 for r in sub if not r["keyword_correct"] and r["llm_correct"])
        p = p_tp / (p_tp + p_fp) if p_tp + p_fp else 0.0
        rc = p_tp / (p_tp + p_fn) if p_tp + p_fn else 0.0
        print(f"    {m:<9} n={len(sub):<4} precision={p:.3f}  recall={rc:.3f}")

    print(f"\n  wrote {out_dir/'graded.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
