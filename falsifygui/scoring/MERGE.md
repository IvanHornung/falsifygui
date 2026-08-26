# Merging the checkout scorer into falsifygui

Built against `IvanHornung/falsifygui @ 16ad1f7` (master, 2026-08-13).

## Why this is small

The two codebases don't overlap — they own different layers.

| layer | owner | what it is |
|---|---|---|
| interface | Ivan | BrowserGym wiring, accessibility-tree actions, environments, opacity ladder |
| agent | Ivan | ReAct loop, hypothesis records, falsification vs standard prompt |
| **scoring** | **Aaron** | compile a submitted rule to a predicate, compare over the full state space |
| task catalog | Karthik | config-driven tasks, difficulty tiers, reproducible runner |

They also measure different things, and both belong in the paper:

- `environments/*/evaluator.py` asks **did the agent complete the task**
  (a valid record exists in backend state).
- `scoring/` asks **did the agent understand the rule** (does its stated rule
  reproduce ground truth everywhere).

An agent can pass the first and fail the second. That gap is the paper.

## What this is

`falsifygui/scoring/` — 5 files, pure stdlib, **zero third-party imports**,
no dependency on either source repo. **Purely additive**: verified by diffing
the tree, no existing file is touched.

The only change from the original was decoupling. `grid_scorer` used to import
`TaskInstance` from a loader that imported the checkout repo's
`environment.TransactionRule`. `spec.py` now defines the minimum the scorer
actually needs, with `TaskInstance` as a Protocol — so the checkout benchmark's
richer task object still satisfies it structurally and neither repo imports the
other.

## Verified working on form_rules

```
grid: 96 states
  org_forbids_phone: 6 states
baseline-0: agreement 0.9375, polarity {'blocking': 0.0}
overgeneralised "no phone ever": recall 1.0 but headroom -0.125
```

That last line is the point. An agent that finds the exception but
overgeneralises it earns **carve-out recall 1.0** while scoring **worse than
doing nothing**. Recall alone calls that a win; headroom catches it.

## What you get that current metrics don't

- **`baseline_0` / `headroom`** — the score with zero experiments run, and the
  delta. Stops a near-ceiling number reading as a result.
- **`probe_coverage`** — probes landing inside each exception region, and
  probes landing exactly one field-change away (near-misses). Separates
  "never looked" from "looked and misread."
- **`recall_by_polarity`** — recall split by blocking vs permitting.

## Two things this surfaced

**1. The form task cannot answer RQ2 (direction of search).** Scoring
`form_rules` returns `recall_by_polarity = {'blocking': ...}` with no
`permitting` key. That's structural: in a form every constraint violation
*rejects* the submission, so every exception is blocking. Testing direction on
the form needs something normally rejected that becomes accepted under a
condition. Otherwise RQ2 is answerable only on checkout.

**2. Region sizes must be matched.** If blocking and permitting exceptions
cover different numbers of states, a recall difference is confounded with
rarity rather than direction. On checkout the blocking region is 8x the
permitting one — which is exactly why the size-swapped control exists. Any new
polarity pair should be built at matched size from the start.

## Next integration step (small)

`AgentDecision.hypotheses` carries a natural-language `statement`. Add an
optional machine-checkable `rulebook` field alongside it and the scorer runs on
every form episode with no other changes.

That also unlocks the cross nobody has: the agent already self-reports
`is_counterexample_test`, and `probe_coverage` independently measures whether
that probe landed in a divergent region. Crossing them asks *when an agent says
it is testing a counterexample, is it?*

## Unrelated, but time-sensitive

Ivan's `16ad1f7` adopted the step-budget fix (30 → 14) but **not** the three
settings that made the opacity result a cliff. Still in
`configs/experiment_standard_opacity_sweep.yaml`:

- no `temperature` (defaults to 0.0)
- `memory_mode: persistent` (task 2 contaminated by task 1)
- still no replicates knob anywhere; 2 tasks per opacity level

At temperature 0 with n=2 the only representable outcomes are 0, 0.5 and 1 — a
step function by construction. Running the stronger-model sweep on this config
will produce another cliff regardless of what the model does.

---

## Addendum: the adapter, and where the numbers above come from

The "Verified working on form_rules" block above was produced against a
hand-written, form-*shaped* spec -- three account types, five presence fields --
not against `configs/tasks.yaml`. It demonstrated that the scorer runs outside
checkout, which it does. It is not a measurement of this repo.

`scoring/adapters/form_rules.py` closes that gap. It builds the `RuleSpec` from
the environment's own loader, so the account types, the grid axes and the
carve-outs all come from the config:

```
grid: 80 states          (5 account types x 4 constrained fields)
  organization_exception_001: 3 states
  organization_transfer_001:  3 states
baseline-0: agreement 0.925, polarity {'blocking': 0.0}
overgeneralised "no phone ever": recall 1.0 but headroom -0.100
```

Different numbers, same finding, and this time it is a statement about
FormRules. The demo's 96 came from scoring three of the five account types plus
one unconstrained distractor field; the real config has five account types and
two exception tasks, so the grid is 80 and the carved region is split across
both exceptions.

`ground_truth_matches_evaluator` re-checks all 80 states against
`form_rules/rules.evaluate_constraints`. It reports zero disagreements, which is
the assertion worth having: the scorer's notion of "correct" is the running
app's notion of "correct" everywhere on the grid. `tests/test_scoring.py` runs
it, and derives its expectations from the config so that editing `tasks.yaml`
moves the test with it.

One consequence for the RQ2 note above. Every FormRules carve-out is declared
`blocking`, and that is the right label for the exception as a whole, but the
region is not one-directional: forbidding `phone` rejects states the apparent
rule accepted *and* requiring `organization_name` accepts states it rejected.
The polarity label is per-carve-out and declared, not derived per state, so this
does not affect the conclusion -- a form still cannot produce an exception that
only ever permits. It does mean "every exception is blocking" is about the
exception's mechanism, not about every state in its region.

The core five modules remain stdlib-only. `adapters/` is the deliberate
coupling layer and is not imported by `scoring/__init__.py`, so scoring a
rulebook still pulls in nothing from this repo.
