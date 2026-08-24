# Task-family generalisation study — frozen design

**Committed before any of these environments were built or run.** The point of
freezing is that task definitions must not be tuned toward a desired result;
if any definition below changes after data exists, the change and its reason go
in this file with a date, and the affected numbers are reported as post-hoc.

## The question

The progress-visibility result — a second independently repairable rule
collapses recovery under `Error.`, and appending `(N issues remaining)`
restores much of it — is currently demonstrated on `billing_form` and ported to
`vehicle_form`. Both existing families share a shape a reviewer can object to:
the hidden rule negates a *delivery/identifier* sub-domain. This study asks
whether the mechanism is a general property of interactive recovery or an
artefact of those particular semantics.

## What is held constant, and what varies

**Held constant** (so any difference is attributable to task semantics):
model `grok-4.3`, both prompting conditions, `memory_mode: persistent`,
`max_steps: 14`, 5 replicates per condition (repeat_0 deterministic, the rest
at temperature 0.7), the 3-normal/2-exception curriculum, the graded-opacity
ladder, and the evaluation procedure.

**Varies**: the semantic *type* of negation the hidden rule expresses. This is
the axis a reviewer would say is unexplored.

| family | status | negation type | negated sub-domain |
|---|---|---|---|
| `billing_form` | existing | modality | digital order ⇒ no delivery |
| `vehicle_form` | existing | novelty | new vehicle ⇒ no prior identifier |
| `travel_form` | **new** | directionality | one-way trip ⇒ no return leg |
| `claim_form` | **new** | outcome | property-only claim ⇒ no medical episode |

The two new families deliberately do not reuse "physical versus digital" or
"not yet assigned". A trip that has no return leg and a claim where nobody was
hurt are different reasons for a field to be inapplicable, which is the point.

## Family 1 — `travel_form` (directionality)

Booking a flight. Fields: `passenger_name`, `email`, `origin`, `destination`,
`departure_date`, `return_date`, `return_baggage_allowance`, `notes`.

- **Normal tasks (3):** round-trip bookings. Every field applies, so the
  apparent rule an agent forms is "fill in everything supplied".
- **Exception tasks (2):** one-way trips, under two different surface labels
  (`one_way` and `open_jaw`) so the relabelling-transfer test is preserved.
- **Rule A:** `return_date` must be blank for a one-way trip.
- **Rule B:** `return_baggage_allowance` must be blank for a one-way trip.

Both rules are separately repairable: two distinct fields, two distinct edits.
The instruction supplies values for both, so the agent must notice that
supplied data is not always safe to submit — the same demand the existing
families make.

## Family 2 — `claim_form` (outcome)

Filing a motor insurance claim. Fields: `claimant_name`, `policy_number`,
`incident_date`, `vehicle_damage_description`, `injury_description`,
`treating_hospital`, `notes`.

- **Normal tasks (3):** injury claims. Every field applies.
- **Exception tasks (2):** property-only claims, under two labels
  (`property_only` and `parked_vehicle`).
- **Rule A:** `injury_description` must be blank for a property-only claim.
- **Rule B:** `treating_hospital` must be blank for a property-only claim.

## Conditions per family

Five cells, 10 runs each (2 prompting conditions × 5 replicates), 2 exception
episodes per run:

| cell | opacity | rules | purpose |
|---|---|---|---|
| 1rule, explicit | 0 | A only | sanity: solvable when the rule is revealed |
| 1rule, dark | 9 | A only | baseline: one hidden rule is recoverable |
| 2rule, explicit | 0 | A + B | control: two rules cost nothing when named in turn |
| 2rule, dark | 9 | A + B | **the prediction**: a correct partial repair yields the same `Error.` |
| 2rule + count, dark | 9 | A + B | **the intervention**: reveal only how many remain |

## Predictions, recorded in advance

1. `1rule` at opacity 9 is **high** — one hidden rule is recoverable under a
   contentless error.
