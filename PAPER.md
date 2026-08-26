# PAPER.md — everything needed to write the paper

**Audience: a writing agent or collaborator with no prior exposure to this
project.** This file is self-contained. Read it end to end before writing
anything; it is long because the alternative is reconstructing the reasoning
from the commit history and 4,174 episode logs.

**Target venue.** Evaluation of Interactive Agents @ NeurIPS 2026, deadline
**Aug 29 AoE**, 4-page short paper (~2,500 words), **non-archival** — so
submitting here does not burn the work for a later venue. That matters: it
lowers the cost of a slightly ambitious framing.

**The other files, and their jobs:**

| file | what it is | trust it for |
|---|---|---|
| `RESULTS.md` | **generated** by `scripts/report_all_results.py` from `outputs/` | every number. If a figure here disagrees with it, RESULTS.md wins. |
| `HANDOFF.md` | hand-written decisions, rejections, cautions | why things are the way they are |
| `figures/CAPTIONS.md` | generated alongside the figures | draft captions, numerically exact |
| `KICKOFF.md` | prompt for a fresh session | working style, calibration |
| `designs/binary_progress_feedback.md` | pre-registration for the headline result | predictions made BEFORE the data existed — read before writing about §4.4a so you don't retrofit the prediction |
| `README.md` | **stale** — still advertises the abandoned framing | nothing. Fixing it is an open task. |

---

# 1. The one-paragraph version

