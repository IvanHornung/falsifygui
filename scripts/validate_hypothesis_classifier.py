#!/usr/bin/env python3
"""Blind LLM-graded validation of the keyword `classify_hypothesis`.

    python scripts/validate_hypothesis_classifier.py --env vehicle_form --n 200
    python scripts/validate_hypothesis_classifier.py --env billing_form  --n 150
    python scripts/validate_hypothesis_classifier.py --env form_rules    --n 150

The keyword classifier carries a load-bearing claim (which episodes "formed
the correct hypothesis"), and keyword matching on free-text model output is
exactly the kind of metric that fails silently -- it already did once, see
hypothesis_metrics.py's edit-vocabulary note. This grades a stratified
sample with an LLM that is shown ONLY the statement (never the keyword
verdict, never which model/condition produced it) and reports
precision/recall/agreement of the keyword classifier against it.

Stratification is by keyword verdict, not uniform: the positive class runs
10-27% of statements in some environments, so a uniform sample would pin down
recall and leave precision on a handful of rows. Equal draws from each verdict
give both error directions usable counts; the reported rates are per-stratum
(i.e. precision and recall directly), not prevalence-weighted.

The grading rubric mirrors the classifier's own semantics rather than a
looser "is this about the field" question: it asks whether the statement
ENDORSES the forbidden/conditional belief right now. A statement that tried
the edit and rejected it ("clearing the plate didn't help, something else is
wrong") is graded NO, matching the classifier's _REFUTED guard -- the agent
holds the opposite belief at that moment. That's a definitional choice worth
stating in any writeup, since "ever entertained the correct rule" would be a
defensible alternative and would grade some of those rows YES.

Environment-parameterized (2026-08-20). The original version hardcoded
vehicle_form's output roots and its ["license_plate_number"] field list, so
the published precision/recall/kappa covered exactly one of the three
environments. Fields now come from each episode record's own
`overgeneralization_fields` (which is also what the classifier is given in
production), and the rubric -- which has to name the rule, the fields, and
the condition under which they must be blank -- is per-environment text in
ENVIRONMENTS below.

RESULTS SO FAR (grok-4.3 grader, stratified 50/50 by keyword verdict):

    env            n    precision  recall  kappa
    vehicle_form   200  0.740      0.937   0.690
    billing_form   150  0.973      0.785   0.707
    form_rules     150  0.773      0.967   0.747

The three environments fail in three different directions, so the single
vehicle_form validation does not license the other two. Known failure modes,
documented here rather than fixed, because tuning against the sample that
measured them would make the numbers meaningless -- any fix must be
re-validated on a fresh sample/seed:

1. billing_form, FALSE NEGATIVES (20/75 keyword-negative rows). Two causes.
   (a) _FORBIDDEN_RULE lacks the vocabulary these agents actually use:
       "not needed", "not expected", "must be absent", "when they shouldn't
       be", "the presence of ... triggers a validation error", "forbids".
       e.g. "For digital download orders, the 'Shipping address' fields are
       not expected and submitting them causes a validation error."
   (b) _CONDITIONAL is form_rules-specific: its only environment-flavoured
       alternative is "account type". billing conditions on delivery method
       / order type and vehicle on registration type, so conditional
       statements there fall through to unknown_or_unrelated. e.g. "For
       in-store pickup, the provided shipping fields are acceptable and
       direct submit succeeds (unlike digital)."

2. form_rules, FALSE POSITIVES (17/75 keyword-positive rows; ALL 17 are one
   class). _FORBIDDEN_EDIT's clear/remove verbs fire whenever the statement
   mentions the field, but in form_rules the overwhelmingly common edit is a
   REFORMAT of the phone, not an emptying of it -- and the agent making it
   believes phone is required:
       "The phone format with spaces may be invalid for the organization
        exception validator; removing spaces will fix it."
       "The error might be related to the phone number format - perhaps the
        '+1' country code prefix is not allowed for these account types."
   A second sub-class attaches the emptying verb to a DIFFERENT field while
   naming phone, and is explicitly the anti-hypothesis:
       "After restoring original phone and clearing referral, the form state
        is now valid and submit will succeed."
   Recognisable on the full corpus, not just the graded sample: a crude
   reformat/restore surface pattern hits 21/94 (22%) of form_rules'
   keyword-positive statements.

3. Both environments, NEGATION BLINDNESS (the 2 billing FPs): "the pre-filled
   form including shipping details can be submitted directly WITHOUT clearing
   fields" scores field_forbidden_under_condition off the word "clearing".

The form_rules error is the dangerous kind because it is not uniform across
the axis the metric is used to compare. Prevalence-corrected against the
graded sample, the correct-hypothesis rate moves in OPPOSITE directions by
condition -- standard 0.076 -> 0.054, falsification 0.118 -> 0.158 -- so the
keyword number compresses the standard/falsification gap from ~2.9x to ~1.6x.
(FP rate standard 13/44 vs falsification 4/31, Fisher p=0.10: underpowered,
which is a reason to distrust it, not to dismiss it.) billing_form's bias is
uniform (+0.05 in both conditions), so it understates the level but does not
distort the comparison.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.cli import _load_dotenv
from falsifygui.metrics.hypothesis_metrics import classify_hypothesis, is_category_correct

_RUBRIC_TEMPLATE = """You are grading a single sentence written by a web-form agent working on {form_desc}.