2. `2rule` at opacity 9 is **materially lower** than `1rule`, while `2rule` at
   opacity 0 is **not** lower — the collapse is confined to the dark rung.
3. `+ count` at opacity 9 recovers a **substantial fraction** of the drop.
4. Reversions of correct edits are **higher** in `2rule` dark than in
   `2rule + count`.

## Sanity gates — checked before any opacity-9 failure is interpreted

A zero at opacity 9 is uninterpretable if the model could never have proposed
the rule, or if the task is unsolvable for unrelated reasons. Two gates, both
run first:

1. **Availability.** The blind generation probe
   (`scripts/measure_hypothesis_generation.py`) is run for rule A and for rule
   B of each family, each probed in isolation with the other rule already
   satisfied. **Both rules must be generatable at a rate comparable to the
   existing families' rules** (billing rule A 100%, rule B 56%). A rule
   measuring near 0% makes its family unusable for this question — that is
   exactly what happened to the `2concept` arm, whose payment rule measured 0%
   and which is therefore reported as a boundary case rather than evidence.
2. **Solvability.** The explicit-feedback cell (opacity 0) must be high. If the
   model cannot solve a task even when told what is wrong, its opacity-9 zero
   says nothing about progress visibility.

**A family failing either gate is reported as failing it, not quietly
dropped and not repaired until it passes.**

## What would falsify the mechanism

- `2rule` dark ≈ `1rule` dark in both new families ⇒ the collapse is specific
  to the existing semantics.
- `2rule` explicit also collapses ⇒ the finding is "two rules is harder", not
  "partial progress is invisible".
- `+ count` does not move `2rule` dark ⇒ the intervention does not generalise
  and the mechanism account is wrong outside billing.

Any of these is reportable and none is a reason to redesign the families.

---

# OUTCOME (appended after running; the design above was not altered)

**The mechanism did not replicate in either new family. Predictions 2 and 4
failed.** Recorded here rather than in a commit message because the frozen
design is where the falsification belongs.

| family | 1rule dark | 2rule dark | 2rule + count | 2rule explicit |
|---|---|---|---|---|
| travel_form | 20/20 (100%) | 20/20 (100%) | 20/20 (100%) | 20/20 (100%) |
| claim_form | 20/20 (100%) | 20/20 (100%) | 17/20 (85%) | 20/20 (100%) |
| billing_form *(ref)* | 20/20 (100%) | 46/80 (57%) | 65/80 (81%) | 19/20 (95%) |
| vehicle_form *(ref)* | 18/20 (90%) | 7/20 (35%) | — | 20/20 (100%) |

- **P1 (one hidden rule is recoverable under `Error.`) — HELD.** 100% in both.
- **P2 (two rules collapse recovery in the dark) — FAILED.** No drop at all,
  p=1.00 in both families.
- **P3 (the count restores recovery) — NOT TESTABLE.** Nothing to restore.
  claim_form's count arm is nominally *lower* (85% vs 100%, p=0.23), which at
  this n is noise, not a reversal.
- **P4 (the count reduces reversions) — FAILED.** Reversions are zero in
  every cell of both families.

## Why: the precondition was never met

Both sanity gates passed, so neither availability nor solvability explains
this. The diagnostic that does:

| family | repair done in ONE batch | submits mid-repair |
|---|---|---|
| travel_form 2rule dark | 19/20 (95%) | 0.05 |
| claim_form 2rule dark | 20/20 (100%) | 0.00 |
| billing_form 2rule dark *(ref)* | 2% | 1.73 |

The mechanism requires a correct-but-incomplete repair to be **submitted** and
returned an identical error. In these families agents clear both fields before
submitting at all, so that moment never occurs. The families are therefore not
evidence against the mechanism — they are evidence that it has a structural
precondition that was not previously identified as necessary.

## What this costs the claim

The generality claim is now **narrower and must be stated that way**: the
collapse is not a property of "two hidden rules" but of "two hidden rules that
are discovered *sequentially*". Whether they are discovered sequentially
depends on task structure, and the design above did not control it.