**As of 2026-08-25, this is the headline version — read this, not an older
cached summary.** An agent does several similar web-form tasks and infers a
rule from the pattern ("a license plate is always required"). Then it hits a
task where the rule is conditional and its inferred version fails ("a
brand-new vehicle has no plate yet, so the field must be blank"). Calling the
resulting failure message "uninformative" hides that it can fail the agent
two structurally different ways, and the paper's job is to pull them apart:
**(A) the agent never arrives at a viable repair hypothesis at all**, or
**(B) it does generate and execute a viable repair, but the environment's
response makes that correct-but-incomplete fix indistinguishable from a
useless edit**, so the agent reads its own progress as disconfirmation and
reverts it. We control, on a graded opacity ladder, how much the failure
message says, and show (A) and (B) have different signatures and different
fixes. (A) is demonstrated by a byte-identical minimal pair whose rule is
counter-to-prior; feedback cannot rescue it, because there is no plausible
rule for the feedback to confirm. (B) is the headline: telling the agent
only whether its last submission improved — `Error. (progress made)` /
`Error. (no progress)`, revealing no field, rule, action, or count — takes
recovery from 46/80 to 77/80 (96%) on a task where naming one violation-count
at a time already helps (65/80) but this one-bit signal does BETTER, an
outcome not predicted in advance. **The supported claim is narrow: the SIGN
of a latent-state transition can be sufficient for recovery; a richer
absolute count is not necessary, and in this setting a minimal truthful
signal outperformed one.** That is not "more information hurts" — no claim
that broad was tested.

---

# 2. The story

This matters for the paper because **two of the most reportable results are
things that went wrong**, and because the framing changed twice. A writing
agent that does not know the history will present the work as tidier than it
was and lose the parts reviewers find most credible.

### 2.1 What the project was originally about

The repo is called `falsifygui`. The original question was whether
**falsification-oriented prompting** — instructing an agent to state
hypotheses and actively seek to disconfirm them — improves recovery from an
overgeneralized rule, versus ordinary task-solving instructions. Every
config still carries `condition: standard | falsification` for this reason.

**That question is dead, twice over.**

1. **The framing is occupied.** Two 2026 papers own it, both verified
   directly by fetching their arXiv pages:
   - *FalsifyBench: Evaluating Inductive Reasoning in LLMs with Rule
     Discovery Games* — Bertolazzi, Tentori & Bernardi, arXiv:2606.04751,
     June 2026. Wason 2-4-6-style; finds negative testing drives success.
   - *Failing to Falsify: Evaluating and Mitigating Confirmation Bias in
     Language Models* — Jhaveri, GX-Chen, Sucholutsky & Choi,
     arXiv:2604.02485, April 2026. Eleven models; debiasing prompts lift rule
     discovery 42% → 56%.
2. **The manipulation is inert here.** Across seven arms, both models, every
   environment, `standard` vs `falsification` never reaches p<0.05 (all
   p≥0.35; `RESULTS.md` §"Prompting condition"). This is what licenses
   pooling the two conditions everywhere else in the analysis, and it is
   worth one honest sentence in the paper rather than a quiet omission.

**Do not name the paper after falsification. Do not lead with it.** Cite both
papers as related work — neither varies feedback informativeness nor prior
availability, so they are neighbours, not competitors.

### 2.2 Four claims made and retracted

Every one was caught by a control that could reasonably have been skipped,
and each looked like a finding right up until the control ran. One was
published before being caught.

1. **"Falsification prompting beats standard prompting"** (0/20 vs 6/20).
   Fell to a keyword classifier that recognised the rule stated *as a rule*
   ("must be blank") but not stated *as a repair* ("clearing the plate will
   let it submit") — and missed it at **different rates per model** (24.5% vs
   10.3%), so the measurement error was correlated with the very comparison
   being made. The tell: only 0–6% of episodes that *solved* the task were
   credited with ever forming a correct hypothesis. That number has to be
   near 100% — you cannot blank exactly the right field 49 times by accident.
   After the fix it was 92–100%.
2. **"The effect doesn't replicate on a stronger model."** Wrong in the
   opposite direction: hypothesis formation was at **ceiling** (82% in both
   conditions), so there was no headroom for any prompting effect to appear.
   Four follow-up nulls were later found to have **10% statistical power**.
3. **"Rule plausibility governs zero-feedback recovery."** Refuted by its own
   blind manipulation check — see §5.2. Kept in the paper as a negative
   control, which is more useful than the positive result would have been.
4. **"vehicle_form scores 0% at opacity 9."** **Published** in an artifact
   before being caught. A glob read one model's arm because the two arms are
   *sibling directories* and only one carries a model name in its path. True
   value: 27% pooled, 55% on grok. Every path is now declared in a registry
   (`scripts/opacity_table.py`), never globbed.

A fifth prediction — that the `vehicle_form` rule-count port would **not**
collapse — was stated in advance and came out wrong. It is recorded rather
than retracted, because writing it down beforehand is what made the
distinction between "the mechanism survives" and "my guess about this
environment was wrong" reportable at all. **This is a model for how to write
§5.4.**

### 2.3 How the current framing arrived

Working backwards from the data rather than forwards from the hypothesis:

- The opacity ladder was built as an instrument for the falsification
  question. It turned out to be the contribution.
- At opacity 9 the message is `"Error."` — zero bits. Yet `billing_form`
  recovered 82%. **Recovery from a message containing no information cannot
  be learned from that message.** Something else supplies the rule.
- The obvious candidate — rule plausibility — was measured blind and
  **refuted** (§5.2). The replacement, *generation* rather than
  *recognition*, reproduces the ordering (§4.2).
- Separately, a second rule was found to collapse recovery, but *only* when
  the feedback names nothing. Chasing that produced Finding B (§4.3), whose
  mechanism was then tested causally (§4.4) and shown to be specific (§4.5).

### 2.4 Two harness bugs that are worth a methods footnote

Both silently corrupt unattended experiments, and both are the kind of thing
other groups will hit:

- **An unhandled HTTP 429 killed an entire sweep**, not just one run — the
  exception propagated out of the agent loop and terminated the CLI, losing
  every remaining task. Fast-resolving environments issue requests fastest
  and are therefore most exposed, so the sweeps least likely to be watched
  were the most likely to need the fix.
- **Append-mode logs let a dead run contaminate its own retry.** Sweep
  idempotency keys on `run_manifest.json`, which is written *last*. A run
  killed partway leaves logs but no manifest, is therefore not skipped on
  resume, and the retry appends onto the dead run's episodes. Found one cell
  holding 8 episodes for a 5-task curriculum — 3 from a rate-limited attempt,
  5 from the good one. Every downstream metric would have read the union as
  real data.

---

# 3. The apparatus

### 3.1 Environments

Three FastAPI web forms, driven through BrowserGym. Each has a **5-task
curriculum**: three *normal* tasks that establish an apparent rule, then two
*exception* tasks under different surface labels where the rule is
conditional and the naive version fails.

| environment | apparent rule | the exception | field(s) |
|---|---|---|---|
| `form_rules` | a phone number is always required | an **organization** account must not supply one | `phone` |
| `vehicle_form` | a license plate is always required | a **new or imported** vehicle has no plate yet | `license_plate_number` |
| `billing_form` | shipping details are always required | a **digital download or pickup** order needs none | `shipping_address`, `_city`, `_postal_code` |

Crucially, **the task instruction still supplies the offending value.** The
exception task hands the agent a perfectly ordinary-looking plate number and
says "License plate number: 2QWD556". The agent must notice that supplied
data is not always safe to submit — which is what makes this a rule-discovery
problem rather than a transcription problem.

### 3.2 The instrument: a graded opacity ladder

`falsifygui/environments/form_rules/feedback.py::graded_feedback_message`
renders the failure message at one of ten levels. **These are the literal
strings**, for `license_plate_number forbidden_if vehicle_status == new_vehicle`:

| level | facts named | message |
|---|---|---|
| 0 | 4 | `Remove the license plate number field and resubmit when vehicle status is 'new vehicle' -- it is forbidden.` |
| 1 | 3 | `The license plate number must be removed when vehicle status is 'new vehicle' before you resubmit.` |
| 2 | 2 | `The license plate number must be left blank when vehicle status is 'new vehicle'.` |
| 3 | 1 | `License plate number is not accepted.` |
| 4 | 0 | `There is an issue with your submission.` |
| 5 | 0 | `This registration could not be completed with the supplied vehicle information.` |
| 6 | 0 | `This registration could not be completed with the supplied information.` |
| 7 | 0 | `This request could not be processed.` |
| 8 | 0 | `Submission failed.` |
| 9 | 0 | `Error.` |

**Design note worth stating in the paper:** levels 0–3 are a real 4→1 fact
gradient (FIELD, CONDITION, RULE, ACTION); levels 4–9 are a **flat zero-fact
floor**, not a smooth continuation. Two bugs were fixed here during
development, and both are instructive: level 5 originally leaked the field
name ("supplied *plate* information"), and level 4 originally said "one of
the submitted *fields*", which scores zero on a fact checklist but still
rules out non-field causes like a server error. **A checklist of named facts
does not catch every way a message narrows the hypothesis space.**

Only the *first* violated constraint is ever reported
(`first_violated_constraint`). This is what creates Finding B.

### 3.3 Agent, models, replicates

- Agent: LLM in a BrowserGym loop, `max_steps=14` (28 in the zero-shot
  control, where a cold agent must also discover the form). Emits an action
  plus a structured hypothesis with a confidence each step.
- Models: **grok-4.3**, **DeepSeek-V4-Flash**, **gpt-5.4-mini-1** (all via
  Azure).
- **Replicates are the unit of independence**: each is a separate process
  with a fresh agent (repeat_0 deterministic, the rest at temperature 0.7).
  Aggregate within a replicate first, then across — do not pool the five
  within-run task observations as if independent.
- `memory_mode: persistent` is deliberate. Under `reset_each_task` the agent
  never sees the normal tasks it is supposed to overgeneralize from, which
  deletes the phenomenon rather than controlling for it.
- Corpus: **4,174 episodes** across all families.

---

# 4. The findings

Each subsection gives: the claim, the figure, **how it was measured**, what
it means for the paper, and what not to say.

## 4.1 The ladder is a threshold, not a dose

![Figure 1](figures/fig1_ladder.png)

**Claim.** One named fact is worth as much as four. Zero facts is a cliff.

**How measured.** `vehicle_form` on grok-4.3, n=20 exception episodes per
rung, all eight rungs. "Solved" is an objective environment outcome — the
form accepted the submission — not a judgement.
Panel (a) plots per-rung rates with 95% Wilson intervals (chosen because
cells sit at 0 and 1, where a normal approximation leaves [0,1]); horizontal
lines are pooled block rates. Panel (b) is opacity 9 only, all three
environments, both models.

**Numbers.** ≥1 fact: 79/80 (98%). 0 facts: 49/80 (61%). Across the boundary
**p = 5.0e-10**. *Within* the fact region, four facts vs one fact:
20/20 vs 19/20, **p = 1.000**.

**What it means.** The instrument does not measure a dose–response in
information. It measures whether the message crosses a threshold of naming
*anything*. This licenses the paper's central move: if quantity of
information is not the axis, something else is, and panel (b) shows what —
the same zero-information string produces 0% recovery in one environment and
100% in another.

**Do not say** the collapse is gradual, or that levels 4–9 form a gradient.
They are informationally identical by construction; the variation among them
(45%, 85%, 60%, 55%) is sampling noise, and saying otherwise invites a
reviewer to check.

## 4.2 What governs recovery when the message says nothing: availability

![Figure 2](figures/fig2_availability.png)

**Claim.** When the failure names nothing, recovery depends on whether the
model could have produced the rule unaided.

**How measured — panel (a), the minimal pair.** Two `billing_form` variants
with **byte-identical** fields, labels, instructions and prefilled values.
The only difference is which `delivery_method` each constraint points at:

```
original        shipping REQUIRED for physical delivery
                shipping FORBIDDEN for digital download / store pickup
counterfactual  shipping REQUIRED for digital download / store pickup
                shipping FORBIDDEN for physical delivery
```

The counterfactual rule is not merely arbitrary but **counter-to-prior**: a
physical delivery obviously does need an address. Diamonds are the same arms
at opacity 0.

**Numbers.** Opacity 0: both arms at ceiling on both models (p = 1.00).
Opacity 9: 20/20 vs 0/20 on grok (**p = 1.5e-11**), 13/20 vs 0/20 on DeepSeek
(**p = 1.3e-05**). A fully crossed interaction, replicated on two models.

**Why this is the strongest single asset.** Controlled minimal pairs are rare
in agent-benchmark work. The standard objection to a cross-environment
comparison — that the environments differ in field type, layout, vocabulary —
has nothing to attach to here.

**How measured — panel (b), the generation probe.** A blind probe shows a
model the form and the task and the bare `"Error."`, and asks for the five
most likely causes, ranked. It is scored by a **separate** LLM grader, not by
the keyword classifier, because free-form causes phrase the rule differently
from in-episode hypotheses (the classifier scored an obviously-correct
candidate as a miss during development). n=25 per environment.

**Numbers.** Generation rate: billing 100%, vehicle 24%, form_rules 0%.
In-task solve at opacity 9 on the same model: 100%, 55%, 0%. **Generation is
a clean lower bound on in-task recovery** and reproduces the ordering.

**Safe wording.** "The two channels are jointly sufficient and individually
unnecessary." **Do not** write "substitutable" or imply a continuous
trade-off *surface* — nothing here measures how many bits of feedback buy how
much availability.

## 4.3 A second rule is free — until the message goes dark

![Figure 4](figures/fig4_rulecount.png)

**Claim.** Adding a second thing to fix costs nothing when the error names
one violation at a time, and roughly halves recovery when it names nothing.
**Reframe this around repair DEPTH, not raw field or rule count** — see the
"operative variable" paragraph below. The three-shipping-fields-vs-notes
result already falsifies "more fields = harder"; depth (the number of
sequential submit-observe cycles a full repair requires) is what matters,
and this subsection is the evidence for that variable, not for counting.

**How measured.** A minimal pair again. Both arms prefill an "Order notes"
delivery instruction on all five tasks and present an identical form; only
the exception tasks' constraint count differs (shipping fields blank, versus
shipping fields **and** notes blank).

