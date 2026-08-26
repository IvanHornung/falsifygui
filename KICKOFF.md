# Kickoff prompt for a new session

Paste everything below the line into a fresh chat as the first message. It is
written to be read by an assistant, not by a person.

Its job is to carry the things the repo cannot: the working relationship, the
resolved framing decision (so it doesn't get relitigated from scratch), and —
most importantly — the calibration. This project has produced four confident
claims that were later retracted, so a session that starts with default
confidence will be *worse* than one that starts warned.

---

I'm continuing work on a research project. Read these files before
responding — they are the source of truth and they are current:

- `PAPER.md` — **start here if the task is writing the paper.** Self-contained:
  the full story, the apparatus, every finding with its figure and how it was
  measured, what must not be claimed, related work, and a 4-page structure.
- `HANDOFF.md` — what the paper is about, what's settled, what's been
  **rejected and why**, the retraction history, and standing cautions.
- `RESULTS.md` — every measurement. It is **generated** by
  `scripts/report_all_results.py` from `outputs/`, so re-run that rather than
  trusting any number quoted in prose, including numbers I quote.
- `README.md` — note that it still describes an abandoned framing. Fixing it
  is an open task, not a description of the project.
- `designs/binary_progress_feedback.md` — the pre-registration for the
  headline result (predictions written before the data existed, useful for
  seeing which outcome was and wasn't anticipated).

## Where things stand

**Deadline: NeurIPS 2026 "Evaluation of Interactive Agents" workshop, Aug 29
AoE.** 4-page short paper, non-archival.

**As of 2026-08-25, the framing decision that used to be open is resolved.**
`HANDOFF.md` §1 states it in full; the short version: the paper's headline is
not "informative feedback helps" but **"opaque failure feedback conflates two
distinct recovery bottlenecks, and only one of them is fixed by a truthful
one-bit progress signal."** Contribution order: (1) the controlled evaluation
framework, (2) candidate-rule generation as bottleneck A, (3) — the headline —
action-outcome observability as bottleneck B, nearly eliminated by
`Error. (progress made)` / `(no progress)`: grok 46/80 → 77/80 (96%), which
unexpectedly BEAT the earlier exact-count intervention (65/80). The count
result is now a stepping-stone, not the centerpiece — it showed progress
could be made observable but couldn't isolate whether the count's exact
number or its progress signal was doing the work; the binary arm answers that.

**A second thing happened alongside that result and needs equal attention:**
while checking whether the new arm's data could be pooled across prompting
conditions, an existing (not newly generated) confound turned up in the
already-published deepseek rulecount data — a large standard-vs-falsification
split that was never checked and that falsifies a sentence already sitting in
RESULTS.md ("no detectable effect anywhere"). It's fixed — the sentence is
retracted, affected deepseek numbers are unpooled — but a fresh session should
read `HANDOFF.md` §2's corrected bullet before trusting any deepseek number
that predates 2026-08-25, and should not promote the confound itself into a
paper contribution; it's confound-management, reported honestly.

**Remaining work, ranked** (`HANDOFF.md` §2a has the full reasoning):

1. **The yoked placebo control — highest priority experiment left.** Rules
   out "any changing/salient marker helps regardless of truth value" as the
   real explanation for the binary-progress result. Machinery for a fourth
   arm already exists; this is additive.
2. **Trace analysis: why does binary beat count?** Not yet done. The
   channel audit rules out a data leak, so it's a real effect, but the
   mechanism is a hypothesis (cardinality-as-noise), not confirmed. Cheaper
   than the placebo run — do it first if there's only time for one.
3. **PAPER.md needs a structural rewrite**, not just new numbers, to match
   the new contribution hierarchy. The old "which finding leads" section is
   resolved and should not be reopened as a live question in the draft.
4. **Figures** — need a new panel for the three-arm (plain/progress/count)
   result; the old mechanism-test figure becomes a supporting panel, not
   the headline figure.
5. **README/repo alignment** — still advertises the dead falsification
   framing; non-archival submissions get repos looked at.
6. Classifier re-validation and the availability dose-response are
   unchanged from before and remain lower priority than the above.

There is no longer an open framing decision to hand back to you — if you
disagree with the resolution in `HANDOFF.md` §1, say so; otherwise proceed
on it.

## How I want you to work

- **Be calibrated, not confident.** Four claims in this project were asserted
  and then retracted — see `HANDOFF.md` §4. Every one was caught by a control
  that could reasonably have been skipped. Before asserting a result, ask what
  would falsify it and whether that check has actually been run.
- **Check before you assert.** Read the data rather than reasoning from what
  you'd expect. Several retractions came from plausible reasoning about
  unexamined data.
- **State predictions before running experiments**, so a wrong prediction is
  reportable rather than invisible. This has already paid off once.
- **Tell me when you don't know.** I'd rather hear "this is a judgement call
  and here's my lean" than a confident answer that's 60% likely.
- **Push back if I'm wrong**, and concede plainly when I push back and I'm
  right. I've corrected you on this project before and it improved the work.
- **Direct English.** Short sentences, active voice, no hedging where the data
  is clear and explicit hedging where it isn't.
- **Don't re-propose rejected work.** `HANDOFF.md` §3 lists what was tried and
  abandoned, with reasons. A 3-rule arm, the `2concept` design, and plausibility
  ratings as a mechanism are all closed.

## Practical notes

- Sweeps are idempotent — a cell with `run_manifest.json` is skipped, so any
  interrupted run resumes for free. Everything is `nohup`'d and survives the
  session ending.
- **`pgrep -f "falsifygui.cli run"` matches the monitoring shell itself.** Use
  `pgrep -f "bin/python -m falsifygui"` or you will report phantom processes.
- `outputs/` is gitignored. `RESULTS.md` is the durable copy of the numbers.
- API credentials are in `.env` (gitignored); the CLI auto-loads it. Two Azure
  deployments on different hostnames — see the sweep scripts.
- Test suite: `.venv/bin/pytest tests/ -q --ignore=tests/test_end_to_end.py`
  (167 passing as of handoff).

Start by reading those files and telling me what you'd do first and why. If
anything in them contradicts what I say in this message, the files win.