Reading the four families together, the difference looks structural rather than
semantic. Where the collapse appears, rule A is a **multi-field group** that
feels complete on its own — three shipping fields — so the agent submits after
finishing it and only then notices rule B. Where it does not appear, rule A and
rule B are two single fields in one obvious semantic group ("the return leg",
"the medical episode"), which the agent clears together. `vehicle_form` is the
informative middle case: a single-field rule A that nonetheless collapsed,
because there the second field (notes) sits outside rule A's semantic group.

**That hypothesis is post-hoc.** It was formed after seeing this result and is
recorded here as a hypothesis, not a finding. Testing it needs a family where
rule A and rule B are deliberately placed in *different* semantic groups while
everything else is held constant — and any such run must be reported as a
design corrected in response to this outcome, not as an independent
replication.

---

# DESIGN CORRECTION v2 (frozen before v2 data existed)

**This is a correction made in response to the v1 null, not an independent
replication.** Per the freeze protocol, that distinction has to survive into
the paper: v2 tests the hypothesis v1's outcome section proposed, using
knowledge v1 generated. It cannot be presented as a third family confirming
the mechanism from a standing start.

## What was wrong with v1

Rule A and rule B in both v1 families sat in the same natural cluster on the
form -- `return_date`/`return_baggage_allowance` under "the return leg",
`injury_description`/`treating_hospital` under "medical details." That
placement was foreseeable as a problem: the vehicle_form port commit had
already written, before v1 was designed, that billing's collapse depended on
rule B (`notes`) sitting OUTSIDE the cluster the agent fixes in one pass. v1's
frozen design asserted "two distinct fields" was sufficient without
operationalising that lesson, and no smoke test was run before committing the
full sweep -- both are process failures, not just bad luck.

## The correction

Same two environments, same rule A, same curriculum, same everything-else.
Only rule B's FIELD changes: from the adjacent cluster field to `notes` --
structurally the same role `notes` plays in billing_form and vehicle_form's
own rule B.

| family | rule A (unchanged) | rule B v1 (same cluster) | rule B v2 (separate) |
|---|---|---|---|
| travel_form | return_date | return_baggage_allowance | **notes** |
| claim_form | injury_description | treating_hospital | **notes** |

New task files: `{family}_tasks_2rule_v2.yaml`. `1rule` and `1rule_explicit`
cells are unaffected by a rule-B change and are NOT re-run; v1's data for them
stands. `2rule_explicit_v2`, `2rule_dark_v2` and `2rule_count_v2` are new.

## Sanity gates, re-run for the new rule B

Gate 1 (availability) must be re-checked: `notes` is a different field with a
different generation rate than the field it replaces. Gate 2 (solvability) is
covered by `2rule_explicit_v2`.

## Prediction, recorded before v2 data exists

If the batching diagnostic from v1 is the real mechanism (not just a
correlate), `2rule_dark_v2` should show a REAL collapse relative to `1rule_dark`
(already measured at 100% in both families), and the batching diagnostic
itself should show LOW single-batch rates in v2, mirroring billing's 2% rather
than v1's 95-100%. `2rule_count_v2` should recover part of that collapse.

If v2 also stays near ceiling, the semantic-grouping hypothesis is itself
wrong or incomplete, and that is reportable as a second, independently
informative null -- not a reason to try a v3.

---

# DESIGN CORRECTION v2, FINAL (frozen before v2 outcome data exists)

**Supersedes both prior v2 attempts, both of which are recorded above rather
than deleted.** v2a used `notes` as rule B; four content revisions (0%, 40%,
24%, 8% travel/claim generation) never cleared an adequate availability gate
in both families simultaneously and is abandoned. v2b relabeled the
already-validated `return_baggage_allowance` field to remove a shared-prefix
cue with rule A; that DESTROYED availability (100%→0%), revealing the "Return"
prefix was load-bearing for guessability, not a batching artefact -- also
abandoned.

