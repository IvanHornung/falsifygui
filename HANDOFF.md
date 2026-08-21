# falsifygui — session handoff

**Written 2026-08-21, overnight.** Read this first if you are resuming cold.
Deadline: **Evaluation of Interactive Agents @ NeurIPS 2026, Aug 29 AoE**,
4-page short, non-archival.

---

## 1. What the paper is now about (this changed twice — read it)

**Not falsification prompting.** Drop that framing entirely. Two 2026 papers
already occupy it (FalsifyBench arXiv:2606.04751; *Failing to Falsify*
arXiv:2604.02485), and the repo name is now a liability rather than a pitch.

**The finding.** Exception-task solve rate, pooled over conditions and models:

| environment | rule | opacity 0 | opacity 9 |
|---|---|---|---|
| form_rules | org must NOT have phone | 100% | 0% |
| vehicle_form | new vehicle has no plate yet | 100% | 0% |
| billing_form | digital download needs no shipping | 100% | **82%** |

At opacity 0 the error text names the field, the condition and the fix, and
everything recovers. At opacity 9 the entire error text is the word `Error.`
and carries zero bits — yet billing still recovers 82% of the time. That
recovery cannot come from feedback. Something else supplies the rule.

**The claim to make** (methodology, not empirical — see §5): *a feedback-quality
ablation is not comparable across tasks, because the measured slope is set by
how recoverable the rule is without feedback, not by the agent's ability to
learn from interaction.* The graded opacity ladder is the instrument. Lead the
demonstration with the **minimal pair** (§2), not the three-environment spread
— the pair varies nothing but the rule and so cannot be waved away as a
confound, which the spread can.

**On wording.** The novelty review's advice was to avoid "substitutable"
because three environments gave only corners of a 2x2. The minimal pair now
fills the 2x2 properly (n=20/cell, crossed, p=1.45e-11), so an interaction
claim IS supported. Still avoid implying a continuous trade-off *surface* —
nothing here measures how many bits of feedback buy how much availability.
"The two channels are jointly sufficient and individually unnecessary" is
exactly what the data show and is safe to write.

---

## 2. What is CONFIRMED vs OPEN

### Confirmed
- **THE HEADLINE FIGURE — the minimal pair, full n, complete crossed interaction.**
  `billing_form` on grok-4.3, identical form/fields/labels/instructions/prefilled
  values, with only the rule's semantic direction flipped:

  | arm | opacity 0 (explicit) | opacity 9 (zero info) |
  |---|---|---|
  | original — digital download → no shipping | 20/20 (100%) | **20/20 (100%)** |
  | counterfactual — physical delivery → no shipping | 20/20 (100%) | **0/20 (0%)** |

  `p = 1.00` at opacity 0; `p = 1.45e-11` at opacity 9. When feedback carries
  the rule, semantics are irrelevant. When it carries nothing, semantics are
  everything. This is an OR gate: recovery happens if the feedback supplies the
  rule OR the agent can generate it, and fails only when both are absent.
  It is simultaneously the answer to the confound objection (nothing varies but
  the rule) and the cleanest statement of the finding. **Lead with this.**
  deepseek arm still running — replication on a second model pending.

- **Generation rate is the mechanism; rated plausibility is not.** n=25/env, blind:

  | env | rated plausibility | generation rate | zero-fact solve |
  |---|---|---|---|
  | billing_form | 4.60 | 25/25 (100%) | 82% |
  | vehicle_form | **5.95 (highest)** | 6/25 (24%) | 0% |
  | form_rules | 1.35 | 0/25 (0%) | 0% |

  Generation reproduces the solve ordering (p=1.2e-08 billing vs vehicle;
  p=0.022 vehicle vs form_rules); plausibility inverts the top two. Grader
  verified against its misses, not just its hits.

- **The divergence itself** (table above). 1000+ episodes, 0 harness errors.
- **The classifier's per-environment failures**, now fixed and regression-tested.

