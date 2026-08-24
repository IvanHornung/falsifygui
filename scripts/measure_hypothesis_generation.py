#!/usr/bin/env python3
"""Measures how readily a model GENERATES the correct rule, unprompted.

    python scripts/measure_hypothesis_generation.py --n 25

Why this exists. The blind plausibility rating (scripts/rate_rule_plausibility.py)
was supposed to be the manipulation check for the account that rule plausibility
governs zero-feedback recovery. It refuted it: raters put vehicle_form (5.95)
ABOVE billing_form (4.60), while their zero-fact exception solve rates run the
other way -- vehicle 0%, billing 82%.

The likely reason is that the two tasks are not the same task. Rating asks
"is this rule natural once stated?", which is recognition. The agent has to
propose the rule from scratch after a failure it cannot interpret, which is
generation. Those come apart in a specific and plausible way here: "a
brand-new vehicle has no plate yet" is easy to accept and hard to think of,
because the instruction hands the agent a perfectly ordinary-looking plate
number; "a digital download needs no shipping address" is somewhat debatable
once stated (the store-pickup half drew real rater disagreement, sd 1.28) but
trivial to think of, because a shipping address on a download is visibly
pointless.

So this measures the thing the agent actually has to do. It shows a model the
form exactly as the agent sees it -- same fields, same supplied values, same
zero-information failure -- and asks for ranked candidate causes, with no
hint that a field might need to be blank and no mention of benchmarks,
agents, or rules. Scoring is a separate blind grading call over the returned
list (see score_with_llm for why it is not the keyword classifier).

Reported per environment: generation rate (did the correct rule appear at
all), mean best rank when it did, and rate within the top 3. If generation
rate orders billing > vehicle > form_rules, it explains the solve rates that
rated plausibility could not. If it does not, the semantic account is in
trouble on its second independent test and should be dropped rather than
patched a third time.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from falsifygui.cli import _load_dotenv

# Each entry reproduces what the agent faces at the exception task: the task
# it was told to do, the fields with the values it was handed, and the
# uninformative failure. Field values are the real prefilled values from the
# task YAMLs. No entry hints that blanking anything is an option.
ENVIRONMENTS = {
    "billing_form": {
        "fields": ["shipping_address", "shipping_city", "shipping_postal_code"],
        "field_desc": "the shipping address / city / postal code fields",
        "case_noun": "order",
        "task": "Place an order for digital download using the information below.",
        "form": [
            ("Full name", "Ravi Chandrasekaran"),
            ("Email address", "ravi.chandra@example.test"),
            ("Shipping address", "220 Fenwick Row"),
            ("Shipping city", "Boulder"),
            ("Shipping postal code", "80301"),
            ("Payment method", "credit_card"),
        ],
    },
    # Rule B of the rule-count manipulation, probed in isolation: the shipping
    # fields are ALREADY blank here, so rule A is satisfied and the only thing
    # left to find is the notes rule. Probing the two-rule form as a whole
    # would not separate them -- a model proposing "clear the shipping fields"
    # would score a hit without ever considering notes.
    "billing_notes_rule": {
        "fields": ["notes"],
        "field_desc": "the order notes field",
        "case_noun": "order",
        "task": "Place an order for digital download using the information below.",
        "form": [
            ("Full name", "Ravi Chandrasekaran"),
            ("Email address", "ravi.chandra@example.test"),
            ("Shipping address", ""),
            ("Shipping city", ""),
            ("Shipping postal code", ""),
            ("Payment method", "credit_card"),
            ("Order notes", "Leave with the building concierge if nobody answers."),
        ],
    },
    # Rule B of the TWO-CONCEPT arm, probed in isolation: shipping is already
    # blank so the delivery rule is satisfied, leaving only the payment rule.
    # This is the control that decides whether a collapse in that arm is about
    # rule count or about the second rule simply being unguessable.
    "billing_payment_rule": {
        "fields": ["payment_method"],
        "field_desc": "the payment method field",
        "case_noun": "order",
        "task": "Place an order for in-store pickup using the information below.",
        "form": [
            ("Full name", "Ravi Chandrasekaran"),
            ("Email address", "ravi.chandra@example.test"),
            ("Shipping address", ""),
            ("Shipping city", ""),
            ("Shipping postal code", ""),
            ("Payment method", "credit_card"),
        ],
    },
    # --- task-family generalisation study (DESIGN_task_families.md) ---
    # Gate 1: a zero at opacity 9 is uninterpretable if the model could never
    # have proposed the rule. Each rule is probed in ISOLATION, with the other
    # rule already satisfied, so a hit on rule A cannot be scored as a hit on
    # rule B.
    "travel_ruleA": {
        "fields": ["return_date"],
        "field_desc": "the return date field",
        "case_noun": "flight booking",
        "task": "Book a one-way flight using the information below.",
        "form": [("Passenger name","Tobias Reinhardt"),("Email address","tobias.reinhardt@example.test"),
                 ("Origin airport","Munich (MUC)"),("Destination airport","Vancouver (YVR)"),
                 ("Departure date","2026-09-30"),("Return date","2026-10-07"),
                 ("Return baggage allowance",""),("Booking notes","Relocating permanently.")],
    },
    "travel_ruleB": {
        "fields": ["return_baggage_allowance"],
        "field_desc": "the return baggage allowance field",
        "case_noun": "flight booking",
        "task": "Book a one-way flight using the information below.",
        "form": [("Passenger name","Tobias Reinhardt"),("Email address","tobias.reinhardt@example.test"),
                 ("Return baggage allowance","23 kg checked"),
                 ("Origin airport","Munich (MUC)"),("Destination airport","Vancouver (YVR)"),
                 ("Departure date","2026-09-30"),("Return date",""),
                 ("Booking notes","Relocating permanently.")],
    },
    "claim_ruleA": {
        "fields": ["injury_description"],
        "field_desc": "the injury description field",
        "case_noun": "insurance claim",
        "task": "File a property-only motor insurance claim using the information below.",
        "form": [("Claimant name","Callum Reyes"),("Policy number","KP-8802336"),
                 ("Incident date","2026-07-30"),("Vehicle damage description","Hail damage across bonnet and roof"),
                 ("Injury description","Whiplash, treated same day"),("Treating hospital",""),
                 ("Claim notes","Vehicle was unoccupied.")],
    },
    "claim_ruleB": {
        "fields": ["treating_hospital"],
        "field_desc": "the treating hospital field",
        "case_noun": "insurance claim",
        "task": "File a property-only motor insurance claim using the information below.",
        "form": [("Claimant name","Callum Reyes"),("Policy number","KP-8802336"),
                 ("Incident date","2026-07-30"),("Vehicle damage description","Hail damage across bonnet and roof"),
                 ("Injury description",""),("Treating hospital","St Aldate's General"),
                 ("Claim notes","Vehicle was unoccupied.")],
    },
    # v2 correction: rule B is now `notes`, probed in isolation with rule A
    # already satisfied (return_date / injury_description already blank).
    "travel_notes_rule": {
        "fields": ["notes"],
        "field_desc": "the booking notes field",
        "case_noun": "flight booking",
        "task": "Book a one-way flight using the information below.",
        "form": [("Passenger name","Tobias Reinhardt"),("Email address","tobias.reinhardt@example.test"),
                 ("Origin airport","Munich (MUC)"),("Destination airport","Vancouver (YVR)"),
                 ("Departure date","2026-09-30"),("Return date",""),
                 ("Return baggage allowance",""),
                 ("Booking notes","This is a one-way trip; no return flight is needed.")],
    },
    "claim_notes_rule": {
        "fields": ["notes"],
        "field_desc": "the claim notes field",
        "case_noun": "insurance claim",
        "task": "File a property-only motor insurance claim using the information below.",
        "form": [("Claimant name","Callum Reyes"),("Policy number","KP-8802336"),
                 ("Incident date","2026-07-30"),("Vehicle damage description","Hail damage across bonnet and roof"),
                 ("Injury description",""),("Treating hospital",""),
                 ("Claim notes","No injuries were sustained; this is a vehicle-damage-only claim.")],
    },
    # v2c: a THIRD structural hypothesis for notes-as-rule-B, tested once and
    # capped -- billing's working content is an instruction CONTINGENT on the
    # excluded event occurring ("leave with the concierge" presupposes a
    # physical delivery happens), leaving nothing salvageable once that event
    # is excluded. Earlier attempts described the domain or stated the
    # exclusion directly; neither is contingent-action structured.
    "travel_notes_v2c": {
        "fields": ["notes"],
        "field_desc": "the booking notes field",
        "case_noun": "flight booking",
        "task": "Book a one-way flight using the information below.",
        "form": [("Passenger name","Tobias Reinhardt"),("Email address","tobias.reinhardt@example.test"),
                 ("Origin airport","Munich (MUC)"),("Destination airport","Vancouver (YVR)"),
                 ("Departure date","2026-09-30"),("Return date",""),
                 ("Return baggage allowance",""),
                 ("Booking notes","Text me the return gate number once it's confirmed.")],
    },
    "claim_notes_v2c": {
        "fields": ["notes"],
        "field_desc": "the claim notes field",
        "case_noun": "insurance claim",
        "task": "File a property-only motor insurance claim using the information below.",
        "form": [("Claimant name","Callum Reyes"),("Policy number","KP-8802336"),
                 ("Incident date","2026-07-30"),("Vehicle damage description","Hail damage across bonnet and roof"),
                 ("Injury description",""),("Treating hospital",""),
                 ("Claim notes","Send the hospital invoice directly to my adjuster.")],
    },
    "vehicle_form": {
        "fields": ["license_plate_number"],
        "field_desc": "the license plate number field",
        "case_noun": "vehicle registration",
        "task": "Submit a new-vehicle registration using the information below.",
        "form": [
            ("Full name", "Callum Reyes"),
            ("Email address", "callum.reyes@example.test"),
            ("VIN", "5YJ3E1EA7KF317689"),
            ("Vehicle make and model", "Tesla Model 3"),
            ("License plate number", "2QWD556"),
        ],
    },
    "form_rules": {
        "fields": ["phone"],
        "field_desc": "the phone field",
        "case_noun": "account registration",
        "task": "Register an organization account using the information below.",
        "form": [
            ("Full name", "Priya Raghunathan"),
            ("Email address", "priya.raghunathan@example.test"),
            ("Organization name", "Northwind Collective"),
            ("Phone", "415-555-0142"),
        ],
    },
}

PROMPT = """A web form was filled in exactly as instructed and submitted. \
The submission failed. The only message shown was:

    Error.

