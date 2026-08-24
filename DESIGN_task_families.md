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
