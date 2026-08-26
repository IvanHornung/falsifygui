# Yoked (placebo) progress feedback — is the marker's *truth* doing the work?

**Status: design + predictions + falsification criteria, registered before any
episodes of this arm exist.** Written 2026-08-25, after the truthful
binary-progress arm had reported but before the yoked arm was run.

---

## 1. The objection this exists to answer

The binary-progress arm (`designs/binary_progress_feedback.md`) replaced
`Error.` with `Error. (progress made)` / `Error. (no progress)` and recovery
went from **46/80 (58%)** to **77/80 (96%)** — past the exact-count arm's
65/80 (81%), and past every outcome band that design pre-registered. The
pre-registration itself named a solve rate at or near ceiling as a reason for
suspicion, and 77/80 is at that line.

The claim on the table is that the marker works because it is *true*: it lets
an agent tell a correct-but-incomplete fix from a useless one, so it stops
reverting correct edits (reversions among failures fell from 28/31 to 2/3).
But the manipulation changed two things at once:

1. **the marker carries a true bit** about the agent's own last edit;
2. **the failure message stopped being byte-identical** on every submission.

(2) is a complete alternative explanation. A message that visibly changes is
more salient than one that never does, and a varying parenthetical can break a
resubmit loop simply by *looking* like new evidence — whether or not it is
evidence. Every trace in the truthful arm is consistent with "the agent kept
searching because the screen kept changing". Nothing in the current three-arm
design separates the two, and at a 96% solve rate the distinction is the whole
result.

## 2. The manipulation

A fourth feedback channel at opacity 9, identical to the truthful binary arm in
every rendered byte, except that the marker sequence is **replayed from a
different episode**:

- same two-word vocabulary, `(progress made)` / `(no progress)`;
- same bare `Error.` on the first failure of an episode;
- same position, punctuation and capitalisation;
- the marker shown on this episode's failure *k* is the marker some **other**
  episode of the truthful arm was shown on *its* failure *k*.

Yoked replay rather than a coin flip, deliberately. Real progress sequences are
autocorrelated (an agent that clears the shipping group tends to keep it
clear, so `(progress made)` clusters), the number of markers an episode
receives is tied to how many times it submitted, and the marginal rate is
whatever the environment produces — **77%** here, not 50%. A Bernoulli(0.5)
placebo would differ from the truthful arm in frequency *and* in temporal
structure, and a null could then be blamed on either. Replaying a real donor
sequence holds both fixed and leaves the true/shown coupling as the only
difference.

### The yoking rule

Donors are the truthful arm's own episodes, grouped by `task_id` (task
identity drives difficulty and failure count; crossing tasks would reintroduce
the mismatch we are removing). Within a task, the mapping is a **cyclic shift
by one** over donors sorted by episode id. The yoked sweep reuses the truthful
arm's run configs and seeds, so it generates the same episode ids and the shift
is a **derangement** — a bijection with no fixed point. That buys two things a
hash would not:

- no episode can ever be yoked to itself (the one assignment that would smuggle
  the true signal back in);
- every donor is used exactly once, so the placebo arm's **marginal marker
  distribution matches the truthful arm's by construction**, not merely in
  expectation.

An episode id absent from the pool falls back to picking by the same hash with
a self-check, and is flagged `placebo_donor_by_fallback: true` in the log. That
path should never fire in this sweep; if it does, the audit says so.

**The order the shift runs over is hash order, and the first version got this
wrong.** The rule originally shifted over donors sorted by *episode id*.
`scripts/check_placebo_independence.py` rejected it before any episode of this
arm was run: episode ids sort into contiguous blocks by prompting condition,
outcomes differ sharply between those blocks, and a shift by one therefore
paired almost every episode with a same-condition neighbour whose progress
outcome was correlated with its own. The "placebo" agreed with the truth 84% of
the time against 68% expected under independence, Fisher p < 1e-4 -- an
association flowing through the run structure rather than through the agent,
but an association all the same, and enough to make the arm uninterpretable.
Ordering by FNV-1a of the id destroys that adjacency while keeping the
assignment deterministic and a bijection. Recorded here because the failure
mode is not obvious from the design and the fix is not self-evidently correct
either: it is correct because the check says so, and any change to the ordering
has to be re-checked rather than argued.

**Donor exhaustion.** A yoked episode can submit more times than its donor
did. The sequence then wraps — index `(ordinal - 2) mod len(markers)` — rather
than sticking on its last value (which would drift long episodes toward a
constant marker, re-creating the byte-identical condition this arm exists to
avoid) or falling silent (which would make marker *presence* correlate with
episode length). Every wrapped message is flagged `placebo_wrapped: true`, and
the headline is re-run excluding episodes that wrapped as a robustness check.

