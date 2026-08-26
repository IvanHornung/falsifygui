# Harness nudge ablation — how much of the result is the environment, and how much is the harness?

**Status: design + predictions + falsification criteria, registered before any
episodes are generated.** Written 2026-08-25.

---

## 1. The problem this exists to answer

`falsifygui/agents/llm_agent.py` injects text into the agent's context that no
experimental condition asked for. Three nudges and two hard stops, all added to
suppress observed pathologies that were burning API calls. The one that matters
is `_RESUBMIT_LOOP_NUDGE`, appended when the last two submit-cycles each edited
the same single field:

> "…If reformatting hasn't fixed it, formatting is probably not the problem —
> consider structurally different hypotheses: the field may need to be left
> blank, a *different* field may be at fault, or the requirement may depend on
> another field's value."

Two facts make this a measurement hazard rather than an implementation detail.

**It is a paraphrase of the treatment.** `git log -S` puts the nudge and this
paragraph of `FALSIFICATION_SYSTEM_PROMPT` in the same commit (`16ad1f7`,
2026-08-18), added as a deliberate pair:

> "If a category of fix (e.g. reformatting a value) fails more than once, that
> category is itself evidence — stop retrying variations within it and generate
> at least one hypothesis of a genuinely different kind before your next
> attempt: the field's presence itself, a different field entirely, or a
> dependency on another field's value."

That paragraph is a substantial part of what makes `falsification` different
from `standard`. The nudge is condition-blind, so the harness administers part
of the treatment to the control arm.

**It names the answer.** `form_rules/feedback.py`'s module docstring states an
invariant the environment obeys scrupulously:

> "No level, at any opacity, may name or rule out a specific action an agent
> might take (e.g. 'this is not a formatting issue') -- that would be
> meta-knowledge about failure modes bleeding into the environment text
> itself, not information about the rule, and would silently advantage
> whichever condition/opacity level happens to pre-empt the agent's actual
> confusion. Facts only."

Level 4's wording was rewritten and level 5's field-name leak was fixed to
honour it. The nudge names **three** candidate repairs, and for every
`forbidden_if` task in the corpus two of them are correct: "the field may need
to be left blank" is the repair, and "the requirement may depend on another
field's value" is the rule's scope. The environment is forbidden from saying
this at opacity 0. The harness says it at opacity 9.

**It fires where the findings are, and it fires *differentially within* them.**
All figures below are printed by `scripts/nudge_table.py`, which reads
`TrajectoryStep.harness_nudges` when present and otherwise replays the firing
rule over the logged action sequence (the whole published corpus predates that
field). Over all 2,666 logged exception episodes:

| tier | episodes with >=1 `_RESUBMIT_LOOP_NUDGE` |
|---|---|
| fact tier (opacity 0-3) | 18 / 826 = 2.2% |
| zero-fact tier (opacity 4-9) | 280 / 1,820 = 15.4% |
| opacity 9 alone | 213 / 1,408 = 15.1% |

Every headline number in the paper -- the cliff (§4.1), the counterfactual
minimal pair (§4.2), the rule-count collapse (§4.3) -- is computed from the
zero-fact tier.

The 2.2% fact-tier figure is not evenly spread, and this is the part that
touches a published claim directly. §4.1's headline is "four facts vs one
fact: 20/20 vs 19/20, p = 1.000", computed from the two isolation-1 vehicle
sweeps. In those exact cells:

| | opacity 0 | opacity 3 |
|---|---|---|
| deepseek (`isolation1_vehicle_opacity_sweep`) | **0/20 nudged**, 20/20 solved | **8/20 nudged (40%)**, 20/20 solved |
| grok (`..._grok`) | **0/20 nudged**, 20/20 solved | **4/20 nudged (20%)**, 19/20 solved |

The comparison that licenses the paper's central move -- "one named fact is
worth as much as four", therefore the instrument measures a threshold rather
than a dose -- puts a zero-nudge arm against an arm where 20-40% of episodes
were handed the repair category by the harness. The op3 ceiling may be real.
It is not, on this evidence, *shown* to be real.

**The contamination is also differential across the prompting conditions**, in
the direction that manufactures a null:

```
standard       176 / 1360 (12.9%)
falsification  129 / 1306  (9.9%)      Fisher exact p = 0.0148
```

The control arm receives the treatment paraphrase **more often** than the
treatment arm does -- because `standard` agents fall into the reformat loop
more often, which is the trigger. Any true prompting effect is attenuated by
construction.

The hard stops are a smaller exposure and are handled by the same switch:
19 / 2,666 exception episodes ended in a harness-forced give-up, 11 of them via
the resubmit threshold. Small, but truncation is itself an intervention on the
outcome being measured, so the ablation removes it too rather than measuring a
partial ablation while claiming a full one.

**None of this is disclosed in `PAPER.md`.** `grep -i nudge` over the paper,
`RESULTS.md` and `HANDOFF.md` returns nothing. That is fixed in the same change
as this document, independently of what the ablation finds.

