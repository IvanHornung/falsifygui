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

## 4. The new domain

**Clinic appointment booking — "Northgate Clinic".** Chosen because it supports
two rules from genuinely different domains, each with a real-world prior.

Fields: `patient_name`, `email`, `date_of_birth`, `insurance_policy_number`,
`arrival_notes (optional)`.

Curriculum: three in-person consultations (normal), then two **telehealth
self-pay** appointments (exception).

- **Rule A — `insurance_policy_number` must be blank for self-pay.**
  Instruction-salient (a policy number is supplied), different category
  (billing identity), real prior: self-pay means no insurer.
- **Rule B — `arrival_notes` must be blank for telehealth.** Labelled
  "(optional)", prefilled with *"Please collect a parking permit from
  reception on arrival."* — meaningless for a video appointment. Real prior,
  different category, non-blocking affordance.

This satisfies all four properties without reusing a notes-field trick from an
existing environment: the prefilled content is a **physical-arrival**
instruction, and the exception is that the appointment is **not physical**.

---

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
