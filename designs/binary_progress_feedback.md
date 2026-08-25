# Binary progress feedback — isolating progress information from cardinality

**Status: design + predictions + falsification criteria, registered before any
episodes are generated.** Written 2026-08-25.

---

## 1. The objection this exists to answer

The mechanism test for Finding B replaces `Error.` with
`Error. (N issues remaining)` in the two-rule billing arm at opacity 9, and
recovery goes from 46/80 to 65/80 on grok (p = 0.0019), with reversions of
correct edits falling from 1.10 to 0.30 per episode. The story is that the
count makes *partial progress observable*, so a correct-but-incomplete fix
stops looking identical to a useless one.

A skeptical reviewer can read the same result a different way. `N` carries two
things at once:

1. **a progress signal** — 4 became 1, so the last edit helped;
2. **a cardinality signal** — a "4" on the very first failure says the task has
   at least four separable parts, before the agent has done anything.

(2) is task-structure information. An agent told "4" on submission one learns
that its one-rule hypothesis cannot be the whole story, and that it should keep
looking after the shipping group is clear. That is a different mechanism from
the one the paper claims, and the current design cannot separate them.

## 2. The manipulation

A third feedback channel at opacity 9, identical to the count arm except that
the marker is binary:

```
progress = |V(x_t)| < |V(x_previous failed submission)|
```

- `Error. (progress made)` when the violation set strictly shrank;
- `Error. (no progress)` otherwise;
- bare `Error.` on the **first** failed submission of an episode, which has no
  predecessor.

Computed server-side from the latent violation set — never from the agent's own
account of what it changed, which is the thing under test. It discloses no
field identity, no rule identity, no corrective action, and no cardinality.
Anything that is not a strict decrease is one bucket: unchanged, lateral
(traded one violation for another), and regressed all read `(no progress)`,
because a three-valued marker would leak the sign of the change and with it
part of the cardinality signal.

This channel is **strictly weaker** than the count. The count implies the
binary marker; the binary marker does not imply the count. That is what makes
the comparison interpretable in one direction: if binary recovers most of the
count's effect, the extra information in `N` was not doing the work.

### The first-failure rung, and why it is bare

Bare `Error.` was chosen over a neutral filler like `(no comparison)`. The
absence of a marker is perfectly correlated with "this is your first failure",
which the agent already knows from its own trajectory, so it discloses nothing
new — and crucially no cardinality, which a filler token would also avoid but
at the cost of one more piece of surface text with no counterpart in the count
arm. **This is a real asymmetry with the count arm**, where every message
including the first carries a parenthetical, and it is stated here rather than
discovered later: the count arm has one disclosure the progress arm does not,
by construction, and that disclosure is exactly the cardinality signal under
test.

## 3. What is held fixed

Everything except the feedback channel: the same task file
(`configs/billing_form_tasks_2rule.yaml`), the same run configs
(`configs/rulecount_billing_form_{standard,falsification}.yaml`), the same
model, prompts, 16-step action horizon, agent implementation, persistent
memory, seeds (42 + repeat), temperature convention (repeat 0 at 0.0, repeats
1–19 at 0.7), and success criterion. 20 repeats × 2 prompting conditions × 2
exception tasks = **80 exception episodes**, matching the plain and count arms
cell for cell.

The arm runs on its own port. `ensure_app_running` reuses any healthy server on
the port, and the feedback arms are per-process env-var switches, so a
collision would silently run the wrong condition. `/health` now reports the
arm and the runner refuses to reuse a server whose arm differs from its own;
the manifest records the pid and both arm flags.

## 4. Predictions, stated before the data exists

Reference cells, grok, billing 2-rule, opacity 9: plain **46/80 (57%)**, count
**65/80 (81%)**.

| outcome | binary progress | what it would mean |
|---|---|---|
| **A** | ≥ 62/80, and not distinguishable from count | progress information alone is sufficient; cardinality is not doing the work. The strongest result for the paper. |
| **B** | between 52 and 62/80 | both matter — a real progress effect, plus a genuine cardinality contribution. Weakens the clean story but is still a mechanism result, and is more informative than A about *what* the count adds. |
| **C** | ≈ 46/80, not distinguishable from plain | the count works through task structure, not progress visibility. **This falsifies the paper's current mechanism claim** and it must be reported as such, not reframed. |
| **D** | < 46/80 | the marker actively hurts — most likely `(no progress)` reading as "your hypothesis is wrong" rather than "not yet complete". Would need its own explanation and would not rescue the claim. |

**My prediction is B, nearer its top end** — around 58–63/80. Reasoning: the
traces show agents reverting a *correct* shipping-group edit after a
byte-identical failure, which the binary marker fixes directly. But the count
also tells an agent on failure one that more than one thing is wrong, and the
rule-B design doc shows rule B is not on the agent's radar until a submit has
failed. Some of the count's effect is plausibly that early prompt to keep
looking, which the binary marker does not supply. I expect to recover most, not
all, of the effect.

Recording this so that outcome A, if it happens, is a *beaten* prediction
rather than a confirmed one — and so that C cannot be quietly reinterpreted.

## 5. Secondary and diagnostic measures, also pre-declared

- **Reversions per episode** (the behavioural signature). If binary progress
  raises the solve rate, it should also cut reversions. A solve-rate gain with
  reversions unchanged would mean the marker helps by some other route, and
  the mechanism story would be in trouble even under outcome A.
- **Marker fidelity**: the fraction of `(progress made)` markers that followed
  a genuinely correct partial edit. Logged latently in every arm
  (`n_violations`, `n_violations_previous`, `progress` on every
  `submission_failed` event) so the plain arm has the same columns and the
  comparison is not one-sided.
- **Prompting condition** (standard vs falsification) is checked for a null, as
  everywhere else in this project, before pooling.

## 6. What would make me distrust the result

- Any cell whose manifest reports a `feedback_arm` other than
  `show_progress: true` / `show_violation_count: false`.
- Markers appearing on first failures, or any digit reaching the page.
- A solve rate at or near ceiling (≥ 78/80), which would suggest the arm
  accidentally leaked more than intended rather than that the mechanism is
  strong; check the rendered messages before believing it.