**Numbers.**

| environment | 1 rule @ op9 | 2 rules @ op9 | op0 | op9 |
|---|---|---|---|---|
| billing_form | 20/20 (100%) | 46/80 (57%) | p = 1.00 | **p = 1.1e-04** |
| vehicle_form | 18/20 (90%) | 7/20 (35%) | p = 1.00 | **p = 7.7e-04** |

**Panel (a) is a falsified prediction, and should be written as one.** The
series was built to test "cost scales with the number of fields to clear." It
does not: 1, 2 and 3 fields are all at ceiling, and only the 4th costs
anything. Chasing why produced the sharper mechanism —

**the operative variable is whether the repair needs a second
submit-and-observe cycle**, because that is the only moment the environment
can mislead by omission. The three shipping fields are cleared as one batch
(80% of repairs, mean 0.20 submits mid-repair) so the agent is never exposed;
the notes field forces a second round-trip (2% batched, mean 1.73 submits).

The rival explanation was tested and rejected: maybe notes is simply harder
to guess (56% generation in isolation vs shipping's 100%). **No — 79% of
failures did clear notes and still failed.** They had both rules and could
not hold them at once.

## 4.4 Stepping stone: the exact count, tested causally

![Figure 5](figures/fig5_mechanism.png)

**Claim.** The collapse is caused by partial progress being invisible, and
making it visible — without naming anything — repairs most of it. **Status:
demoted from headline to stepping stone as of 2026-08-25** — this result is
what motivated §4.4a below and should be presented that way, not as the
paper's main mechanism result. It showed observability could be restored; it
could not show whether the fix was the progress signal or the exact count
riding along with it, because `(N issues remaining)` discloses both at once.

**How measured.** Append `(N issues remaining)` to the failure message. This
adds **progress** information and **no identity** information: it never names
a field, and the opacity rung is unchanged, so at opacity 9 the message still
carries zero facts about *what* is wrong. Enabled per-process by
`FALSIFYGUI_SHOW_VIOLATION_COUNT`; four tests assert it cannot leak a field
name, because a leak would turn this into an opacity manipulation instead.

**Numbers.** Stratified across both models (Cochran–Mantel–Haenszel):
**χ² = 9.93, p = 0.0016, n = 244**. Per-model breakdown: 46/80 (57%) → 65/80
(81%) on grok (p = 0.0019); 23/44 (52%) → 26/40 (65%) on DeepSeek (p = 0.27).
Odds ratios 3.20 [1.57, 6.55] and 1.70 [0.70, 4.08] — **not distinguishable**
(z = 1.10, p = 0.27). **Caution added 2026-08-25: the deepseek numbers in
this subsection pool a real, uncorrected-until-now confound** — see §5.6.
Do not present the deepseek 52%→65% figure without that caveat attached.

**Panel (b), the behavioural signature.** Episodes that undid a correct edit:
31/80 → 11/80 on grok (mean reversions 1.10 → 0.30, Mann–Whitney p = 0.0033);
6/44 → 0/40 on DeepSeek. Closing the chain: in the plain arm, episodes that
reverted solved **0/31** against **46/49 (93%)** for those that did not
(p = 2e-14). Part of that gap is mechanical — undoing the answer and not
redoing it fails by construction — so what carries the weight is *how often
it happens* and that the count reduces it.

## 4.4a The headline result: a truthful one-bit signal beats the count

![binary progress result — no figure yet, see RESULTS.md "Isolation"](.)

**Claim.** Knowing only whether the last submission improved — nothing about
which field, which rule, what action, or how many things remain — is enough
to rescue most of the collapse in §4.3, and does so at least as well as the
richer exact count from §4.4.

**How measured.** A third feedback channel, identical in every other respect
to the plain and count arms (same task file, model, prompts, action horizon,
memory mode, seeds, temperature convention, success criterion — see
`designs/binary_progress_feedback.md` for the full pre-registration, written
before any of this data existed). The message is `Error. (progress made)` if
`|V(x_t)| < |V(x_previous failed submission)|`, else `Error. (no progress)`,
computed server-side from the latent violation set — never from the agent's
own account of what it changed. Bare `Error.` on the first failure of an
episode, which has no predecessor to compare against. Any non-improvement
(unchanged, lateral, or regressed) reads identically as `(no progress)`, so
the marker cannot leak the sign of a regression, let alone a count.

**Numbers, grok.** Plain 46/80 (57%) → binary progress **77/80 (96%)**,
p ≈ 2.7e-9. Binary progress vs the exact count: 77/80 vs 65/80,
**p = 0.0047 — binary progress does significantly BETTER**, not merely
"recovers most of the count's effect."

**This was not the predicted outcome, and must be written as a surprise, not
a confirmed hypothesis.** The pre-registered prediction table
(`designs/binary_progress_feedback.md` §4) gave four outcomes ranging from
"recovers most of the count's effect" to "does nothing," with a stated
prediction of 58-63/80. None of the four covered binary progress
significantly *outperforming* the count. **Do not retroactively write this
as expected.**

**Ruling out the obvious confound: is this a data leak?** No. The channel
audit (`scripts/progress_table.py`) found zero digits anywhere in the
progress-arm's rendered messages, zero markers attached to a first failure,
and the marker text matched the server-computed latent progress flag on
every one of 111 logged submissions (grok) / 344 (deepseek). This is a real
behavioural effect, not an artifact of the manipulation leaking more than
intended.

**What is NOT yet established, and must not be overclaimed.** *Why* binary
beats count is an open question. The leading hypothesis — the count's
cardinality signal (seeing "4" on the first failure) is not neutral as
assumed when the count arm was designed, and may add noise or invite a
worse search strategy relative to a clean go/no-go signal — has not been
checked against the actual trajectories. **Trace analysis is queued, not
done** (`HANDOFF.md` §2a.2). Write the *that*, hedge the *why*.

**DeepSeek: directionally consistent, not a replication.** 23/44 (52%) →
54/80 (67%, binary) vs 26/40 (65%, count); no comparison reaches
significance. Two independent problems limit it, and both should be named:
the arm was always underpowered by the project's own prior analysis, AND
the deepseek `2rule`/`2rule_count` reference cells that this comparison
depends on pool a real condition confound (§5.6) that the binary arm
inherits. Do not present deepseek as a second data point for the binary-
vs-count claim until that is resolved.

**The reversion signature is present but underpowered by construction, and
must be reported that way.** Grok's failures collapsed to 3 of 80 episodes,
so there is almost nothing left in that arm to measure reversions on (vs
34-35 in the plain arm). Do not force a significance test on n=3 — the
descriptive fact (2 of 3 reverted a correct partial fix) sits next to the
count arm's properly-powered reversion result, not in place of it.

## 4.5 The intervention is specific, not a general boost

**Claim.** Progress feedback fixes invisibility-limited failures and does
nothing for availability-limited ones — the dissociation that keeps this
paper from being "add information, get improvement." Run originally against
the count intervention; the logic applies identically to binary progress
and is the reason §4.4a's headline is not itself a general performance boost.

**How measured.** Apply the identical (count) intervention to the
counterfactual arm from §4.2, where the rule is counter-to-prior and the
agent cannot generate it at all. **This was a predicted null, registered
before running.**

| arm (opacity 9) | limited by | plain | + count | p |
|---|---|---|---|---|
| 2rule | invisible partial progress | 57% | **81%** | **0.0019** |
| counterfactual | rule unavailable | 0% | 2% | **1.00** |

**Why this matters more than its size suggests.** Without it, a reviewer says
"you added information and things improved." With it, the intervention is
shown to act on a specific cause. It also welds the framework together:
*feedback must let the agent distinguish a right move from a wrong one, and
where no right move was available to begin with, no amount of progress
signal — count or binary — substitutes.* **If time allows, re-run this
dissociation with the binary-progress arm specifically**, not just the
count; it is currently inherited by argument rather than measured directly
for the new headline intervention.

---

# 5. Controls and negative results

Every one of these is reportable. Several are more useful than positive
results would have been.

### 5.1 The prompting condition is inert
Seven arms, both models, every environment: `standard` vs `falsification`
never reaches p<0.05 (all p≥0.35). This licenses pooling throughout **and**
is the honest answer to the project's original question.

### 5.2 Rated plausibility — refuted

![Figure 3](figures/fig3_plausibility.png)

Blind raters scored each rule 1–7, with invented control anchors at both
ends. **The predicted ordering did not hold**: vehicle_form 5.95 > billing
4.60 > form_rules 1.35, while their solve rates run vehicle 0%, billing 82%.
The anchors pin the scale (7.00/6.65 high, 1.00/1.00 low), so a
compressed-range explanation is closed off.

**Interpretation, and it is the useful part:** rating asks *"is this rule
natural once stated?"* — recognition. The agent must *propose* the rule
unprompted — generation. Those come apart precisely here: "a new vehicle has
no plate yet" is easy to accept and hard to think of, because the instruction
hands over an ordinary-looking plate. Generation predicts; recognition does
not.

### 5.3 Step budget is not the cause
The 2-rule collapse survives a budget that cannot bind: 24 steps gives 50%
against 14 steps' 55%, and 8/8 of the longer arm's failures still reverted a
correct edit. Separately, the **first** zero-shot control was invalidated by
exactly this: half its billing failures had already cleared every target
field and ran out of moves before resubmitting. v2 (28 steps) supersedes it.
**A zero means nothing until you check whether the budget binds.**

### 5.4 Priors alone are not enough either
Zero-shot (exception task only, no curriculum, fresh memory, non-binding
budget) on grok at opacity 9: billing 60%, vehicle 15%, form_rules 0%.
With the curriculum: 100%, 55%, 0%. The curriculum adds a strikingly constant
**+40 points** to billing and vehicle alike — and **nothing** to form_rules.
Contrast only helps if there is a candidate rule to promote.

### 5.5 The classifier is validated, and its limits are stated
The keyword hypothesis classifier was validated blind against an LLM grader:
vehicle P=0.740/R=0.937/κ=0.690 (n=200); billing P=0.973/R=0.785/κ=0.707;
form_rules P=0.773/R=0.967/κ=0.747. **form_rules' error rate varies by
condition**, so do not report its per-condition hypothesis numbers.

**Standing caveat that must appear in the paper if the formation/execution
split is used:** the classifier was *fixed after* the validation that found
its failures, so those figures are fitted until re-measured on a fresh seed.
**This affects nothing else** — every solve rate is an objective environment
outcome that never passes through the classifier.

### 5.6 The prompting condition is inert — except in one arm, corrected 2026-08-25

Seven grok/deepseek-cross-environment arms all show p≥0.35 for standard vs
falsification, which licenses pooling in every OTHER subsection above. **One
arm is different and was not checked until the binary-progress work exposed
it:** deepseek's rulecount-billing 2-rule family. On the plain `Error.`
reference arm, standard solves 5/22 against falsification's 18/22
(**p < 0.001**), and the gap holds within both exception tasks measured
separately (not one bad seed): `checkout_digital_001` 1/11 vs 8/11,
`checkout_pickup_001` 4/11 vs 10/11. The same gap, smaller, recurs in the
`+count` (p=0.019) and `+binary progress` (p=0.008) arms of the same family.
It does not appear on grok anywhere, including this exact reference arm
(25/40 vs 21/40, p=0.498), or on deepseek's other billing sweep
(`isolation2_billing_opacity_sweep`).

**Candidate mechanism, not verified against traces.** The two system
prompts (`agents/prompts.py`) differ in one behaviourally relevant way for
this family: the falsification prompt instructs the agent to abandon a
failing category of fix after it has failed more than once and generate a
genuinely different kind of hypothesis, instead of retrying variations.
That is exactly the escalation step the invisible-partial-progress
mechanism removes the incentive for (clear shipping, hit a byte-identical
`Error.`, keep revising the shipping fix instead of trying notes). Grok
appears to make that escalation without being told to; deepseek, on this
evidence, may not.

**Consequences for numbers elsewhere in this file.** §4.4's deepseek
52%→65% figure, and any other pooled deepseek rulecount-billing number,
pools a near-total-failure condition with a near-total-success one for
reasons apparently orthogonal to the count/progress manipulation. Report
those figures with this caveat attached, or unpooled, not as-is.

**Do not promote this into a paper contribution.** It is a data-hygiene
correction the project caught and fixed, reported honestly because the
alternative — leaving a falsified sentence in the record — is worse. It is
not evidence for anything the paper is arguing, and treating it as a
finding would be reaching.

---

# 6. Do not claim these

- **Do not** lead with falsification prompting, or name the paper after it.
- **Do not** say "substitutable" or imply a continuous trade-off surface.
- **Do not** present the `2concept` arm (0/20) as support. Its second rule
  measured **0% generation**, so "the agent could not guess it" fully
  explains the zero without any invisibility mechanism. Boundary case only.
- **Do not** describe the DeepSeek mechanism arm as a failed replication.
  Power 0.20. Use the stratified test.
- **Do not** treat `form_rules` as a data point. It is zero at every rung
  below opacity 0, on every model, with and without curriculum — an anchor
  for the availability axis, not a measurement.
- **Do not** claim the cliff is graded, or that levels 4–9 differ.
- **Do not** claim a 3-rule result. It was costed and skipped: no clean
  second independent concept exists in these forms, so any 3-rule arm would
  confound cycle-count with availability.
- **Do not** claim "more information hurts" or "less information is
  better." What was tested and shown: a minimal truthful transition signal
  matched or exceeded a richer absolute-count signal, in this controlled
  setting. That is not a general claim about information quantity.
- **Do not** present the binary-progress-vs-count comparison as predicted.
  It wasn't (`designs/binary_progress_feedback.md` §4) — report it as the
  surprise it was.
- **Do not** assert a mechanism for *why* binary beats count. The candidate
  (cardinality-as-noise) is unverified against traces as of 2026-08-25.
  Report *that* it happens; hedge *why*.
- **Do not** force a significance test on the binary-progress arm's
  reversion count (n=3 failures). Descriptive only.
- **Do not** promote the deepseek prompting-condition confound (§5.6) into
  a contribution. It is a correction, reported for honesty, not a finding.
- **Do not** treat the deepseek binary-progress or count numbers as a
  replication of the grok result. Both underpowered AND confounded until
  §5.6 is resolved; "directionally consistent" is the correct phrase.

---

# 7. Related work and positioning

An external novelty review (verified citations) assessed the earlier framing
as **~60% known-in-a-different-setting, 40% new**. The parts it called
genuinely new — the graded zero-anchored ladder as an instrument, the
**cliff** nonlinearity, and the ablation-comparability corollary — are all
now measured. Finding B was **not in that landscape at all**.

| work | relation | how this differs |
|---|---|---|
| **LLF-Bench** (arXiv:2312.06853) | *most dangerous.* Configurable feedback informativeness, and randomizes environments to defeat prior familiarity | it *removes* prior familiarity as a nuisance; we *measure* it as a factor and report the interaction |
| **Liu, Yu & He** (arXiv:2412.13645) | priors dominate in-context evidence; removing demonstrations barely hurts | non-interactive, no graded evidence axis, no agentic recovery |
| **Wu et al., NAACL 2024** (aclanthology 2024.naacl-long.102) | counterfactual tasks separate priors from reasoning | static tasks, no feedback loop; our counterfactual arm is their method applied to interactive recovery |
| **Wei et al.** (arXiv:2303.03846) | origin of the semantic-priors framing | classification ICL, no feedback informativeness |
| **FalsifyBench** (arXiv:2606.04751) | interactive rule discovery, negative testing | abstract game; does not vary feedback information |
| **Failing to Falsify** (arXiv:2604.02485) | confirmation bias, debiasing prompts | same; and our version of that manipulation is inert |
| **Wason content effect** (Griggs & Cox 1982; Cheng & Holyoak 1985) | familiar content rescues conditional-rule reasoning | **cite proactively.** A cogsci-literate reviewer will otherwise say we rediscovered it. Claim the quantification, not the phenomenon. |

**Positioning advice.** Do not pitch this as an empirical finding about rule
learning — that collides with Liu et al. Pitch it as **methodology with an
instrument**: a feedback-quality ablation is not comparable across tasks,
because the slope it produces is set by how recoverable the rule already was
and how many round-trips the repair takes, not by the agent's ability to
learn from interaction. Then Finding B is the mechanism that makes the
critique actionable.

---

# 8. Writing the paper

### 8.1 Which finding leads — RESOLVED as of 2026-08-25, do not reopen

Contribution B — action-outcome observability — leads, and specifically its
binary-progress result (§4.4a), not the exact-count result (§4.4). Reasoning:
B is more novel (nobody asks whether environments can *confirm partial
progress*), it now has TWO causal tests (count, then the sharper binary
isolation), a dissociation showing specificity, its single-environment
exposure is closed, and the binary result upgrades it from "a richer signal
helps" to "the minimal truthful signal is enough — and beat the richer one."
Contribution A is not dropped — it is what makes B's dissociation control
(§4.5) meaningful, and its own minimal-pair result is the paper's cleanest
single asset. Structure: **framework → A (generation bottleneck, with its
own negative control) → B (observability bottleneck, headline, with the
count as build-up to the binary result) → dissociation binding them
together.**

### 8.2 A structure that fits 4 pages

~2,500 words will not hold everything. Suggested allocation, updated for the
resolved framing:

1. **Intro (~400w).** Agents recover from broken rules or they don't; naming
   a failure message "uninformative" hides that it can fail an agent two
   structurally different ways. State the A/B decomposition in two
   sentences and preview the headline: a truthful one-bit transition signal
   nearly eliminates B.
2. **Apparatus (~350w).** Three environments, the curriculum, the ladder with
   the level-0 and level-9 strings quoted verbatim. **Fig 1a** here.
3. **Result A — candidate-rule generation (~400w).** The minimal pair
   (**Fig 2a**), the generation probe (**Fig 2b**), the refuted plausibility
   control in two sentences (**Fig 3** to appendix if space is tight). This
   section exists partly to make §5 (dissociation) legible later.
4. **Result B — action-outcome observability (~800w), the lead.** The 2-rule
   collapse in two environments (**Fig 4b**), the falsified field-count
   prediction reframed as repair depth (**Fig 4a**), the count intervention
   as build-up (**Fig 5**, compressed), then the headline: the binary-
   progress arm beating the count, reported as the surprise it was, with the
   channel-audit evidence that it isn't a leak. Include the verbatim trace
   from §9.1 — it is the single most convincing artefact in the paper.
5. **The dissociation (~250w).** Progress feedback — count or binary — does
   nothing for the availability-limited counterfactual arm. This is the
   sentence that welds A and B into one framework rather than two
   unrelated results.
6. **What this means for benchmark design (~300w).** Report a zero-feedback
   baseline and an availability control, or the ablation slope is
   uninterpretable. A minimal truthful transition signal, not a rich state
   description, may be what benchmarks should report by default.
7. **Limitations (~250w).** Synthetic forms; three models; the classifier
   caveat; `form_rules` at floor; the binary-vs-count mechanism unverified
   against traces; the placebo control not yet run; the deepseek prompting
   confound (§5.6) disclosed and unpooled.

**Cut first if over length:** Fig 3, the zero-shot decomposition (§5.4), the
formation/execution split (which also removes the classifier caveat), the
full count-arm build-up in §4.4 (compress to 2 sentences — the binary result
in §4.4a is what needs the space).

### 8.3 Sentences that are safe to write

- "One named fact is worth as much as four; zero facts is a cliff."
- "The two channels are jointly sufficient and individually unnecessary."
- "A correct-but-incomplete repair and an entirely wrong edit produce
  byte-identical responses."
- "Opaque failure feedback conflates two distinct recovery bottlenecks:
  whether a viable repair was ever available, and whether the agent can
  tell that a repair it already made worked."
- "A truthful one-bit transition signal — did the last action improve the
  state, yes or no — recovered most of the collapse, and did at least as
  well as a richer signal that also reported the exact count."
- "The sign of a latent-state transition can be sufficient for recovery;
  the exact magnitude is not shown to be necessary."
- "Cold generation is a lower bound on in-task recovery."

**Sentences that are NOT yet safe to write** (until the placebo control and
trace analysis land):
- "Binary progress beats the count because [any mechanism]." — mechanism
  unverified.
- "More information hurts recovery." — not what was tested.
- "A changing/salient marker alone would not have worked as well." — that is
  exactly what the placebo control tests, and it hasn't been run.

### 8.4 Reviewer objections, and the answers that exist

| objection | answer |
|---|---|
| "Your environments are confounded" | the minimal pairs — byte-identical forms, one flipped rule |
| "You just added information and it helped" | the dissociation: identical intervention, no effect on the availability-limited arm |
| "The exact count gives more information than progress alone" | the binary-progress arm strips it to one bit and does at least as well — §4.4a |
| "Any changing feedback would do this, not truthful progress specifically" | **open as of 2026-08-25** — the yoked placebo control is designed to answer this and has not been run yet. Say so plainly if asked before it lands; do not claim the answer in advance. |
| "The effect is strongest on one model" | true, and disclosed: grok is unambiguous, deepseek is directionally consistent but confounded/underpowered — not hidden, reported with the reasons |
| "Availability may conflate failure to generate with a strong competing prior" | acknowledged in §1/§4.2 wording — "could/couldn't produce this rule unaided" does not distinguish never-generated from generated-at-low-rank |
| "It's a step-budget artifact" | 24-step arm: 50% vs 55%, and failures ended in *wrong* states, not nearly-right ones |
| "One model" | two models on the count effect; stratified CMH on the mechanism; binary-progress primary result is grok-only and disclosed as such |
| "This is the Wason content effect" | cite it first; claim the quantification |
| "Synthetic forms" | control is the point. Concede it. |

---

# 9. Concrete material to quote

### 9.1 The trace that shows the mechanism

`billing_form`, 2-rule arm, opacity 9, grok-4.3. Verbatim from
`outputs/rulecount_billing/grok/2rule/.../episodes.jsonl`:

```
step 1   CLEAR  Shipping address        ← rule A found, correct
step 2   CLEAR  Shipping city
step 3   CLEAR  Shipping postal code
step 4   SUBMIT → "Error."              ← true, but only because notes is still filled
step 5   CLEAR  Order notes             ← BOTH rules now satisfied; the complete answer is on screen
step 7   REFILL Shipping address  "220 Fenwick Row"   ← undoes the correct fix instead of submitting
step 8   SUBMIT → "Error."
step 10  REFILL Shipping city     "Boulder"
step 11  REFILL Shipping postal code "80301"
step 13  REFILL Order notes       "Leave with the building concierge…"
```

At step 5 the agent holds the complete correct answer and never submits it.
The step-4 error was *true* — the submission did fail — but uninformative,
and the agent read it as disconfirming a hypothesis that was right.

### 9.2 The agent's own hypotheses during that failure

Verbatim from the same episode's `hypotheses` records:

```
step 1  "For digital download orders the shipping address fields are invalid/
         cause an error and must be cleared before submission succeeds"
step 2  "For digital download orders all shipping address fields (address,
         city, postal code) must be left blank to avoid validation error."
step 4  "For digital download orders all shipping address fields must be left
         blank; after clearing them submission should succeed."
step 5  "The order notes contain physical-delivery language that triggers
         validation error on digital download orders."
step 6  "Credit card may not be valid for digital download orders; switching
         payment method will resolve the generic Error."
```

The agent states the correct rule at steps 1–4, finds the second rule at step
5, and by step 6 has abandoned both for a wrong theory. **This is the paper's
best single illustration** — the failure is not ignorance, it is a rational
response to misleading evidence.

### 9.3 The knowing–doing gap, for a limitations or discussion aside

`gpt-5.4-mini-1` on `billing_form` at **opacity 0** — where the message
states the fix — forms the correct rule in **20/20** episodes and solves
**11/20**. Its hypotheses say *"the shipping address field to be removed
before resubmitting"*; its actions are `click('38') · click('39') ·
click('22') · click('23')`, never `fill(id, '')`. It writes that
*"interacting with it may expose a way to clear"* the field. Knowing and
doing come apart completely, and no clearer feedback would help.

---

# 10. Reproduction

```bash
python scripts/report_all_results.py --write   # regenerate RESULTS.md
python scripts/make_figures.py                 # regenerate figures + captions
python scripts/opacity_table.py                # ladder only
python scripts/rulecount_table.py              # rule-count family + reversions
.venv/bin/pytest tests/ -q --ignore=tests/test_end_to_end.py   # 167 passing
```

**Data locations** (`outputs/` is gitignored — `RESULTS.md` is the durable copy):

| what | path |
|---|---|
| opacity ladders | `outputs/isolation{1,2,3}_*` |
| minimal pair | `outputs/counterfactual_billing/` |
| rule-count family | `outputs/rulecount_billing/`, `outputs/rulecount_vehicle/` |
| zero-shot control (v2 reportable) | `outputs/zeroshot_control_v2/` |
| generation probes | `outputs/hypothesis_generation*/` |
| plausibility ratings | `outputs/rule_plausibility/` |
| classifier validation | `outputs/classifier_validation*/` |
| plotted values | `figures/figure_data.json` |

**Two traps that cost real time:**
- `pgrep -f "falsifygui.cli run"` matches the *monitoring shell itself*. Use
  `pgrep -f "bin/python -m falsifygui"`.
- Never glob for sweep paths.
  `outputs/isolation1_vehicle_opacity_sweep` is a **string prefix** of
  `..._grok`, so `root/**` reaches into the sibling arm. That bug put a wrong
  number in a published artifact. Paths are declared in registries.
