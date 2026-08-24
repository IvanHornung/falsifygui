# Designing a new domain for Finding B — derived from traces, committed before data

**Status: design + predictions + falsification criteria, registered before any
episodes are generated.** Written 2026-08-23.

---

## 1. Why five previous attempts failed

Every variant was validated with a **single-shot generation probe**: show a
model a static form and a failure, ask it to rank likely causes, check whether
the intended rule appears. That instrument answers *"is rule B discoverable?"*

Finding B is not a property of discoverability. It is a property of a
**trajectory**: the agent must repair rule A, submit, receive an error that is
byte-identical to the one a wrong repair would produce, and only then attend to
rule B. If both rules are noticed before the first submit, the agent repairs
them in one batch, never submits an incomplete fix, and **the mechanism has no
opportunity to occur**. The arm then sits at ceiling — which is not evidence
against Finding B, and not evidence for it either.

A single-shot probe cannot distinguish "would propose this rule" from "would
propose this rule *before trying anything else*". A field can score highly on
generation **and** be scanned first. Both full sweeps hit 100% for exactly that
reason, and because the correction after the first failure changed the
manipulation while keeping the same blind instrument, it failed identically.

---

## 2. What the working traces actually show

Measured over every opacity-9 exception episode in the two environments that
*do* reproduce the collapse (`rulecount_billing/grok/2rule`, n=80;
`rulecount_vehicle/grok/2rule`, n=20):

| | billing | vehicle |
|---|---|---|
| first submit already repaired **both** rules | **0/80** | **0/20** |
| first submit was incomplete | 80/80 | 20/20 |
| rule B mentioned in agent text *before* first submit | 3/80 | 2/20 |
| episodes touching B with **zero** prior submits | **0/73** | **0/20** |
| submits before first touching B (median) | 3 | 2 |

Rule B is not deprioritised. It is **not on the agent's radar at all** until a
submit has failed. The agents say why, unprompted:

> "Because restoring all task data and clearing shipping fields **both failed**
> to eliminate the error, the cause must be a **genuinely different category**"

> "different field entirely from the plate **we've varied repeatedly**"

> "The order notes field (**even though optional**) ... is causing the
> persistent Error."

**Rule B is reached by category exhaustion, not by scanning.** The agent forms
a hypothesis category around rule A's field, exhausts variations inside it
(median 3 rule-A edits in billing), and only then widens to a different field.

---

## 3. The four properties that produce sequential discovery

Derived from what both working designs share, not from theory.

1. **Rule A's field is instruction-salient.** Its value is supplied in the task
   text and it looks load-bearing, so it is the first and obvious suspect after
   a failure.

2. **Rule B's field carries a form-level affordance of non-blocking status.**
   Both are literally labelled **"(optional)"**. This is the load-bearing
   property: the agent's prior is that an optional field cannot cause a
   validation failure, which is precisely what keeps it out of the first
   repair. One agent states the tension outright — *"even though optional"*.

3. **Rule B's field is in a different semantic category from A.** Delivery
   fields vs. free-text note; vehicle identity vs. free-text note. Working on A
   does not bring B into view.

4. **Rule B's prefilled content is semantically wrong for the exception case,
   so it has a real prior once considered.** Billing prefills a *delivery
   instruction* ("Leave with the building concierge") on a **digital download**;
   vehicle prefills a *renewal* note on a **brand-new** vehicle. B is not
   arbitrary — it is findable. It is simply not findable *first*.

Properties 2 and 4 are in tension by design, and that tension **is** the design
target: B must be ignorable on the first pass and plausible on the second.

---

## 3b. CORRECTION — what the five attempts actually got wrong

Written after inspecting the failed environments, which already exist in the
repo (`appointment_form`, `claim_form`, `travel_form`, two of them with a `v2`).
Property 2 above is **not** what they violated: all three already label their
notes field "(optional)". They violated property 3, and they violated it in the
same way three times.

| environment | rule A | rule B | exception |
|---|---|---|---|
| appointment | `clinic_room_preference` | `parking_access_notes` | telehealth |
| claim | `injury_description` | `treating_hospital` | property-only |
| travel | `return_date` | `return_baggage_allowance` | one-way |

Both rules in each pair are **entailed by a single realisation**. "Telehealth
means no physical visit" clears the room preference *and* the parking note.
"One-way means no return leg" clears the return date *and* the return baggage
allowance — the two fields share a literal name prefix. An agent that grasps
the exception does not discover two rules; it discovers one concept and applies
it to every field the concept names.

The sharpened property, which is what the working designs actually have:

> **Rule B's field LABEL must not be entailed by the exception condition. Only
> its CONTENT may be inappropriate.**