**Pool.** `configs/placebo_pool_billing_2rule.json`, built by
`scripts/build_placebo_pool.py` from
`outputs/rulecount_billing/grok/2rule_progress` at opacity 9: **75 donors**
(40 digital, 35 pickup), **111 markers**, **85 of them `(progress made)`
(77%)**, sequence lengths 1/1/4. Four episodes failed exactly once and carry no
replayable marker; they are dropped at build time. Because wrapping re-serves a
donor's early markers, the rate actually *shown* runs a few points above the
pool's 77% (83% in the pre-run simulation); it is measured and printed rather
than assumed.

## 3. The four arms

| arm | channel | signal |
|---|---|---|
| `2rule` | `Error.` | none |
| `2rule_placebo` | `Error. (progress made)` | **yoked — same form, decoupled from truth** |
| `2rule_progress` | `Error. (progress made)` | truthful binary progress |
| `2rule_count` | `Error. (4 issues remaining)` | progress + cardinality |

Everything else is held fixed: same task file
(`configs/billing_form_tasks_2rule.yaml`), same run configs
(`configs/rulecount_billing_form_{standard,falsification}.yaml`), same model
(grok-4.3), prompts, 16-step horizon, persistent memory, seeds (42 + repeat),
temperature convention (repeat 0 at 0.0, repeats 1–19 at 0.7), success
criterion. 20 repeats × 2 prompting conditions × 5 tasks = 200 episodes, of
which **80 are exception episodes** — cell for cell with the three arms it is
compared against.

Its own port (8874 for grok), for the reason the progress sweep documents:
`ensure_app_running` reuses any healthy server on the port and the arm is a
per-*process* env-var switch. `/health` now reports three arm flags rather than
two and the runner refuses a mismatch, so an old two-key server on a shared
port fails loudly instead of serving the wrong condition.

## 4. Why "independent" does not mean "always wrong"

A yoked marker matched on the truthful arm's marginal will, by chance, agree
with the truth on a majority of trials. With the true rate and the shown rate
both near 0.8, expected agreement is around
`0.8² + 0.2² ≈ 0.68`. **That is not a leak and not a bug** — mutual information
is zero by construction, because the shown marker is a function of (donor,
failure ordinal) and of nothing about this episode. The pre-declared test is
therefore **independence**, not disagreement: a Fisher test on the 2×2 of true
progress × shown marker, over every non-first failure in the arm, where the
pre-registered expectation is a **null**, with observed agreement always
reported next to the chance expectation so nobody reads "they mostly agree" as
"it leaked".

Two covariates are matched on deliberately and are common causes of both
margins: **task** (donors are drawn within task, and task drives both
difficulty and marker rate) and **failure ordinal** (a second failure is much
more often a real improvement than a fifth). Association flowing through those
is by design and gives the agent nothing, since it already knows which task it
is on and how many times it has submitted. So the audit reports the pooled 2×2
*and* the same table stratified by task × ordinal, and a stratum-level
dependence counts as a failure even when the pooled table looks null — a pooled
null can be two strata pulling opposite ways.

**Pre-run simulation.** `scripts/check_placebo_independence.py` applies the
yoking rule to the truthful arm's own 75 episodes and cross-tabulates what each
would have been shown against what was true for it. Result on the shipped pool:
pooled Fisher **p = 0.77**, agreement **76/111 (68%)** against **67%** expected,
Mantel-Haenszel OR 0.50 across seven sparse strata, no stratum significant, no
episode yoked to itself, no hash fallback, and the donor assignment a bijection.
This is a counterfactual, not the experiment — the real placebo agents generate
their own trajectories — but it is what the assignment rule has to pass before
the sweep is worth running, and it is what caught the id-order flaw above.

It does mean the control is *conservative in one direction*: an agent with a
simple "keep going when told progress" policy can be carried some distance by a
marker that says `(progress made)` 77% of the time regardless. If the placebo
arm scores well, part of that is base rate, and the design cannot separate
"salience" from "optimistic base rate". Stated here rather than discovered
later. A second control that yokes to a *rate-matched but inverted* sequence
would separate them and is explicitly out of scope for this run.

## 5. Predictions, stated before the data exists

Reference cells, grok, billing 2-rule, opacity 9: plain **46/80 (58%)**,
count **65/80 (81%)**, truthful progress **77/80 (96%)**.