## 1a. How much could it be worth? A worst-case bound, computed before the ablation

`scripts/nudge_table.py` prints this. Assume the maximally hostile thing:
**every nudged episode that solved would have failed without the nudge.** That
is not plausible — the nudge fires on episodes that are already stuck, most of
which fail either way — but it is a hard lower bound, and a claim whose numbers
do not move under it is not at risk at all.

| dataset | claim | solved | worst case | share of solves nudged |
|---|---|---|---|---|
| ladder / cliff | §4.1 | 180/280 | 159/280 | 12% |
| minimal pair | §4.2 | 41/120 | 40/120 | 2% |
| rule-count (billing) | §4.3/4.4 | 480/624 | 477/624 | 1% |
| rule-count (vehicle port) | §4.3 | 80/120 | 72/120 | 10% |
| task-family generalisation | §4.5 | 467/520 | 461/520 | 1% |
| **zero-shot control** | **§5.4** | **18/120** | **6/120** | **67%** |
| opacity-2 replicates | §2.2 | 40/48 | 40/48 | 0% |

The paper's spine does not move:

- **§4.1's cliff.** ≥1 fact vs 0 facts is 79/80 vs 22/80, p = 8.9e-13;
  worst case 68/80 vs 17/80, p = 7.5e-13. The nudge lands preferentially on the
  *zero-fact* side of that boundary (0/40 at op0, 10/40 at op9), so it works
  against the cliff rather than manufacturing it.
- **§4.2's minimal pair.** The counterfactual arm was 12/40 and 8/40 nudged and
  solved 0 and 1 of those. The interaction is intact.
- **§4.3/4.4's rule-count family.** grok plain-vs-count 46/80 vs 65/80 and
  plain-vs-binary-progress 46/80 vs 77/80 contain **zero** nudged-and-solved
  episodes on either side. Both p-values are unchanged to the digit.
- **§4.5's task families.** `outputs/taskfamily` is 0/320 nudged and
  `outputs/travel_v3` 0/80. Entirely clean.

Three places do move, and they are what this ablation is for.

**§5.4's zero-shot control is the worst of them, by a distance.** 47.5% of its
exception episodes were nudged, and **every one of the six `vehicle_form`
zero-shot solves happened in a nudged episode** (6/6; billing 6 of 12). Under
the bound, vehicle zero-shot recovery goes to 0/40. §5.4's claim is that the
curriculum adds "a strikingly constant +40 points to billing and vehicle
alike" — a claim about the *level* of the zero-shot baseline, which is exactly
the quantity most exposed here. The nudge is a plausible substitute for the
curriculum's contrast: a cold agent that never saw the normal tasks gets told,
at the moment it is stuck, to consider that the field may need to be blank.

**§4.1's within-region null** (below) and **§4.3's vehicle port**
(23/40 → 16/40 in the standard arm) are the other two.

**A claim this document made and has to withdraw.** The first draft said
§5.6's deepseek prompting anomaly is "entangled with the harness", on the
reasoning that the nudge duplicates the escalation instruction the anomaly is
attributed to. The data says no: `outputs/rulecount_billing/deepseek/2rule` has
4 nudged episodes out of 64 and **zero** nudged-and-solved, so the nudge cannot
have caused any of the solves that make up 5/22 vs 18/22 (p = 0.000203,
unchanged under the bound). The mechanism §5.6 proposes may still be wrong, but
the harness is not why. The primary ablation cell moves accordingly (§3).

## 2. The manipulation

`FALSIFYGUI_DISABLE_NUDGES=1`, a per-process switch matching the
`FALSIFYGUI_SHOW_VIOLATION_COUNT` / `FALSIFYGUI_SHOW_PROGRESS` convention. It
suppresses all three nudge texts **and** both hard stops. Everything else is
held identical: same configs, tasks, model, prompts, horizon, memory mode,
seeds, temperature convention, success criterion, opacity rung.

Recorded in `run_manifest.json` under `harness_arm.nudges_enabled`, and
per-step in `TrajectoryStep.harness_nudges`. Unlike the feedback arms, this one
is **not** visible on the app server's `/health` — the nudges live in the agent
process, not the environment — so the manifest is the only provenance there is,
and `_assert_feedback_arm_matches` cannot catch a mis-set cell. Check manifests
before trusting a directory name.

## 3. Where to run it

Re-pointed after the §1a bound. The first draft made the deepseek rulecount
arm primary, on a suspected entanglement the existing data refutes; spending
the sweep there would have measured a cell whose numbers provably cannot move.

**Primary cell: `zeroshot_control_v2`, `vehicle_form` and `billing_form`,
opacity 9.** 67% of this dataset's solves are in nudged episodes, and all 6 of
the vehicle solves are. It carries the largest exposure in the corpus by a
factor of five, and it supports a claim about a *level* (§5.4's zero-shot
baseline, and the "+40 points" the curriculum is said to add on top of it)
rather than a difference, so there is no cancellation to save it. `form_rules`
is not run: it is 0/40 at every rung, with and without curriculum, and cannot
move down.

