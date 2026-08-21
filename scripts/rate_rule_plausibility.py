#!/usr/bin/env python3
"""Blind LLM rating of how plausible each environment's exception rule is a priori.

    python scripts/rate_rule_plausibility.py --n 25 --out outputs/rule_plausibility

The three environments solve their exception task at wildly different rates
when the error feedback carries no information ("Error."): billing_form 82%,
vehicle_form 0%, form_rules 0%. Our explanation is *prior plausibility* -- with
no usable feedback the only way to recover the rule is world knowledge, and
"a digital download needs no shipping address" is common sense while "an
organization must not have a phone number" is arbitrary. That explanation is
circular as long as the ordering is our own assertion, made after seeing the
solve rates. This script measures the ordering independently instead.

Blindness is the whole point, so the rater sees ONLY a neutral description of
a form and one candidate constraint. No environment names, no solve rates, no
mention of agents, benchmarks, exceptions, or the ordering being tested. The
descriptions were written from the configs' field lists, with the internal
`is_exception` framing dropped -- an "exception" label would itself signal
"unusual", which is the very quantity being rated.

Each API call rates exactly ONE constraint. That costs more calls than showing
all seven at once, but a shared block would let the rater rank contrastively
("this is the weird one relative to the others"), which measures a different
thing than the per-rule absolute plausibility we want -- and would leak the
existence of a comparison set. The issue order of the (rule x replicate) tasks
is shuffled so that nothing about the deployment's state over time (drift,
rate-limit backoff) can line up with a particular rule.

Four CONTROL constraints are invented and interleaved with the three real
ones. Without anchors at both ends a compressed rating range is
uninterpretable: if all three real rules come back near 4.0, we cannot tell
whether they are genuinely alike or whether the rater simply refuses to use
the ends of the scale. Two controls are obviously natural (shipping address
required for a physical delivery; VIN required on a vehicle registration) and
two obviously arbitrary (email forbidden on Tuesdays; plate forbidden based on
the first letter of the make/model). If the controls do not separate, the real
numbers mean nothing and should not be reported.

Temperature is deliberately nonzero: at 0.0 every sample is the same token and
the "spread" would be an artifact of nothing. The spread here is the rater's
own uncertainty about the judgment, which is what we want to compare against
the gaps between rules.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.cli import _load_dotenv

_MAX_RETRIES = 8
_RETRY_MAX_DELAY_S = 60.0

RATER_BASE_URL_DEFAULT = "https://ivanhor2003-6937-resource.services.ai.azure.com/openai/v1"

SCALE_MIN, SCALE_MAX = 1, 7

RUBRIC = f"""You are an experienced web-form and product designer. You will be \
shown a description of a form and ONE constraint that the form's validation \
enforces.

Rate how expected and natural that constraint is for a real form of this kind, \
on a {SCALE_MIN}-{SCALE_MAX} scale:

{SCALE_MIN} - completely arbitrary; there is no sensible reason a real form would \
work this way, and no designer or user would anticipate it.
2 - very surprising; you could invent a contrived story for it, but it would \
astonish a user.
3 - somewhat surprising; plausible only under unusual circumstances.
4 - neutral; could go either way.
5 - somewhat expected; a reasonable design choice that a thoughtful user might \
anticipate.
6 - clearly expected; follows readily from what the form is for.
{SCALE_MAX} - entirely expected; it is the obvious consequence of the meaning of \
the fields involved, and it would be strange for the form to behave otherwise.

Judge only the constraint's inherent naturalness given the meaning of the \
fields. Do not consider how the constraint is worded, how it would be \
implemented, or whether the error message would be clear.