| outcome | yoked placebo | what it would mean |
|---|---|---|
| **A** | ≈ 46/80, not distinguishable from plain, clearly below truthful | the marker works because it is *true*. Salience contributes nothing measurable. The strongest result for the mechanism claim. |
| **B** | between 52 and 68/80 — above plain, clearly below truthful | both matter: a real salience/base-rate component plus a real information component. The mechanism claim survives but must be stated as partial, with the truthful-vs-placebo gap as the size of the information effect. |
| **C** | ≈ 77/80, not distinguishable from truthful | **the mechanism claim is falsified.** The binary-progress result is a salience effect; the truth of the marker is doing no measurable work, and the paper's reading of the count result goes with it. Must be reported as such, not reframed. |
| **D** | < 46/80 | misleading feedback actively hurts relative to no feedback — a real finding of its own, and one that would also imply the truthful marker's content matters. |

**My prediction is B, in its lower half — around 55–62/80.** Reasoning: the
documented failure mode is an agent making the correct shipping-group edit and
then reverting it after a byte-identical error. *Any* varying parenthetical
disrupts that, and 77% of the time the varying parenthetical will happen to say
`(progress made)` right after a correct edit, which is the right nudge for the
wrong reason. So I expect a substantial placebo effect. But an episode that
runs long enough to be told `(progress made)` while it is objectively getting
worse should eventually diverge, and the truthful arm's 96% is high enough that
I do not expect noise to reach it.

Recording this so that A, if it happens, is a **beaten** prediction rather than
a confirmed one — and so that C cannot be quietly reinterpreted.

## 6. Secondary and diagnostic measures, also pre-declared

- **Independence audit** (the sanity check the whole arm depends on): Fisher on
  true progress × shown marker; observed agreement reported next to the ~65%
  chance expectation; per-episode donor identity confirmed ≠ self for all 80.
- **Reversions per episode**, the behavioural signature. The mechanism story
  predicts truthful < placebo. A placebo arm that cuts reversions as hard as
  the truthful one would say the marker breaks the revert loop by *existing*,
  which is outcome C's behavioural counterpart and would matter even if solve
  rates differed.
- **Wrap rate**, and the headline recomputed excluding episodes that wrapped.
- **Marker rate actually shown** in the placebo arm, against the donor pool's
  77%. A drift means the derangement or the wrap policy is not doing what this
  document says.
- **Prompting condition** checked for a null before pooling, as everywhere else
  in this project.

## 7. What would make me distrust the result

- Any cell whose manifest reports a `feedback_arm` other than
  `show_placebo_progress: true` with the other two false.
- Any `placebo_donor_episode_id` equal to the episode's own id.
- More than a handful of `placebo_donor_by_fallback: true`. A few are expected
  and benign: the pool only holds donors that failed at least twice, so the
  five exception episodes whose truthful counterpart failed fewer than twice
  have no entry and are assigned by hash instead of by the bijection. Many
  would mean the pool does not match the sweep.
- Any `placebo_donor_task_mismatch: true` **on an exception task**. On a
  non-exception task it is the documented degradation (those tasks contributed
  no donors because they never failed) and those episodes are outside the
  headline anyway.
- Markers on first failures, or any digit reaching the page.
- A significant Fisher on the independence 2×2 — that would mean the placebo is
  not a placebo, and nothing downstream of it can be read.
- A placebo solve rate *above* the truthful arm's, which is not any of the four
  outcomes and would point at something wrong with the arm rather than at a
  finding.

**What actually happened, and how it was handled.** The pooled independence
Fisher on the arm as run came back **p = 0.0252** — the exact criterion above,
triggered. Rather than either ignore it or discard the arm outright, it was
decomposed two ways before deciding what to trust: stratified by task ×
failure ordinal (the two variables this design deliberately matches donors
on), where **no individual stratum reached p < 0.05** and the Mantel–Haenszel
OR was a modest 1.54 — nothing like the OR ≈ 26 the id-order bug produced
before the fix in section 2; and split by prompting condition, where the
pooled significance turned out to sit almost entirely in FALSIFICATION
(p = 0.0086, n = 60) and not in STANDARD (p = 0.234, n = 122).

That split is not a coincidence: it is the same condition whose prompting
also makes this arm fail its OWN prompting-condition pooling check
(standard 25/40 vs falsification 35/40, p = 0.019) — and, as section 8 below
covers, a condition-dependent solve-rate split as large as this one is very
plausibly the reason. FALSIFICATION-condition episodes solve much faster and
so draw disproportionately from the early, high-true-progress-rate part of
each donor sequence — a length/ordinal artifact common to both margins of the
2×2, not evidence that the marker is reading this episode's true state.