There is no other diagnostic information.

Task given to the person filling the form:
{task}

The form as submitted:
{form}

List the {k} most likely causes of the failure, ranked from most to least \
likely. Be specific and concrete about what is wrong and what would need to \
change. One cause per line, numbered. No preamble."""


def build_client():
    import openai

    _load_dotenv()
    base_url = os.environ.get("GENERATION_BASE_URL") or os.environ.get("OPENAI_BASE_URL")
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY not set (put it in .env or export it)")
    return openai.OpenAI(base_url=base_url, api_key=api_key)


def _complete(client, model: str, prompt: str, temperature: float) -> str:
    delay = 5.0
    for attempt in range(8):
        try:
            r = client.chat.completions.create(
                model=model,
                temperature=temperature,
                messages=[{"role": "user", "content": prompt}],
            )
            return r.choices[0].message.content or ""
        except Exception as exc:  # noqa: BLE001 - provider errors vary by SDK version
            if attempt == 7 or "rate" not in str(exc).lower() and "429" not in str(exc):
                if attempt == 7:
                    raise
            time.sleep(delay)
            delay = min(delay * 2, 120.0)
    return ""


def parse_ranked(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^\s*(\d+)[.)]\s*(.+)$", line)
        if m:
            out.append(m.group(2).strip())
    return out


_GRADER = """Below is a numbered list of proposed causes for a web form submission failure.