**Secondary cell: `grok` × `vehicle_form` × opacity 9 and opacity 3
(isolation-1).** Two rungs. Op9 asks whether the nudge inflates zero-fact
recovery on the cliff figure. Op3 asks the sharper question: §4.1's
"four facts vs one fact, 20/20 vs 19/20, p = 1.000" compares an op0 arm at
**0/40 nudged** against an op3 arm at 20–40% nudged, and under the worst-case
bound that null flips to **28/40 vs 40/40, p = 0.000185**. Opacity 0 is not
re-run: at 0/40 nudged it is already its own control.

**Not run: the deepseek rulecount arm.** Zero nudged-and-solved episodes, so
its numbers are unchanged under the bound and an ablation there has nothing to
find. Left in `CELLS` in `scripts/nudge_table.py` and as a `CELL=` option in
the runner, because a *future* claim about that family might need it — but it
is not part of this design.

2 conditions × 2 nudge arms × 5 replicates × 5 tasks = 100 episodes per
environment-rung, of which 40 are exception episodes. The existing nudges-on
cells are **not** reused as the control half: they predate `harness_nudges`
logging, so their exposure is reconstructed by replay rather than recorded.
Re-running both halves under one script keeps the comparison within-sweep.

## 4. Predictions, registered

**P1.** Removing the nudge *widens* the standard-vs-falsification gap in every
cell run. Directional: the nudge is a partial substitute for the falsification
prompt and is delivered preferentially to `standard` (12.9% vs 9.9%,
p = 0.0148), so removing it should hurt `standard` more. Demoted from primary
after §1a: the one arm where a prompting gap actually exists (§5.6, deepseek
rulecount) has zero nudged-and-solved episodes, so the effect P1 describes has
nowhere in the existing corpus to have been large. Expect it to be small; a
null is the likely outcome and is worth recording as one.

**P2.** Zero-shot `vehicle_form` recovery falls to near zero without the nudge
(the bound says at most 0/40; the prediction is that the true value is close to
it), and zero-shot `billing_form` falls but stays clearly above zero. If so,
§5.4's "constant +40 points" is measuring the nudge on the vehicle side and
must be re-stated or re-run. Zero-fact recovery falls in both conditions in the
secondary cell too. The nudge is on-its-face useful advice for this task family;
episodes that receive it are already stuck, so the effect on them should be
positive-or-nothing rather than negative.

**P3 (revised before any data; the first draft of this document asserted the
opposite and was wrong).** The original prediction was that the fact tier is
unaffected because the nudge never fires there. The logs say it fires in 28.3%
of opacity-3 exception episodes (17/60), including 40% of the deepseek cell
§4.1 quotes. So the registered prediction is instead: **op3 recovery falls
without the nudge, and op0 recovery does not** -- the asymmetry the current
data cannot rule out. If P3 holds, §4.1's "four facts vs one fact, p = 1.000"
is measuring the harness as much as the ladder and must be re-stated.

This correction is recorded rather than quietly patched, for the same reason
`designs/rule_b_sequential_discovery.md` records its own: a prediction that was
wrong before the data arrived is the cheapest kind to fix, and hiding the edit
is what would make the register-first convention worthless.

## 5. What would falsify what

- **P1 falsified** if the gap is unchanged or narrows (95% CI on the
  difference-in-differences covering 0 counts as unchanged). Expected, on the
  §1a evidence. What it would settle is that §5.1's pooling stands on its own
  merits rather than on a contaminated contrast — worth having explicitly,
  since the pooling licenses most of the analysis.
- **P2 is the one that matters.** It is the only prediction here whose
  falsification changes a published number rather than confirming a caveat.
- **P2 falsified** if zero-shot recovery is flat under ablation. That is the
  *good* outcome for the paper: it would mean the nudge is inert and the
  published rates are environment effects, not harness effects. It must be
  reported as a directly measured null, not as an assumption.
- **P3 falsified** if op3 holds its ceiling under ablation. Then §4.1 stands as
  written and the nudge exposure there was harmless. Report it either way --
  the claim currently rests on an untested assumption, and a measured null is
  not the same as never having looked.
- **P2 falsified in the other direction** — recovery *rises* without the nudge
  — would mean the nudge actively harms, most likely via the hard stop
  truncating episodes that would have recovered. Separable in the data:
  compare give-up rates and steps-taken, not just solve rates.

## 6. What this cannot conclude

This measures the nudge's influence **in two cells**. It does not license a
claim that every other cell is clean. The honest general statement, which goes
in the paper regardless of outcome, is that a harness intervention exists,
fires in ~15% of zero-fact exception episodes, is differentially distributed
across the prompting conditions, and was measured in the two cells where it
was most likely to matter.

Nor is a null here a reason to remove the disclosure. The disclosure is
warranted by the nudge existing and firing, not by it having an effect.