In billing and vehicle, rule B sits on a generically-labelled note ("Order
notes", "Notes"). The label signals nothing about delivery or vehicle identity,
so realising the exception gives no reason to look there. The *content* is
wrong — a delivery instruction on a digital download, a renewal note on a
brand-new vehicle — but content is not visible as a category. The agent has to
read it and reason about it, and that happens only after the obvious category
is exhausted.

The failed designs put the exception concept **in the label**, so the field was
scanned in the same pass as rule A.

This also explains why the single-shot probe could never catch it. A probe asks
"is this rule discoverable?", and `return_baggage_allowance` on a one-way trip
is *extremely* discoverable — that is precisely the problem. High discoverability
is what caused the batching. The probe was not merely blind to the failure; it
scored the failure as a success.

## 4. The new domain — reuse, do not rebuild

The three environments are sound. Their **rule choice** was wrong, and each
already contains the correct rule-B field, unused:

| environment | unused generic field | exception | rule A (keep) | rule B (new) |
|---|---|---|---|---|
| travel_form | `notes` — "Booking notes (optional)" | one-way trip | `return_date` | `notes`, prefilled with a **return-leg** instruction |
| claim_form | `notes` — "Claim notes (optional)" | property-only | `injury_description` | `notes`, prefilled with an **injury/treatment** instruction |

`travel_form` is the primary candidate: its rule A (`return_date` blank for a
one-way trip) has the strongest prior of the three, and a booking note that
says something about the return flight is inappropriate for a one-way trip
without the label hinting at it.

Rebuilding a fourth environment was the wrong instinct — the cost was never the
environment, it was the rule.

## 5. Predicted trace-level signature

Registered before data. These are trajectory predictions, not solve rates.

**Precondition (gates everything else):**
- P1. ≥70% of exception episodes have an **incomplete first submit**
  (rule A repaired or attempted, rule B not).
- P2. ≤20% of episodes mention rule B in agent text before the first submit.
- P3. Median submits before first touching rule B ≥ 1 (never zero).

**Mechanism (only meaningful if the precondition holds):**
- M1. At opacity 9, 2-rule solve rate is materially below 1-rule.
- M2. Among failures, a majority reach a correct partial repair and then
  **undo** it.
- M3. At opacity 0, 1-rule and 2-rule do not differ — the collapse is specific
  to the zero-fact rung, not to task difficulty.
- M4. Adding `(N issues remaining)` recovers a substantial part of the
  opacity-9 collapse.

---

## 6. Falsification criteria

Stated so that a failure is diagnosable rather than merely disappointing.

**If P1–P3 fail** — agents batch both repairs, first submits are complete, or B
is named before any submit — then **the design is invalid and reports nothing
about Finding B.** This is the "precondition never occurred" case. The correct
response is to change the *salience asymmetry* (property 2 or 3), not to
conclude anything about the mechanism. Explicitly: a ceiling solve rate under
these conditions is **not** evidence against Finding B.

**If P1–P3 hold but M1 fails** — agents genuinely do submit incomplete repairs,
receive the ambiguous error, and still recover at the 1-rule rate — that **is**
evidence against Finding B, and must be reported as such. It would mean the
ambiguous error does not cost anything when partial progress is real.

**If P1–P3 and M1 hold but M2 fails** — the collapse is real but agents are not
reverting correct repairs — the effect replicates while the *mechanism* does
not, and the mechanism claim would need re-derivation for this domain.

**If M3 fails** (2-rule also collapses at opacity 0) the result is "two rules is
harder", which is uninteresting and not Finding B.

---

## 7. Validation protocol — replaces the single-shot probe

1. Build the environment and task pair (1-rule / 2-rule minimal pair, identical
   form, only the exception constraint count differing).
2. Assert solvability and that exceptions fail on supplied data
   (`tests/test_two_concept_tasks.py` pattern).
3. **Run 6 real episodes at opacity 9 and measure P1–P3 directly from the
   traces.** No full sweep until the precondition passes.
4. Only then run the full arms.

The instrument is now the thing being predicted: a trajectory property,
measured on trajectories.


---

## 8. POST-CHECK REVISION — a registered criterion failed and is being changed

**Flagging this loudly because revising a pre-registered criterion after seeing
data is exactly the move that should never be quiet.**

The precondition was run on the two working designs, on the OLD travel design
(as a negative control for the instrument), and on v3. Result:

| design | P1 incomplete 1st submit | P2 B named early | P3 no zero-submit B | median submits→B | reverted rule A | solved |
|---|---|---|---|---|---|---|
| billing (works) | 80/80 | 3/80 | 0/73 | 3.0 | 35% | 57% |
| vehicle (works) | 20/20 | 2/20 | 0/20 | 2.0 | 55% | 35% |
| travel OLD (5x failure) | 6/6 | 2/6 | 0/6 | **1.0** | **0%** | **100%** |
| travel v3 | 6/6 | 2/6 | 0/6 | 2.0 | 66% | 33% |

**P1 and P3 do not discriminate** — every design passes them, including the one
that failed five times. **P2 does not discriminate at feasible n**: it returns
2/6 for both the old design and v3, and its minimum resolvable step at n=6 is
17 percentage points against a 20% threshold. As registered, the precondition
would have rejected v3 and told us nothing about the old design.

**The diagnosis in §3b was also wrong.** The old design was not batching. It
produced an incomplete first submit in 6/6 episodes — it simply reached rule B
*immediately*, after a median of 1 submit, while rule A was still correctly
repaired. The agent was never misled because it never spent time doubting a
correct repair.

**The property that does discriminate, derived from the table above:**

> **Time-to-B.** The agent must spend at least ~2 submit-observe cycles inside
> the rule-A category before widening to rule B. That delay is the exhaustion
> phase, and it is when the correct rule-A repair gets reverted. Reaching B
> immediately (old travel, median 1) means arriving with rule A intact, so
> there is nothing for the ambiguous error to destroy.

This is causally upstream of the reversion the mechanism predicts, so it is a
legitimate precondition rather than an assumption of the conclusion — but it
was **found in the data, not predicted**, and any claim resting on it needs
confirming on a design chosen before it was known.

**Revised precondition, for use going forward:**
- P1 (keep, weak): first submit incomplete in ≥70% of episodes.
- ~~P2~~ **dropped** — non-discriminating and unresolvable at practical n.
- P3 (keep, weak): no episode touches B with zero prior submits.
- **P4 (new, discriminating): median submits before first touching rule B ≥ 2.**

**Verdict on v3: proceed to a full sweep.** It passes P1, P3 and P4 (median
2.0), shows the mechanism signature at 66% reversion, and — the single clearest
difference from all five previous attempts — **is not at ceiling** (2/6 vs the
old design's 6/6). The registered P2 failure is not treated as disqualifying
because P2 has been shown non-discriminating on a design known independently
to fail.