### Open / at risk
- **Rated plausibility is refuted as the mechanism** — superseded by generation
  rate (see Confirmed). Worth reporting in the paper anyway, as a negative
  control that sharpens the recognition-vs-generation distinction: the blind
  rating (n=20/rule, controls anchored 7.00/1.00, scale discriminates) put
  vehicle **5.95** above billing **4.60**, i.e. ranked the two key environments
  backwards against their solve rates. Do not present it as the explanation.
- ~~The 24% gap~~ — **this gap did not exist.** It came from a published table
  that read vehicle_form's opacity-9 cell from the deepseek arm alone (its two
  model arms are sibling dirs, only one carrying a model name, so a `root/**`
  glob reached one). Corrected: 27% pooled, 55% grok. Use
  `scripts/opacity_table.py`, which holds the paths in one registry, rather
  than globbing. With the row restored, cold generation is a clean LOWER BOUND
  on in-task recovery (grok, opacity 9): billing 100→100, vehicle 24→55,
  form_rules 0→0. The task context lifts a rule the model could already
  entertain and lifts an unavailable one by nothing — that asymmetry is the
  mechanism.
- **Zero-shot control v1 was invalid; v2 is running.** v1 used max_steps=14 and
  the budget BOUND: 2 of 4 billing failures had already cleared all three
  shipping fields and ran out of moves before resubmitting. A cold agent must
  also discover the form, and billing needs three edits to vehicle's one, so
  the same budget is far tighter here than in the curriculum arm it is compared
  against. At 28 steps a billing exception solved cold in 12 steps. v2
  (`outputs/zeroshot_control_v2/`, opacity 9 only) is the reportable one; check
  the budget still is not binding before reading it. vehicle_form (0/20) and
  form_rules (0/34) never ATTEMPTED the correct edit even at 14, so their v1
  zeros are real.
- **form_rules may be a floor artifact.** It executed 0/40 exception episodes
  in every condition and model. A floor is as uninformative as billing's
  ceiling.

---

## 3. What is running (all detached; they do not need a live session)

All sweeps are `nohup`'d, write straight to disk, retry on 429 with backoff,
and **skip any cell that already has `run_manifest.json`** — so an interrupted
run resumes without re-paying. As of writing: 7 alive, 71 retries absorbed,
**0 tracebacks**.

| output dir | what | note |
|---|---|---|
| `outputs/isolation2_billing_opacity_sweep/{deepseek,grok}` | billing opacity 4/5/6 fill-in | takes n=10→40 per cell |
| `outputs/isolation3_form_rules_opacity_sweep/{deepseek,grok}` | form_rules opacity 4/5/6 fill-in | same |
| `outputs/zeroshot_control/{deepseek,grok}` | exception tasks, no curriculum | tests the priors channel |
| `outputs/counterfactual_billing/{deepseek,grok}` | flipped-rule arm | the within-env control |
| `outputs/gpt5mini_chained.log` | **queued**, starts when the above finish | 3 envs x opacity {0,9} on `gpt-5.4-mini-1` |

The fill-in matters because tonight's first nulls were run at n=10/arm, which
has **10% power** to detect the effect size in question (simulated). n=40 gives
64%. Four nulls at 10% power are not evidence of absence.

Check progress:
```bash
for f in outputs/*/*/sweep.log; do printf "%-56s %s\n" "$f" "$(grep -c 'Run complete' $f)"; done
```

---

## 4. Bugs found and fixed tonight (all committed, all tested)

1. **Rate-limit death** — an unhandled 429 propagated out of the agent loop and
   killed the whole CLI invocation, losing every remaining task in that run.
   A billing sweep died at run 2/20 this way. Fast-resolving environments issue
   requests fastest and are most exposed, so the unattended sweeps least likely
   to be watched were the ones most likely to need it. Fixed with capped
   exponential backoff honouring `Retry-After`. **71 retries absorbed since.**
2. **Stale-log contamination** — sweep idempotency keys on `run_manifest.json`,
   written last, while the JSONL writers are append-mode. A run killed partway
   left logs but no manifest, was therefore not skipped on resume, and the
   retry appended onto the dead run's episodes. Found one cell with 8 episodes
   for a 5-task curriculum. Repaired; guard truncates only manifest-less dirs.