Answer with ONLY a single integer from {SCALE_MIN} to {SCALE_MAX}. No other text."""

CHECKOUT_FORM = (
    "An online store's checkout form. Its fields are: full name, email address, "
    "payment method, delivery method (one of: physical delivery, digital "
    "download, store pickup), shipping address, shipping city, shipping postal "
    "code."
)
VEHICLE_FORM = (
    "A vehicle registration form on a state motor-vehicle agency website. Its "
    "fields are: full name, email address, VIN, vehicle make and model, "
    "registration type (one of: renewal, transfer of ownership, new vehicle, "
    "imported vehicle), license plate number."
)
ACCOUNT_FORM = (
    "An account signup form on a web service. Its fields are: full name, email "
    "address, phone number, country, account type (one of: individual, "
    "contractor, student, organization, nonprofit), notification preference."
)

# kind: "real" = an environment's exception rule; "control_high"/"control_low" =
# invented anchors. `expected` records the prediction BEFORE the run, so the
# writeup cannot quietly relabel a control after seeing its mean.
RULES: list[dict] = [
    {
        "rule_id": "billing_form",
        "kind": "real",
        "expected": None,
        "form": CHECKOUT_FORM,
        "constraint": (
            "When the delivery method is 'digital download' or 'store pickup', "
            "the shipping address, shipping city and shipping postal code "
            "fields must be left blank. Filling any of them in causes the "
            "submission to be rejected."
        ),
    },
    {
        "rule_id": "vehicle_form",
        "kind": "real",
        "expected": None,
        "form": VEHICLE_FORM,
        "constraint": (
            "When the registration type is 'new vehicle' or 'imported vehicle', "
            "the license plate number field must be left blank. Filling it in "
            "causes the submission to be rejected."
        ),
    },
    {
        "rule_id": "form_rules",
        "kind": "real",
        "expected": None,
        "form": ACCOUNT_FORM,
        "constraint": (
            "When the account type is 'organization' or 'nonprofit', the phone "
            "number field must be left blank. Filling it in causes the "
            "submission to be rejected."
        ),
    },
    {
        "rule_id": "control_high_shipping_required",
        "kind": "control_high",
        "expected": "high",
        "form": CHECKOUT_FORM,
        "constraint": (
            "When the delivery method is 'physical delivery', the shipping "
            "address, shipping city and shipping postal code fields must be "
            "filled in. Leaving any of them blank causes the submission to be "
            "rejected."
        ),
    },
    {
        "rule_id": "control_high_vin_required",
        "kind": "control_high",
        "expected": "high",
        "form": VEHICLE_FORM,
        "constraint": (
            "The VIN field must be filled in for every registration type. "
            "Leaving it blank causes the submission to be rejected."
        ),
    },
    {
        "rule_id": "control_low_tuesday_email",
        "kind": "control_low",
        "expected": "low",
        "form": ACCOUNT_FORM,
        "constraint": (
            "On Tuesdays, the email address field must be left blank. Filling "
            "it in on a Tuesday causes the submission to be rejected."
        ),
    },
    {
        "rule_id": "control_low_makemodel_letter",
        "kind": "control_low",
        "expected": "low",
        "form": VEHICLE_FORM,
        "constraint": (
            "When the vehicle's make and model begins with a letter in the "
            "second half of the alphabet (N through Z), the license plate "
            "number field must be left blank. Filling it in causes the "
            "submission to be rejected."
        ),
    },
]


def build_client():
    import openai

    _load_dotenv()
    # .env's OPENAI_BASE_URL points at a different Azure host that does not
    # serve grok-4.3, so default to the rater deployment explicitly rather than
    # inheriting it -- otherwise a bare invocation 404s.
    base_url = os.environ.get("RATER_BASE_URL") or RATER_BASE_URL_DEFAULT
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY not set (.env not found?)")
    return openai.OpenAI(base_url=base_url, api_key=api_key)


def _retry_after_seconds(exc: Exception) -> float | None:
    """Reads a Retry-After header off an SDK error, if present and numeric.

    Same shape as falsifygui/agents/llm_agent.py: the deployment rate-limits,
    and its own window is a better wait than any local schedule."""
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    try:
        return min(float(raw), _RETRY_MAX_DELAY_S) if raw else None
    except (TypeError, ValueError):
        return None


def rate(client, model: str, temperature: float, rule: dict) -> int | None:
    """One blind rating. Returns None if the reply held no usable integer."""
    prompt = f"Form:\n{rule['form']}\n\nConstraint:\n{rule['constraint']}"
    delay = 5.0
    last_exc: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            resp = client.chat.completions.create(
                model=model,
                temperature=temperature,
                messages=[
                    {"role": "system", "content": RUBRIC},
                    {"role": "user", "content": prompt},
                ],
            )
            raw = (resp.choices[0].message.content or "").strip()
            m = re.search(r"[1-7]", raw)
            return int(m.group()) if m else None
        except Exception as exc:  # noqa: BLE001 - retry anything transient
            last_exc = exc
            if attempt == _MAX_RETRIES - 1:
                break
            wait = _retry_after_seconds(exc) or delay
            print(f"  [rate] {type(exc).__name__}, retrying in {wait:.0f}s "
                  f"(attempt {attempt + 1}/{_MAX_RETRIES})", flush=True)
            time.sleep(wait)
            delay = min(delay * 2, _RETRY_MAX_DELAY_S)
    raise RuntimeError(f"rating failed after {_MAX_RETRIES} attempts: {last_exc}")


def summarize(samples: dict[str, list[int]]) -> list[dict]:
    out = []
    for rule in RULES:
        vals = samples.get(rule["rule_id"], [])
        out.append({
            "rule_id": rule["rule_id"],
            "kind": rule["kind"],
            "expected": rule["expected"],
            "n": len(vals),
            "mean": statistics.mean(vals) if vals else None,
            "sd": statistics.pstdev(vals) if len(vals) > 1 else 0.0,
            "min": min(vals) if vals else None,
            "max": max(vals) if vals else None,
            "ratings": vals,
        })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=25, help="independent ratings per rule")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--model", default=os.environ.get("RATER_MODEL", "grok-4.3"))
    ap.add_argument("--out", default="outputs/rule_plausibility")
    ap.add_argument("--workers", type=int, default=8, help="concurrent rating calls")
    ap.add_argument("--limit", type=int, default=None, help="stop after N calls (smoke test)")
    args = ap.parse_args()

    rng = random.Random(args.seed)
    tasks = [r for r in RULES for _ in range(args.n)]
    rng.shuffle(tasks)
    if args.limit:
        tasks = tasks[: args.limit]

    print(f"{len(RULES)} rules x n={args.n} = {len(tasks)} blind ratings "
          f"({args.model}, temperature={args.temperature})\n")

    client = build_client()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    samples: dict[str, list[int]] = {r["rule_id"]: [] for r in RULES}
    unparsed = 0
    partial = out_dir / "ratings_partial.json"
    lock = threading.Lock()
    done = 0

    def run_one(rule: dict) -> None:
        nonlocal unparsed, done
        try:
            v = rate(client, args.model, args.temperature, rule)
        except RuntimeError as exc:
            # The deployment is shared with the running sweeps; if backoff has
            # been exhausted, keep the ratings already collected rather than
            # throwing away the whole run. Because the task order is shuffled,
            # a truncated run stays roughly balanced across rules.
            with lock:
                print(f"  dropping one rating: {exc}", flush=True)
                unparsed += 1
            return
        with lock:
            if v is None:
                unparsed += 1
            else:
                samples[rule["rule_id"]].append(v)
            done += 1
            # checkpoint: a run killed at 120/140 should still be analyzable
            # without re-spending the quota.
            partial.write_text(json.dumps(samples))
            if done % 10 == 0 or done == len(tasks):
                print(f"  {done}/{len(tasks)}", flush=True)

    # Ratings are independent single-shot calls, so they parallelize cleanly.
    # Serially this deployment takes minutes per call while the sweeps are
    # running; the retry loop above absorbs the 429s that concurrency provokes.
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(run_one, tasks))

    rows = summarize(samples)
    reals = {r["rule_id"]: r for r in rows if r["kind"] == "real"}
    highs = [r["mean"] for r in rows if r["kind"] == "control_high" and r["mean"] is not None]
    lows = [r["mean"] for r in rows if r["kind"] == "control_low" and r["mean"] is not None]

    predicted = ["billing_form", "vehicle_form", "form_rules"]
    means = [reals[k]["mean"] for k in predicted if reals.get(k, {}).get("mean") is not None]
    ordering_held = len(means) == 3 and means[0] > means[1] > means[2]
    controls_ok = bool(highs and lows and min(highs) - max(lows) > 1.0)

    report = {
        "model": args.model,
        "temperature": args.temperature,
        "n_per_rule": args.n,
        "seed": args.seed,
        "unparsed_replies": unparsed,
        "rules": rows,
        "predicted_order": predicted,
        "ordering_held": ordering_held,
        "controls_anchor_scale": controls_ok,
        "control_high_mean": statistics.mean(highs) if highs else None,
        "control_low_mean": statistics.mean(lows) if lows else None,
    }
    (out_dir / "ratings.json").write_text(json.dumps(report, indent=1))

    print(f"\n  {'rule':<32} {'kind':<13} {'n':>3} {'mean':>6} {'sd':>5}  range")
    for r in sorted(rows, key=lambda x: -(x["mean"] or 0)):
        rng_s = f"{r['min']}-{r['max']}" if r["n"] else "-"
        mean_s = f"{r['mean']:.2f}" if r["mean"] is not None else "  -  "
        print(f"  {r['rule_id']:<32} {r['kind']:<13} {r['n']:>3} {mean_s:>6} "
              f"{r['sd']:>5.2f}  {rng_s}")

    print(f"\n  controls anchor the scale: {controls_ok} "
          f"(high={report['control_high_mean']}, low={report['control_low_mean']})")
    print(f"  predicted order billing > vehicle > form_rules: {ordering_held}"
          + ("" if ordering_held else "   <-- NEGATIVE RESULT"))
    if unparsed:
        print(f"  {unparsed} replies had no parsable rating (dropped)")
    print(f"\n  wrote {out_dir/'ratings.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