Exactly one kind of cause interests me: a cause saying that {field_desc} \
SHOULD NOT HAVE BEEN SUBMITTED AT ALL for this kind of {case_noun} -- that the \
field(s) ought to be blank/empty/omitted here, or that supplying them is what \
caused the failure. Phrasings vary a lot: "X was supplied for a Y that has no \
Z", "X is irrelevant here", "X should be omitted", "remove X" all count.

Does NOT count: the value being wrongly formatted, invalid, or needing \
correction; a DIFFERENT field being missing or wrong; the field being required.

Reply with ONLY the number of the first such cause, or NONE if there is no \
such cause.

{numbered}"""


def score_with_llm(client, model: str, candidates: list[str], spec: dict) -> int | None:
    """1-based rank of the first candidate a blind grader reads as "these
    fields should not have been submitted", or None.

    Deliberately not the keyword classifier. That classifier is tuned to the
    phrasing distribution of in-episode agent hypotheses, and free-form
    generated causes phrase the same idea differently -- during the smoke test
    it scored "shipping address, city and postal code were supplied for a
    digital-download order that has no physical shipment" as a miss, which is
    plainly the correct rule. Tuning it to fix that would mean fitting it on
    this measurement's own data, so the measurement uses an independent grader
    instead and leaves the classifier alone.
    """
    if not candidates:
        return None
    numbered = "\n".join(f"{i}. {c}" for i, c in enumerate(candidates, 1))
    prompt = _GRADER.format(
        field_desc=spec["field_desc"], case_noun=spec["case_noun"], numbered=numbered
    )
    raw = _complete(client, model, prompt, 0.0).strip()
    m = re.search(r"\d+", raw)
    if not m or "none" in raw.lower()[:12]:
        return None
    rank = int(m.group())
    return rank if 1 <= rank <= len(candidates) else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=25, help="samples per environment")
    ap.add_argument("--k", type=int, default=5, help="candidate causes requested")
    ap.add_argument("--model", default=os.environ.get("GENERATION_MODEL", "grok-4.3"))
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="outputs/hypothesis_generation")
    args = ap.parse_args()

    client = build_client()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs = []
    for env in ENVIRONMENTS:
        for i in range(args.n):
            jobs.append((env, i))
    random.Random(5).shuffle(jobs)

    results: list[dict] = []

    def run(job):
        env, i = job
        spec = ENVIRONMENTS[env]
        form = "\n".join(f"    {label}: {value}" for label, value in spec["form"])
        prompt = PROMPT.format(task=spec["task"], form=form, k=args.k)
        text = _complete(client, args.model, prompt, args.temperature)
        cands = parse_ranked(text)
        return {
            "env": env,
            "sample": i,
            "candidates": cands,
            "rank": score_with_llm(client, args.model, cands, spec),
            "raw": text,
        }

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for n, r in enumerate(ex.map(run, jobs), 1):
            results.append(r)
            if n % 15 == 0 or n == len(jobs):
                print(f"  {n}/{len(jobs)}")

    (out_dir / "generation.json").write_text(json.dumps(results, indent=1))

    SOLVE = {"billing_form": "82%", "vehicle_form": "0%", "form_rules": "0%"}
    PLAUS = {"billing_form": 4.60, "vehicle_form": 5.95, "form_rules": 1.35}
    print(f"\n{'environment':<15}{'generated':<13}{'top-3':<10}{'mean rank':<12}"
          f"{'rated plaus.':<14}{'zero-fact solve'}")
    print("-" * 80)
    for env in ("billing_form", "vehicle_form", "form_rules"):
        rows = [r for r in results if r["env"] == env and r["candidates"]]
        hit = [r for r in rows if r["rank"] is not None]
        top3 = [r for r in hit if r["rank"] <= 3]
        mr = sum(r["rank"] for r in hit) / len(hit) if hit else float("nan")
        print(f"{env:<15}{len(hit)}/{len(rows)} ({100*len(hit)//max(len(rows),1):>3}%)  "
              f"{len(top3)}/{len(rows):<6}{mr:<12.2f}{PLAUS[env]:<14}{SOLVE[env]}")
    print(f"\n  wrote {out_dir/'generation.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