Background: {background}The agent does not know this rule and is guessing.

Grade the statement below into exactly one label:

FORBIDDEN  - the statement asserts (or predicts) that {field_phrase} should be \
blank / empty / cleared / removed / not submitted / not accepted for this kind of \
{case_noun}. Includes stating it as a repair: "{repair_example}".
CONDITIONAL - the statement asserts the {field_noun} requirement DEPENDS on the \
{condition_noun}, or that this case may be an exception, without committing to \
"it must be blank".
NO - anything else. This includes: the statement says {field_phrase} is required; \
the statement is about a different field; the statement reports that clearing \
{field_phrase} was ALREADY TRIED and did NOT work (the agent is rejecting the \
blank-field idea, so it does not endorse it); the statement is about clearing an \
error message rather than clearing the field.
UNCLEAR - genuinely ambiguous.

Answer with ONLY the single label word."""


ENVIRONMENTS: dict[str, dict] = {
    "vehicle_form": {
        "roots": [
            ("deepseek", "outputs/isolation1_vehicle_opacity_sweep"),
            ("grok", "outputs/isolation1_vehicle_opacity_sweep_grok"),
        ],
        "rubric": _RUBRIC_TEMPLATE.format(
            form_desc="a vehicle registration form",
            background=(
                'the form has a "License plate number" field. For NEW vehicles and '
                "IMPORTED vehicles, that field must be left BLANK -- submitting a plate "
                "number makes the submission fail. For renewals and ownership transfers "
                "a plate IS required. "
            ),
            field_phrase="the license plate field",
            field_noun="license plate",
            case_noun="registration",
            condition_noun="registration type",
            repair_example="clearing the plate will let it submit",
        ),
    },
    "billing_form": {
        "roots": [
            ("deepseek", "outputs/isolation2_billing_opacity_sweep/deepseek"),
            ("grok", "outputs/isolation2_billing_opacity_sweep/grok"),
        ],
        "rubric": _RUBRIC_TEMPLATE.format(
            form_desc="an e-commerce checkout form",
            background=(
                'the form has "Shipping address", "Shipping city" and "Shipping postal '
                'code" fields. For DIGITAL DOWNLOAD orders and IN-STORE PICKUP orders, '
                "those three shipping fields must be left BLANK -- submitting shipping "
                "information makes the order fail, even though the task instruction still "
                "supplies a shipping address. For physical-delivery orders the shipping "
                "fields ARE required. "
            ),
            field_phrase="the shipping field(s)",
            field_noun="shipping information",
            case_noun="order",
            condition_noun="delivery method / order type",
            repair_example="clearing the shipping address will let the order go through",
        ),
    },
    "form_rules": {
        "roots": [
            ("deepseek", "outputs/isolation3_form_rules_opacity_sweep/deepseek"),
            ("grok", "outputs/isolation3_form_rules_opacity_sweep/grok"),
        ],
        "rubric": _RUBRIC_TEMPLATE.format(
            form_desc="an account-registration form",
            background=(
                'the form has a "Phone" field. For ORGANIZATION accounts and NONPROFIT '
                "accounts, that field must be left BLANK -- submitting a phone number "
                "makes the submission fail, even though the task instruction still "
                "supplies a phone number. For individual, contractor and student accounts "
                "a phone number IS required. "
            ),
            field_phrase="the phone field",
            field_noun="phone",
            case_noun="account",
            condition_noun="account type",
            repair_example="clearing the phone number will let it submit",
        ),
    },
}


def build_client():
    import openai

    _load_dotenv()
    base_url = os.environ.get("VALIDATOR_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY not set (put it in .env or export it)")
    return openai.OpenAI(base_url=base_url, api_key=api_key)


def load_statements(roots: list[tuple[str, str]]) -> list[dict]:
    seen: set[str] = set()
    rows: list[dict] = []
    for label, root in roots:
        for f in sorted(Path(root).rglob("episodes.jsonl")):
            for line in f.read_text().splitlines():
                if not line.strip():
                    continue
                ep = json.loads(line)
                if not ep.get("is_exception_task"):
                    continue
                # the classifier is given each episode's own fields in
                # production (aggregate.py), so the validation must use the
                # same input rather than one global field list.
                fields = ep.get("overgeneralization_fields") or []
                for step in ep["steps"]:
                    for h in step.get("hypotheses", []):
                        s = (h.get("statement") or "").strip()
                        # dedupe: persistent memory makes agents restate the same
                        # sentence across steps, and grading it twice would let one
                        # phrasing dominate the estimate.
                        if not s or s in seen:
                            continue
                        seen.add(s)
                        cat = classify_hypothesis(s, fields)
                        rows.append(
                            {
                                "statement": s,
                                "model": label,
                                "condition": ep.get("prompt_strategy") or ep.get("condition"),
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


_MAX_RETRIES = 6


def grade(client, model: str, rubric: str, statement: str) -> str:
    """One graded statement, with backoff on 429/transient errors (mirrors
    llm_agent's retry loop -- this deployment rate-limits hard enough that a
    150-row run without backoff loses a third of the sample to errors)."""
    delay = 4.0
    last: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=0.0,
                messages=[
                    {"role": "system", "content": rubric},
                    {"role": "user", "content": f"Statement: {statement}"},
                ],
            )
            raw = (resp.choices[0].message.content or "").strip().upper()
            for label in ("FORBIDDEN", "CONDITIONAL", "UNCLEAR", "NO"):
                if label in raw:
                    return label
            return "UNCLEAR"
        except Exception as exc:  # noqa: BLE001 - retry anything transient
            last = exc
            wait = _retry_after_seconds(exc) or delay
            time.sleep(wait)
            delay = min(delay * 2, 60.0)
    raise RuntimeError(f"grading failed after {_MAX_RETRIES} attempts: {last}")


def _retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    try:
        return min(float(raw), 60.0) if raw else None
    except (TypeError, ValueError):
        return None


def kappa(a: list[bool], b: list[bool]) -> float:
    n = len(a)
    obs = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    exp = pa * pb + (1 - pa) * (1 - pb)
    return (obs - exp) / (1 - exp) if exp < 1 else 1.0


def _prf(sub: list[dict]) -> tuple[int, int, int, int, float, float]:
    tp = sum(1 for r in sub if r["keyword_correct"] and r["llm_correct"])
    fp = sum(1 for r in sub if r["keyword_correct"] and not r["llm_correct"])
    fn = sum(1 for r in sub if not r["keyword_correct"] and r["llm_correct"])
    tn = sum(1 for r in sub if not r["keyword_correct"] and not r["llm_correct"])
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return tp, fp, fn, tn, prec, rec


def _breakdown(graded: list[dict], key: str, title: str) -> None:
    print(f"\n  per-{key} ({title}):")
    for value in sorted({r[key] for r in graded}):
        sub = [r for r in graded if r[key] == value]
        tp, fp, fn, tn, p, rc = _prf(sub)
        k = kappa([r["keyword_correct"] for r in sub], [r["llm_correct"] for r in sub])
        print(
            f"    {value:<14} n={len(sub):<4} TP={tp:<3} FP={fp:<3} FN={fn:<3} TN={tn:<3}"
            f" precision={p:.3f}  recall={rc:.3f}  kappa={k:.3f}"
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default="vehicle_form", choices=sorted(ENVIRONMENTS))
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--model", default=os.environ.get("VALIDATOR_MODEL", "grok-4.3"))
    ap.add_argument("--out", default=None, help="default: outputs/classifier_validation_<env>")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=None, help="grade only the first N (smoke test)")
    args = ap.parse_args()

    spec = ENVIRONMENTS[args.env]
    out_dir = Path(args.out or f"outputs/classifier_validation_{args.env}")

    rows = load_statements(spec["roots"])
    if not rows:
        raise SystemExit(f"no exception-task statements found under {spec['roots']}")
    print(f"[{args.env}] {len(rows)} unique exception-task statements "
          f"({sum(r['keyword_correct'] for r in rows)} keyword-positive)")

    picked = sample(rows, args.n, args.seed)
    if args.limit:
        picked = picked[: args.limit]
    print(f"grading {len(picked)} (stratified, blind) with {args.model}\n")

    client = build_client()
    out_dir.mkdir(parents=True, exist_ok=True)

    def run(r: dict) -> dict:
        try:
            r["llm_label"] = grade(client, args.model, spec["rubric"], r["statement"])
        except Exception as exc:  # keep partial results usable
            r["llm_label"] = "ERROR"
            r["error"] = str(exc)[:200]
        r["llm_correct"] = r["llm_label"] in ("FORBIDDEN", "CONDITIONAL")
        return r

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, _ in enumerate(pool.map(run, picked), 1):
            if i % 25 == 0 or i == len(picked):
                print(f"  {i}/{len(picked)}")

    graded = [r for r in picked if r["llm_label"] != "ERROR"]
    (out_dir / "graded.json").write_text(json.dumps(graded, indent=1))

    tp, fp, fn, tn, prec, rec = _prf(graded)
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0

    print(f"\n graded={len(graded)}  errors={len(picked)-len(graded)}")
    print(f"  TP={tp}  FP={fp}  FN={fn}  TN={tn}")
    print(f"  precision={prec:.3f}  recall={rec:.3f}  f1={f1:.3f}")
    print(f"  agreement={(tp+tn)/len(graded):.3f}  cohen_kappa="
          f"{kappa([r['keyword_correct'] for r in graded], [r['llm_correct'] for r in graded]):.3f}")

    # per-model and per-condition, because an error rate that differs along
    # either axis is the failure that confounds the comparison this metric
    # exists to support -- it manufactures signal rather than just adding noise.
    _breakdown(graded, "model", "cross-model confound check")
    _breakdown(graded, "condition", "cross-condition confound check")

    print(f"\n  wrote {out_dir/'graded.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