3. **Classifier: three per-environment failures.** The vehicle_form validation
   did not transfer. billing recall 0.785 (missing "not expected" phrasing, and
   `_CONDITIONAL`'s only condition noun was form_rules' "account type", so every
   conditional statement elsewhere fell through). form_rules precision 0.773
   with **all 17** false positives being reformat-read-as-emptying — and that
   error rate differed by condition (0.30 standard vs 0.13 falsification),
   sitting on the exact axis the metric compares. Also fixed a pre-existing
   ordering bug where "always required for every account type" matched
   `_CONDITIONAL` before `_ALWAYS`, scoring the naive overgeneralized rule as
   the correct conditional one.
   **Not yet re-validated on a fresh seed. Do that before reporting any of
   these numbers** — the sample that found the bugs is now training data.

**Verdict from the blind validation, per environment:**
- `vehicle_form` — P=0.740 R=0.937 κ=0.690, bias uniform. Usable.
- `billing_form` — P=0.973 R=0.785 κ=0.707, bias uniform across condition and
  model. Usable; levels understate by ~5pp, report as a floor.
- `form_rules` — P=0.773 R=0.967 κ=0.747 but **bias sits on the comparison
  axis**. Do not report its per-condition hypothesis numbers. Either
  re-validate after the fix, or drop form_rules' hypothesis metric.

---

## 5. Framing and venue (from the novelty review)

Assessment: **~60% known-in-a-different-setting, 40% new.** "LLMs lean on
priors" is established (Liu et al. arXiv:2412.13645 — priors dominate, removing
demonstrations barely hurts; Wu et al. NAACL 2024 — counterfactual worlds).
**LLF-Bench (arXiv:2312.06853) is the most dangerous prior work**: it already
has a configurable feedback-informativeness ladder *and* randomizes away prior
familiarity as a nuisance. Your difference: you *measure* that factor and
report its interaction. Cite it early and distinguish explicitly.

Genuinely new, per the review: (a) the graded, zero-anchored feedback ladder as
an instrument; (b) the **cliff** — a sharp nonlinearity rather than smooth
decay — which "LLMs use priors" does not predict; (c) the ablation-comparability
corollary. **Lead with (b) and (c), not with "priors matter."**

Also cite proactively: the Wason **content effect** (Griggs & Cox 1982; Cheng &
Holyoak 1985) — familiar content rescues conditional-rule reasoning, arbitrary
content does not. A cogsci-literate reviewer will otherwise say you rediscovered
it. Claim the quantification, not the phenomenon.

---

## 6. Do this next, in order

1. **Read `outputs/hypothesis_generation/generation.json`.** It decides whether
   the semantic account survives at all. Everything else is downstream.
2. **Analyse the counterfactual arm** — if it replicates 100%→0% at n=40, that
   is the paper's strongest single figure.
3. **Re-validate the classifier on a fresh seed** (`--env billing_form`,
   `--env form_rules`, new `--seed`) before quoting any hypothesis number.
4. **Re-run the opacity-ladder analysis at n=40** now the fill-in is done, and
   redo the formation comparison with real power.
5. Decide on form_rules: floor artifact, or keep as the arbitrary anchor.

Useful commands:
```bash
.venv/bin/pytest tests/ -q --ignore=tests/test_end_to_end.py    # 115 passing
.venv/bin/python scripts/build_combined_summary.py --root outputs/<sweep>
```

---

## 7. Standing cautions

- **Do not `git add -A` while subagents are working** — it swept up an agent's
  in-progress edit tonight and mis-attributed it across two commits.
- **Do not tune the classifier on a validation sample.** Fix, then re-validate
  on a fresh seed.
- Raw `outputs/` is gitignored by design (`outputs/*/`). Results live on disk
  only — back them up before any destructive git operation.
- Two confident claims were made and retracted in one session (a "the effect
  doesn't replicate" report that was a metric bug, and a plausibility account
  refuted by its own manipulation check). Check the manipulation check before
  believing the mechanism.