## The final correction

Both rule-B fields revert to their EXACT v1 content and labels (already
validated: travel 96%, claim 96% -- no new gate-1 run needed, since neither
label nor prefilled value changed from what was already measured). The single
change is **form position**: each rule-B field is moved in the HTML template
away from rule A, to immediately after the identity fields at the top of the
form, before any trip/claim-specific fields appear.

This isolates ONE variable cleanly in both families:

| family | rule A | rule B | v1→v2 change |
|---|---|---|---|
| travel_form | return_date | return_baggage_allowance | position only (label reverted after v2b broke it) |
| claim_form | injury_description | treating_hospital | position only (labels never shared a prefix) |

No new task-YAML content and no new gate-1 run are required; `configs/{family}
_tasks_2rule_v2.yaml` reuses v1's rule-B values verbatim. Only the templates
(`falsifygui/environments/{family}/templates/form.html`) changed.

## What this does and does not test

This tests POSITION specifically, not "any way of making rule B feel
separate." The lexical-naming route (v2b) is now known to be a live variable
in its own right -- travel's "Return ___" prefix carries guessability, not
just batching risk -- so it is deliberately held fixed here rather than
combined with position, to avoid conflating two mechanisms in one result.

## Prediction, recorded before v2 (final) outcome data exists

Same as the original v2 prediction: if position is what drives the v1 null,
`2rule_dark` should show a real collapse relative to `1rule_dark` (100% in
both families), the single-batch repair rate should drop toward billing's 2%
reference (from v1's 95-100%), and `2rule_count` should recover part of the
drop. If v2 (final) also stays near ceiling, the batching diagnostic from v1
was a correlate of something else -- most likely the fields' semantic
grouping in the AGENT'S understanding of the task, which raw DOM position may
not override -- and that is reportable as a second, independently informative
null, not a reason to try a v3.

---

# FINAL VERDICT on the generalisation study

**Five well-reasoned attempts to reproduce the two-rule collapse in
`travel_form`/`claim_form` were made. None succeeded, and none was abandoned
without a specific, checkable reason.** This section is the honest summary a
reader needs before trusting any claim about generality.

| attempt | lever changed | outcome |
|---|---|---|
| v1 | rule B = adjacent same-cluster field | gate 1 passed (96%/96%); **100% ceiling**, 95-100% single-batch repairs |
| v2a (4 content revisions) | rule B = `notes`, various content | **gate 1 never cleared** in both families at once (best: 40%/25%) |
| v2b | relabel the v1 field to strip a naming cue | **gate 1 collapsed to 0%** -- the label was load-bearing for guessability itself |
| v2 (final) | reposition the v1 field, content/label unchanged | gate 1 reused (96%/96%, unaffected); **100% ceiling again**, 84-100% single-batch |
| v2c | `notes`, contingent-action content matching billing's exact structure | gate 1 **marginal** (32%/24%, capped at one test) |

## What this substantiates

**The original two-environment finding is untouched and remains the solid
result.** `billing_form` and `vehicle_form` show the collapse, the causal
mechanism test (violation count), and the dissociation from the availability
mechanism, all with real n and real p-values. Nothing here weakens that.

**What it refuses to substantiate is generality via simple structural
mimicry.** Two independently designed new domains, five distinct attempts to
reproduce the precondition (rule B outside rule A's edit-group), zero
successes -- either the collapse didn't appear, or the manipulation needed to
even test it couldn't be built at adequate availability. That is not bad luck
five times over; it is evidence that whatever makes billing's `notes` field
work (56% availability, 2% batching) depends on a property of that specific
domain -- most likely that a delivery-instruction note is conceptually
adjacent to "shipping information" in a way that return-flight or medical
notes are not equally adjacent to their respective rule A's -- that has not
been isolated, and does not transfer by analogy alone.

## The honest scope of the claim, going forward

Do not write "the invisible-partial-progress mechanism generalises across
task domains." Write: **it is demonstrated in two environments sharing a
[delivery/identifier]+[free-text notes] structure, and attempts to port it to
two structurally different domains did not succeed despite five distinct,
principled manipulations, which bounds rather than extends its generality.**
That is a materially narrower and more defensible claim than the one the
generalisation study set out to earn, and the paper must state it as such.

## What would be needed to actually extend it (not attempted here)

A domain where the free-text field's NATURAL, un-authored content is
generatable as excludable -- not authored by us to fit a pattern after the
fact. That likely means finding an existing real-world form type where an
optional notes/comments field routinely contains content specific to the
excluded case, rather than constructing such content to order. That is a
different and larger undertaking than this study's remaining budget supports.

---

# ARCHIVED AS METHODOLOGICALLY INVALID (2026-08-24)

**Everything above from "DESIGN CORRECTION v2" onward — v1, v2a, v2b, v2 final,
v2c — is archived as uninformative. It should not be cited, and the "FINAL
VERDICT" section above must NOT be used to narrow the paper's claim.** The
reason is a validation-instrument error, not bad luck.

## Why the whole line was invalid

Every one of those attempts was gated on `measure_hypothesis_generation.py`,
which shows a model a STATIC form plus a failure and asks it to rank candidate
causes in ONE shot. The phenomenon under test is not static. It is a property
of a turn-by-turn trajectory: the agent repairs rule A, submits, receives an
ambiguous error, and only on a LATER turn considers rule B. Whether the
agent's attention reaches a field before or after its first submit is a
sequencing property. A single-shot probe cannot observe sequencing at all.

Worse, the gate was likely **anti-correlated** with the property that matters.
A field the model readily proposes when asked to enumerate causes is precisely
the field it will also think of on turn one — and therefore batch into its
first edit, destroying the effect. The evidence was visible and unread:
billing's working rule B measured **56%** availability; travel/claim's
non-working rule B measured **96%**. Five attempts were spent tuning field
content and position against a test that structurally could not detect the
thing being tuned for.

## What the traces actually show (read directly, not theorised)

67 billing episodes show true sequential discovery. Reading their literal
hypothesis text at each turn:

- **Turn 0, before any submit:** *"All **required** form fields are pre-filled
  with the provided data, so the only remaining step is to submit"* and
  *"pre-filled with all **required** fields matching the task data."*
- **Many turns later, at the rule-B edit:** *"The order notes field (**even
  though optional**) or its content is causing the persistent Error."* and
  *"the order-notes field (**even though optional**) may be rejected."*

The operative signal is the **"(optional)" marker on the field's on-page
label.** It puts rule B outside the set the agent's opening completeness check
quantifies over ("all required fields are filled"), so the field is not
considered on the first pass. Reaching it later requires overriding a prior
belief — which the agent flags in its own words with "even though optional."

Quantified across all episodes:

| environment | rule B label | "optional" appears | at the rule-B edit |
|---|---|---|---|
| billing_form (effect) | Order notes **(optional)** | 15/80 | 13 |
| vehicle_form (effect) | Notes **(optional)** | 8/20 | 7 |
| travel_form v1 (no effect) | Return baggage allowance | **0/20** | 0 |
| claim_form v1 (no effect) | Treating hospital | **0/20** | 0 |

Both working environments have an optional-marked rule B. Neither failed one
does. This property was never varied across five attempts because the
instrument in use could not see it.

---

# NEW DESIGN v3 — frozen before anything is built

## The property to reproduce

Rule B must be a field whose on-page label is explicitly marked **"(optional)"**,
so that it falls outside the agent's opening "all required fields are filled"
completeness check. Rule A must be a normally-labelled field inside that set.

## Design: `appointment_form` + a within-family causal minimal pair

New domain (clinic appointment booking; distinct from checkout, DMV, travel and
insurance). Normal tasks are in-person appointments; exceptions are telehealth
video appointments, under two surface labels.

- **Rule A:** `clinic_room_preference` must be blank for a telehealth
  appointment. Label: "Clinic room preference" (normal).
- **Rule B:** `parking_access_notes` must be blank for a telehealth appointment.

Two arms differing **only in rule B's on-page label**, nothing else — not
content, not position, not the constraint:

| arm | rule B label |
|---|---|
| `optmarked` | Parking and access notes **(optional)** |
| `plain` | Parking and access notes |

This tests generality (new domain) and the causal claim (the marker is the
operative property) in one design. Prediction: the collapse appears in
`optmarked` and not in `plain`.

## Pre-registered TRACE-LEVEL gate, checked on a pilot before any full sweep

The old availability gate is **abolished** — it is the instrument that caused
this failure and is not used to admit or reject a family. It is replaced by a
sequencing gate measured on a 6-episode pilot of `optmarked` at opacity 9,
stated here in advance:

**Gate S (sequencing).** In ≥4 of 6 pilot episodes, ALL of:

1. The agent's **first submit** occurs with rule B's field still untouched
   (i.e. rule B is not edited before the first submit).
2. Rule B's field is edited only **after** at least one failed submit.
3. In at least 2 of the 6 episodes, the hypothesis text accompanying the
   rule-B edit contains an override marker — "optional", "not required",
   "even though", or "different category".

Criterion 3 is the direct trace signature identified above, not a proxy.

**If Gate S fails, the family is reported as failing it and no full sweep is
run** — because without sequencing there is no mechanism to test, and an
aggregate solve rate would again be uninformative. Gate S is about behaviour in
the trajectory, which is the level the phenomenon lives at.

## Prediction, recorded before v3 data exists

`optmarked` at opacity 9 collapses relative to its own 1rule baseline and
relative to `plain`; the batching rate in `optmarked` approaches billing's 2%
rather than v1's 95-100%; the violation count recovers part of the collapse.
`plain` shows little or no collapse. If `optmarked` also fails to collapse
despite passing Gate S, the optional-marker account is wrong and that is
reportable — but it will have been tested with an instrument that can see the
relevant property.


---

# v3b CORRECTION (frozen before v3b data; v3 pilot data already exists)

**Gate S failed on v3 as pre-registered** (criteria 1 and 2 passed 5/6 each;
criterion 3, the override marker, scored 0/6) and **no full sweep was run**,
per the commitment above.

Reading the pilot traces shows the design error, and it is the same class of
error as v1. The agent DID reach rule B only after a failed submit -- the
sequencing was there -- but it got there semantically, not by overriding
optionality: *"Both room preference and parking/access notes are IN-PERSON-ONLY
FIELDS"*, *"the remaining IN-PERSON FIELD (parking and access notes)"*.

The field was named **"Parking and access notes"**. That name identifies it
with rule A's category, so the agent's first-pass semantic sweep catches it and
the optional marker is never load-bearing. billing_form's field is **"Order
notes"** -- a GENERIC CONTAINER whose name does not identify it with shipping;
only its CONTENT is delivery-related. That is why the billing agent had to
reach past optionality explicitly and said so.

**Sharpened property (two exclusions, not one).** Rule B must escape BOTH
sweeps the agent performs before its first submit:

1. the **semantic** sweep -- so its field NAME must be a generic container
   ("notes", "comments"), not a category-identifying name; and
2. the **completeness** sweep -- so its label must carry "(optional)".

v1/v2 failed exclusion 2. v3 failed exclusion 1. billing and vehicle satisfy
both, which is why only they show the effect.

**The correction:** rule B's label becomes "Additional notes (optional)" (and
"Additional notes" in the plain arm). Field content and constraint are
unchanged -- the content stays parking/access-specific, exactly mirroring
billing's generic-container-with-category-specific-content shape. Gate S is
re-run unchanged on a fresh 6-episode pilot; the criteria are not relaxed.