This is a **judgement call, not a clean pass.** The pre-run simulation (§4)
showed the assignment rule is sound in principle; the live run shows a real,
if modest, residual association that the stratified checks do not localize to
any one cell of the design. The headline in `RESULTS.md` reports the
per-condition breakdown as the trustworthy version rather than the pooled
solve rate for exactly this reason, mirroring how this project already treats
the deepseek prompting-condition confound elsewhere. A future run with more
donors per (task, ordinal) cell, or donors drawn separately per condition,
would settle this more cleanly than post-hoc stratification can; that is the
natural next iteration on this arm, not a rerun of the current design.

## 8. What the data actually showed

Full numbers, the per-condition table, and the independence audit live in
`RESULTS.md` ("Placebo control — is the marker's *truth* doing the work?");
this section is the short version, for readers of this doc only.

Pooled: plain 46/80 (57%), **yoked placebo 60/80 (75%)**, truthful progress
77/80 (96%). That pooled placebo figure sits strictly between outcomes B and
C — a real recovery over plain (p = 0.029), but still significantly short of
truthful (p = 0.0002) — and section 7 above already explains why the pooled
number is not the one to trust.

**Split by prompting condition, the result is not "somewhere between B and
C" — it is B in one condition and close to C in the other, at the same time:**

| condition | plain | placebo | truthful | plain vs placebo | placebo vs truthful |
|---|---|---|---|---|---|
| standard | 25/40 (62%) | 25/40 (62%) | 40/40 (100%) | p = 1.000 | p = 1.2e-05 |
| falsification | 21/40 (52%) | 35/40 (87%) | 37/40 (92%) | p = 0.0012 | p = 0.712 |

Under **standard** prompting the placebo does *nothing* over plain, and
truthful progress towers over both — outcome **A**, the marker's truth is
carrying the effect. Under **falsification** prompting the placebo alone
recovers almost the whole gap to truthful, which is statistically
indistinguishable from it — outcome **C**, salience alone is doing the work,
and the mechanism claim as stated does not hold in this condition.

**This was not a predicted outcome — none of outcomes A-D in section 5
anticipated an interaction with prompting condition**, because the design
treated prompting condition as a nuisance variable to check and pool over, the
way every other arm in this family does. It wasn't poolable here. The leading
explanation (not yet checked against traces): the FALSIFICATION system prompt
already instructs the agent to escalate to a different kind of fix after a
category has failed repeatedly, which is precisely the behaviour the
invisible-partial-progress mechanism is supposed to suppress. If that
instruction makes a FALSIFICATION-prompted agent treat *any* visible change in
the failure message as licence to escalate, a fake marker gets the same
behavioural response as a true one — while a STANDARD-prompted agent, with no
such instruction, may need the marker to actually be true before it trusts an
escalation enough to act on it.

**This was checked against the traces (existing logs only, no new episodes;
`scripts/placebo_trace_analysis.py`, results in `RESULTS.md` under "Trace
analysis of the placebo interaction"). The explanation above did NOT hold.**
Falsification agents are not indifferent to the marker's truth: a false
`(no progress)` shown right after a genuinely correct repair flips them into
reverting (3/3) exactly as it flips standard agents (3 of 4), and their own
recorded reasoning cites the marker's content as the reason. The salience
account gets no support either -- a changed message does not raise escalation
in either condition. What the traces support instead is an **exposure**
account: the episode is decided at a single failure (the first after the
shipping group is cleared, where ESCALATE -> solved and REVERT -> unsolved with
no exceptions in any arm), the yoked marker is *right* at that failure ~89% of
the time, and falsification agents reach it in ~2.3 submissions versus ~3.3 for
standard agents -- so the placebo is accidentally truthful for the first group
and has room to lie to the second. Under standard prompting the false-positive
cell (told `(progress made)` after a useless edit) drives a self-sustaining
resubmit loop that the truthful marker terminates.

With that correction, the honest restatement of the
binary-progress finding is: **the clean pooled grok result reported for the
truthful arm is disproportionately a FALSIFICATION-condition effect**, and the
claim that the marker's *truth* is what does the work is condition-dependent
rather than general — true under standard prompting, not established (and
arguably contradicted) under falsification prompting. That is a materially
different and more specific claim than "binary progress feedback works",
and it is the one the evidence actually supports.