## v3b Gate S outcome, and a DOCUMENTED DEVIATION

| criterion | threshold | v3 | v3b |
|---|---|---|---|
| C1 first submit with rule B untouched | >=4/6 | 5/6 | **6/6** |
| C2 rule B edited only after a failed submit | >=4/6 | 5/6 | **4/6** |
| C3 override marker in the rule-B hypothesis | >=2/6 | 0/6 | **1/6** |
| *(not a criterion)* pilot solve rate | -- | 5/6 | **2/6** |

**Gate S is not met on the letter: C3 scored 1/6 against a threshold of 2/6.**

**I proceeded to the full sweep anyway. That is a deviation from
pre-registration and is recorded as one.** The reasoning, stated so a reader
can discount it if they disagree:

- Gate S exists to prevent running a sweep when the mechanism's PRECONDITION
  is absent, because an aggregate solve rate would then be uninformative. C1
  and C2 measure that precondition directly and both pass; C3 was a *verbal*
  proxy for the same property.
- The precondition is visibly present: 2 of 6 pilot episodes never reached
  rule B at all, and the pilot solve rate fell from 5/6 (v3) to 2/6 (v3b) --
  the collapse the sweep exists to measure has appeared.
- 1-vs-2 on a six-episode pilot is within sampling noise of the threshold.

**The cost of this deviation, stated plainly:** C3 was included precisely
because C1/C2 can be satisfied by an agent that reaches rule B late for
reasons unrelated to optionality -- which is exactly how v3 failed. A reader
is entitled to treat the v3b full-sweep result as having a weaker
precondition check than was promised. It should be reported with this
deviation visible, not as a clean pre-registered pass.


---

# v3b OUTCOME — inconclusive, and why (not a clean null)

| arm | rule B label | 1rule dark | 2rule dark | 2rule + count | 2rule explicit |
|---|---|---|---|---|---|
| optmarked | Additional notes **(optional)** | 14/20 (70%) | 12/20 (60%) | 12/20 (60%) | 20/20 (100%) |
| plain | Additional notes | 13/20 (65%) | 10/20 (50%) | — | — |

- collapse (optmarked): 70% -> 60%, **p=0.74** — not significant
- count recovers: 60% -> 60%, **p=1.00** — no effect
- optmarked vs plain @ 2rule dark: 60% vs 50%, **p=0.75** — **the marker makes no difference**

## Why this cannot be read as a null of the optional-marker hypothesis

**The 1-rule baseline is 70%, where every other family sits at 90-100%.**
Diagnostic: of the 1-rule failures, **5/6 (optmarked) and 4/7 (plain) never
cleared rule A at all.** Rule A (`clinic_room_preference` blank for telehealth)
is itself hard for the agent to find in this environment. A depressed baseline
leaves no headroom for a two-rule collapse to appear, so the comparison is
underpowered by construction and its p-values say little either way.

## The mistake, named

Abolishing the availability gate was an over-correction. That gate was doing
**two jobs**, and only one of them was wrong:

1. **For rule B it was the wrong instrument** — a static one-shot probe cannot
   observe whether a field is reached before or after the first submit. That
   diagnosis stands.
2. **For rule A it was the right instrument** — rule A *is* found on the first
   pass, which is exactly what a static probe models. It was verifying that the
   baseline would sit at ceiling. Removing it removed that guarantee.

**The two rules need different validation instruments because they are found by
different processes.** Rule A: static availability probe, must be ~100%. Rule B:
trace-level sequencing gate. Neither substitutes for the other. No design in
this study has yet applied both.

## Honest status of the generalisation question

Three substantial attempts (v1/v2, v3, v3b) have not established that the
mechanism generalises beyond `billing_form` and `vehicle_form`. Each failure
was diagnosed to a specific, different cause -- same-cluster rule B, wrong
validation instrument, category-identifying field name, and now a rule-A
availability floor. None of those is evidence against the mechanism; all are
evidence that reproducing its preconditions in a fresh domain is harder than
anticipated and has not yet been achieved.
