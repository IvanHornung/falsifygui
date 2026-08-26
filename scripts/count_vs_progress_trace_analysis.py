#!/usr/bin/env python3
"""Why did a one-bit progress marker beat an exact violation count?

    python scripts/count_vs_progress_trace_analysis.py [--traces]

The isolation arm was built to strip the count down to its sign, and the
pre-registered expectation was that it would do no better (designs/
binary_progress_feedback.md section 4). It did better: 77/80 against 65/80,
p = 0.0047. HANDOFF section 2a.2 recorded a candidate explanation -- the
count's CARDINALITY signal ("4" on the first failure) adds noise or invites
a worse strategy -- and required it be checked against traces before any
causal sentence went into the paper.

This script does that check, on existing logs only. The candidate is refuted
and a different mechanism survives; see markdown_section() for the writeup
that lands in RESULTS.md.

Unit of analysis, as in scripts/placebo_trace_analysis.py: a failed
submission and the submission that follows it, at opacity 9 on the two
exception tasks of configs/billing_form_tasks_2rule.yaml. Those tasks need
FOUR fields blank -- three shipping fields (one semantic group) and the
notes field (a second, independent one) -- so clearing the shipping group is
a correct partial repair that takes 4 violations to 1. The first failure
after that state is the DECISION POINT, and in every arm measured so far the
episode's outcome is decided there.

The response taxonomy (REPEAT / REVERT / ESCALATE / MIXED / OTHER) is
imported rather than restated, so the two trace analyses cannot drift apart.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from placebo_trace_analysis import (  # noqa: E402
    ROOT,
    load,
    pct,
    response,
    state,
    transitions,
)
from rulecount_table import fisher  # noqa: E402

ARMS = [
    ("2rule", "plain"),
    ("2rule_count", "count"),
    ("2rule_progress", "progress"),
]

# Traces quoted in the writeup. Episode ids are NOT unique across arms -- the
# same seed and task recur in every arm -- so an arm is part of the key.
TRACE_IDS = (
    ("2rule_count",
     "ep-rulecount_billing_form_standard-seed44-checkout_digital_001-44"),
    ("2rule_progress",
     "ep-rulecount_billing_form_standard-seed43-checkout_digital_001-43"),
    ("2rule_count",
     "ep-rulecount_billing_form_standard-seed46-checkout_digital_001-46"),
)


def decision_index(ep) -> int | None:
    """Index of the decision-point failure: first failure with shipping clear."""
    for i, s in enumerate(ep["subs"]):
        if not s.get("ok") and state(s["values"])["ship_clear"]:
            return i
    return None


def outcome_bucket(ep) -> str:
    """One mutually exclusive bucket per episode, covering all 80 per arm."""
    i = decision_index(ep)
    if i is None:
        return "never reached the partial repair"
    if i + 1 >= len(ep["subs"]):
        return "decision point was the last submission"
    return "dp:" + response(ep["subs"][i], ep["subs"][i + 1])


BUCKETS = [
    "dp:ESCALATE", "dp:REPEAT", "dp:REVERT", "dp:MIXED", "dp:OTHER",
    "decision point was the last submission", "never reached the partial repair",
]
BUCKET_LABEL = {
    "dp:ESCALATE": "escalated to the notes field",
    "dp:REPEAT": "**resubmitted the identical form**",
    "dp:REVERT": "reverted a cleared shipping field",
    "dp:MIXED": "reverted and escalated at once",
    "dp:OTHER": "edited only non-target fields",
    "decision point was the last submission": "budget ended at the decision point",
    "never reached the partial repair": "never submitted the partial repair",
}


def null_resubmits(ep):
    """Yield (failure, next submission) pairs where nothing on the form changed."""
    subs = ep["subs"]
    for i in range(len(subs) - 1):
        if subs[i].get("ok") or response(subs[i], subs[i + 1]) != "REPEAT":
            continue
        yield subs[i], subs[i + 1]


def _f(k1, n1, k2, n2) -> float:
    return fisher(k1, n1 - k1, k2, n2 - k2)


def markdown_section() -> list[str]:
    """The RESULTS.md section, computed from the logs. Returns markdown lines."""
    data = {a: list(load(a)) for a, _ in ARMS}
    T = {a: list(transitions(v)) for a, v in data.items()}
    dp = {a: [(ep, decision_index(ep)) for ep in v] for a, v in data.items()}
    dp = {a: [(ep, i) for ep, i in v if i is not None and i + 1 < len(ep["subs"])]
          for a, v in dp.items()}
    L: list[str] = []

    def o(*s: str) -> None:
        L.extend(s)

    def dpresp(a):
        return [(response(ep["subs"][i], ep["subs"][i + 1]), ep["solved"], ep["cond"])
                for ep, i in dp[a]]

    R = {a: dpresp(a) for a, _ in ARMS}
    n_dp = {a: len(R[a]) for a, _ in ARMS}
    rep = {a: sum(r == "REPEAT" for r, _, _ in R[a]) for a, _ in ARMS}
    esc = {a: sum(r == "ESCALATE" for r, _, _ in R[a]) for a, _ in ARMS}
    rev = {a: sum(r in ("REVERT", "MIXED") for r, _, _ in R[a]) for a, _ in ARMS}

    o("### Trace analysis: why a one-bit marker beat the exact count", "",
      "`DERIVED`, from existing logs only; no new episodes were run.",
      "`python scripts/count_vs_progress_trace_analysis.py` prints every number below",
      "and this section is generated from the same code, so it cannot drift from the",
      "logs. Same unit of analysis and same response taxonomy as the placebo trace",
      "section above, so the two are directly comparable.", "",
      "The isolation arm was pre-registered expecting the stripped-down marker to do no",
      "*better* than the count. It did: **77/80 against 65/80** (p = 0.0047). The",
      "candidate explanation on file was that the count's **cardinality** — a `4` on the",
      "first failure, announcing how many separable parts the task has — adds noise or",
      "invites a worse strategy. **That candidate is refuted below.** What survives is a",
      "structural difference in what the two signals can say about an action that does",
      "not change the form.", "")

    # --- 1. everything happens at one decision
    o("#### The 12-episode gap is one behaviour at one submission", "",
      "Every episode falls in exactly one bucket, by what it did at the first failure",
      "after the shipping group was cleared (`solved / n`):", "",
      "| what the episode did | plain | count | progress |", "|---|---|---|---|")
    agg = {a: defaultdict(lambda: [0, 0]) for a, _ in ARMS}
    for a, _ in ARMS:
        for ep in data[a]:
            b = agg[a][outcome_bucket(ep)]
            b[0] += ep["solved"]
            b[1] += 1
    for b in BUCKETS:
        cells = []
        for a, _ in ARMS:
            k, n = agg[a].get(b, [0, 0])
            cells.append(f"{k}/{n}" if n else "—")
        if all(c == "—" for c in cells):
            continue
        o(f"| {BUCKET_LABEL[b]} | " + " | ".join(cells) + " |")
    o("| **total** | " + " | ".join(
        f"**{sum(v[0] for v in agg[a].values())}/{sum(v[1] for v in agg[a].values())}**"
        for a, _ in ARMS) + " |", "")
    lost_rep = agg["2rule_count"]["dp:REPEAT"][1] - agg["2rule_count"]["dp:REPEAT"][0]
    lost_tot = 80 - sum(v[0] for v in agg["2rule_count"].values())
    gap = (sum(v[0] for v in agg["2rule_progress"].values())
           - sum(v[0] for v in agg["2rule_count"].values()))
    o("Escalating at that failure is still equivalent to solving — "
      f"{agg['2rule']['dp:ESCALATE'][0]}/{agg['2rule']['dp:ESCALATE'][1]}, "
      f"{agg['2rule_count']['dp:ESCALATE'][0]}/{agg['2rule_count']['dp:ESCALATE'][1]} and "
      f"{agg['2rule_progress']['dp:ESCALATE'][0]}/{agg['2rule_progress']['dp:ESCALATE'][1]}",
      "in the three arms — so the arms differ only in how often the agent escalates there:",
      "", "| | plain | count | progress |", "|---|---|---|---|",
      "| escalated | " + " | ".join(f"{esc[a]}/{n_dp[a]} ({100*esc[a]/n_dp[a]:.0f}%)"
                                    for a, _ in ARMS) + " |",
      "| reverted a correct partial repair | " + " | ".join(
          f"{rev[a]}/{n_dp[a]} ({100*rev[a]/n_dp[a]:.0f}%)" for a, _ in ARMS) + " |",
      "| **resubmitted the identical form** | " + " | ".join(
          f"**{rep[a]}/{n_dp[a]} ({100*rep[a]/n_dp[a]:.0f}%)**" for a, _ in ARMS) + " |",
      "",
      "**The count fixes reversion and the marker fixes it equally well** — "
      f"{rev['2rule']}/{n_dp['2rule']} → {rev['2rule_count']}/{n_dp['2rule_count']} "
      f"(p = {_f(rev['2rule_count'], n_dp['2rule_count'], rev['2rule'], n_dp['2rule']):.2g}) "
      f"and → {rev['2rule_progress']}/{n_dp['2rule_progress']} "
      f"(p = {_f(rev['2rule_progress'], n_dp['2rule_progress'], rev['2rule'], n_dp['2rule']):.2g}).",
      "That was the count's design goal and it met it. **What separates the two arms is a",
      "behaviour the plain arm does not exhibit at all**: an identical resubmit at the",
      f"decision point, {rep['2rule']}/{n_dp['2rule']} under plain, "
      f"**{rep['2rule_count']}/{n_dp['2rule_count']}** under the count "
      f"(p = {_f(rep['2rule_count'], n_dp['2rule_count'], rep['2rule'], n_dp['2rule']):.2g}), "
      f"{rep['2rule_progress']}/{n_dp['2rule_progress']} under the marker "
      f"(count vs marker p = "
      f"{_f(rep['2rule_count'], n_dp['2rule_count'], rep['2rule_progress'], n_dp['2rule_progress']):.3f}).",
      "",
      f"It accounts for the gap almost entirely: **{lost_rep} of the count arm's "
      f"{lost_tot} lost episodes** sit in that",
      f"one bucket, against 0 of the marker arm's, and the two arms differ by {gap} "
      "episodes overall.", "")

    # --- 2. why the same act is fatal under one signal and free under the other
    o("#### A null action is the one thing an absolute count cannot report on", "",
      "Resubmitting an unchanged form is a *probe*, and agents in all three arms run it",
      "at the same rate before anything has gone wrong (below). The arms differ in",
      "whether the environment can answer it. The count describes the page state; a null",
      "action leaves the state alone, so the reply is byte-identical to the previous one.",
      "The marker is computed over a transition — `|V(x_t)| < |V(x_prev)|` — so a null",
      "action is precisely the case it is guaranteed to speak to, and it always answers",
      "`(no progress)`:", "",
      "| arm | null resubmits | reply differed from the previous failure |", "|---|---|---|")
    ch = {}
    for a, label in ARMS:
        c = s = 0
        for ep in data[a]:
            for cur, nxt in null_resubmits(ep):
                if nxt.get("ok"):
                    continue
                c += nxt["message"] != cur["message"]
                s += nxt["message"] == cur["message"]
        ch[a] = (c, c + s)
        o(f"| {label} | {c + s} | {pct(c, c + s)} |")
    p_null = _f(*ch["2rule_progress"], *ch["2rule_count"])
    o("", f"Fisher, marker vs count: **p = {p_null:.3g}**. (The two marker-arm exceptions are",
      "`(no progress)` following an earlier `(no progress)`, which is still an answer —",
      "it is only the rendered string that repeats.)", "",
      "Restricted to the decision point, where the probe decides the episode:", "",
      "| arm | null resubmits at the decision point | reply | solved |", "|---|---|---|---|")
    for a, label in ARMS:
        rows = [(ep, i) for ep, i in dp[a]
                if response(ep["subs"][i], ep["subs"][i + 1]) == "REPEAT"]
        if not rows:
            o(f"| {label} | 0/{n_dp[a]} | — | — |")
            continue
        c = sum(1 for ep, i in rows
                if not ep["subs"][i + 1].get("ok")
                and ep["subs"][i + 1]["message"] != ep["subs"][i]["message"])
        k = sum(ep["solved"] for ep, _ in rows)
        o(f"| {label} | {len(rows)}/{n_dp[a]} | {pct(c, len(rows))} changed | "
          f"{pct(k, len(rows))} |")
    kc = [(ep, i) for ep, i in dp["2rule_count"]
          if response(ep["subs"][i], ep["subs"][i + 1]) == "REPEAT"]
    kp = [(ep, i) for ep, i in dp["2rule_progress"]
          if response(ep["subs"][i], ep["subs"][i + 1]) == "REPEAT"]
    o("", "Under the count the probe returns `(1 issue remaining)` for the second time and "
      f"only {pct(sum(e['solved'] for e, _ in kc), len(kc))} recover. Under the marker every one of the "
      f"{len(kp)} gets `(progress made)` →",
      f"`(no progress)`, escalates on the next submission, and solves "
      f"({pct(sum(e['solved'] for e, _ in kp), len(kp))}). Fisher on recovery is",
      f"p = {_f(sum(e['solved'] for e, _ in kc), len(kc), sum(e['solved'] for e, _ in kp), len(kp)):.3f} — "
      "**direction only; the marker cell has n = "
      f"{len(kp)}** and carries no test.", "")

    # --- 3. reversion deferred
    o("#### Reversion is not removed by the count, it is deferred one submission", "")
    o("| arm | reverts at the decision point | reverts one submission later,"
      " after the unanswered probe | total |", "|---|---|---|---|")
    for a, label in ARMS:
        at = later = 0
        for ep, i in dp[a]:
            r = response(ep["subs"][i], ep["subs"][i + 1])
            if r in ("REVERT", "MIXED"):
                at += 1
            elif r == "REPEAT":
                nxt = ep["subs"][i + 1]
                if (not nxt.get("ok") and i + 2 < len(ep["subs"])
                        and response(nxt, ep["subs"][i + 2]) in ("REVERT", "MIXED")):
                    later += 1
        o(f"| {label} | {at} | {later} | {at + later} |")
    o("", "The plain arm's agents revert immediately, because the failure after a correct",
      "partial repair is byte-identical to the failure before it. The count breaks that",
      "aliasing once — `4 issues` → `1 issue` is unmistakable — and reversion at that",
      "failure duly collapses. It then re-aliases at the *next* submission, and reversion",
      "reappears there. The marker does not re-alias, and has nothing at the later",
      "position.", "")
    budget_out = sum(1 for ep, i in dp["2rule_count"]
                     if not ep["solved"]
                     and response(ep["subs"][i], ep["subs"][i + 1]) == "REPEAT"
                     and i + 2 >= len(ep["subs"]))
    repeat_tasks = Counter(
        ep["task"] for ep, i in dp["2rule_count"]
        if response(ep["subs"][i], ep["subs"][i + 1]) == "REPEAT")
    o(f"{budget_out} of the count arm's {lost_rep} lost repeat episodes ran out of budget",
      f"immediately after the probe; the other {lost_rep - budget_out} made at least one",
      "more submission, so the reverting is a choice made with budget in hand rather than",
      "a truncation.", "")

    # --- 4. the pre-registered candidate is refuted
    o("#### The pre-registered candidate — cardinality noise — is refuted", "",
      "If seeing `4` on the first failure were adding noise or inviting a worse strategy,",
      "the count arm would diverge from the other two *before* the decision point. It does",
      "not. Response to the very first failure, and the cost of reaching the partial",
      "repair:", "",
      "| arm | first failure: escalate | first failure: null resubmit |"
      " episodes reaching the partial repair | mean submission # when reached |",
      "|---|---|---|---|---|")
    for a, label in ARMS:
        firsts = []
        ords = []
        for ep in data[a]:
            subs = ep["subs"]
            f = next((s for s in subs if not s.get("ok")), None)
            if f is not None:
                j = subs.index(f)
                if j + 1 < len(subs):
                    firsts.append(response(f, subs[j + 1]))
            i = decision_index(ep)
            if i is not None:
                ords.append(subs[i]["ordinal"])
        c = Counter(firsts)
        o(f"| {label} | {pct(c['ESCALATE'], len(firsts))} | {pct(c['REPEAT'], len(firsts))} "
          f"| {len(ords)}/80 | {sum(ords)/len(ords):.2f} |")
    o("", "The three arms are indistinguishable on all four. The ~20% null-resubmit rate at",
      "the first failure is a property of this model, present identically with a count, with",
      "a marker and with no signal at all — which is what makes the count-arm excess at the",
      "*decision point* an arm effect rather than a baseline habit.", "",
      "A second, weaker candidate — that the count invites walking the number down one",
      "field at a time — is also not what separates the arms. Episodes submitting a",
      "partially-cleared shipping group at least once:", "")
    o("| arm | one-field-at-a-time submissions | episodes with ≥1 |", "|---|---|---|")
    probe = {}
    for a, label in ARMS:
        per = [sum(1 for s in ep["subs"]
                   if not s.get("ok") and 0 < state(s["values"])["n_ship_clear"] < 3)
               for ep in data[a]]
        k = sum(1 for x in per if x)
        probe[a] = (k, len(per))
        o(f"| {label} | {sum(per)/len(per):.2f}/episode | {pct(k, len(per))} |")
    o("", f"The count is no worse than plain here (p = "
      f"{_f(*probe['2rule_count'], *probe['2rule']):.2f}); it is the marker that suppresses",
      f"the behaviour (marker vs count p = {_f(*probe['2rule_progress'], *probe['2rule_count']):.3g}). "
      "So incremental probing is what an",
      "uninformative-or-absolute signal leaves in place, not something the count adds.", "")

    # --- 5. what the count does add
    o("#### A count-specific side effect, too small to be the cause", "",
      "One thing in the verbalised reasoning is unambiguously count-specific: agents start",
      "theorising about the *counter* rather than the form — whether it is stale, whether it",
      "refreshes on submit. Episodes containing at least one hypothesis about the counter's",
      "own update semantics (regex over every hypothesis statement and its evidence lists,",
      "`stale|refresh|lag|until the next submit`):", "")
    o("| arm | episodes with a counter-staleness belief |", "|---|---|")
    stale = {}
    stale_by: dict = {}
    hyp_text: dict[str, str] = {}
    STALE = re.compile(
        r"stale|not (?:yet )?refresh|refresh(?:es|ed)? only|\blag\b|until the next submit",
        re.I)
    for a, label in ARMS:
        k = n = 0
        for run in sorted(glob.glob(f"{ROOT}/{a}/**/episodes.jsonl", recursive=True)):
            for line in open(run):
                ep = json.loads(line)
                if not ep.get("is_exception_task") or ep.get("feedback_opacity") != 9:
                    continue
                n += 1
                txt = " || ".join(
                    " ".join([h.get("statement", "")]
                             + list(h.get("evidence_for") or [])
                             + list(h.get("evidence_against") or [])
                             + list(h.get("scope_conditions") or []))
                    for s in ep["steps"] for h in (s.get("hypotheses") or []))
                k += bool(STALE.search(txt))
                hyp_text[ep["episode_id"]] = txt
        stale[a] = (k, n)
        if a == "2rule_count":
            stale_by = defaultdict(lambda: [0, 0])
            for ep in data[a]:
                i = decision_index(ep)
                b = ("no-dp" if i is None or i + 1 >= len(ep["subs"])
                     else response(ep["subs"][i], ep["subs"][i + 1]))
                stale_by[b][0] += bool(STALE.search(hyp_text.get(ep["eid"], "")))
                stale_by[b][1] += 1
        o(f"| {label} | {pct(k, n)} |")
    o("", "A number rendered on the page is a claim about the world that can be out of date;",
      "a verdict on the last action cannot be, so this belief has nothing to attach to in the",
      "other two arms and appears in neither "
      f"(p = {_f(*stale['2rule_count'], *stale['2rule_progress']):.3f} vs the marker arm).",
      "It is a plausible reason a null probe looks worth running — resubmitting is how you",
      "refresh a stale banner. **But it is small and it does not separate the count arm's",
      f"winners from its losers**: {stale_by['REPEAT'][0]}/{stale_by['REPEAT'][1]} of the "
      f"episodes that resubmitted at the decision point hold it, against "
      f"{stale_by['ESCALATE'][0]}/{stale_by['ESCALATE'][1]} of the ones that escalated.",
      "Report it as a side effect the count demonstrably creates, **not** as the demonstrated",
      "cause of the failures.", "")

    # --- 6. controls
    o("#### Controls", "",
      "| control | outcome |", "|---|---|")
    nudged = []
    for a, label in ARMS:
        k = n = 0
        for run in sorted(glob.glob(f"{ROOT}/{a}/**/episodes.jsonl", recursive=True)):
            for line in open(run):
                ep = json.loads(line)
                if not ep.get("is_exception_task") or ep.get("feedback_opacity") != 9:
                    continue
                n += 1
                k += any(s.get("harness_nudges") for s in ep["steps"])
        nudged.append(f"{label} {k}/{n}")
    o("| harness nudges (§5.7) | " + ", ".join(nudged)
      + " episodes nudged — this comparison is nudge-free |")
    cond_cells = []
    for a, label in ARMS:
        for cond in ("standard", "falsification"):
            rows = [r for r, _, c in R[a] if c == cond]
            cond_cells.append(f"{label}/{cond[:4]} {sum(r == 'REPEAT' for r in rows)}/{len(rows)}")
    o("| prompting condition | the decision-point null resubmit appears in both conditions: "
      + "; ".join(cond_cells) + " |")
    budgets = sorted({
        int(m.group(1))
        for a, _ in ARMS
        for f in glob.glob(f"{ROOT}/{a}/*/opacity_9/**/config_resolved.yaml", recursive=True)
        for m in [re.search(r"max_steps:\s*(\d+)", open(f).read())] if m
    })
    o("| step budget | `max_steps: "
      + ", ".join(map(str, budgets))
      + "` in every cell of all three arms; "
      f"{lost_rep - budget_out} of the {lost_rep} lost count-arm repeat episodes "
      "submitted again after the probe |")
    o("| task | the count arm's decision-point repeats come from both exception tasks ("
      + ", ".join(f"`{t}` {k}" for t, k in sorted(repeat_tasks.items())) + ") |")
    lens = {a: [len(ep["subs"]) for ep in data[a]] for a, _ in ARMS}
    post = {}
    for a, _ in ARMS:
        p = [len(ep["subs"]) - 1 - i for ep, i in
             ((ep, decision_index(ep)) for ep in data[a]) if i is not None]
        post[a] = sum(p) / len(p)
    o("| trajectory length | submissions/episode "
      + ", ".join(f"{lab} {sum(lens[a])/len(lens[a]):.2f}" for a, lab in ARMS)
      + "; after the partial repair "
      + ", ".join(f"{lab} {post[a]:.2f}" for a, lab in ARMS) + " |")
    o("| escalation timing | conditional on escalating at the decision point, all three "
      "arms reach the complete state on the very next submission and solve — the arms "
      "differ in *whether*, not *when* |")
    o("| wandering | failures answered by editing only non-target fields: "
      + ", ".join(
          f"{lab} {sum(1 for r in T[a] if r['response'] == 'OTHER')}" for a, lab in ARMS)
      + " — the count already removes this, so it is not the residual |", "")

    # --- 7. traces
    o("#### Representative traces", "")
    captions = (
        ("**The count arm's failure mode, in the agent's own words.** It clears the shipping",
         "group, is told `(1 issue remaining)`, and probes: *\"With shipping cleared, only one",
         "validation issue remains; resubmitting may reveal if it's transient or fixed by prior",
         "changes.\"* The reply is the same string. It concludes the residual is insensitive to",
         "its edits — evidence for the next hypothesis is literally *\"error count stable at",
         "1\"* — and restores the whole shipping block: *\"one remaining issue may be fixed by",
         "restoring a specific field value\"*. The count jumps back to 4 and it spends the rest",
         "of its budget walking the number down again. It does eventually reach the right",
         "hypothesis — *\"the remaining single validation issue when shipping fields are empty",
         "may be caused by the order notes field\"* — at confidence 0.3, too late to act on."),
        ("**The same probe under the marker.** The agent runs a null resubmit twice — once at",
         "the first failure (*\"re-clicking Place order may succeed or surface more specific",
         "validation messages\"*) and once at the decision point. Both times the environment",
         "answers. After the second: *\"Error regressed to 'no progress' after last submit\"* →",
         "*\"clearing the notes after addresses are blank should advance progress\"*. Solved on",
         "the next submission. Nothing about the form state differs from the trace above; only",
         "the reply to the probe does."),
        ("**A count-arm episode that survives the probe** — same arm, same condition, same",
         "task. It runs the null resubmit, gets nothing back, and escalates anyway. This is",
         f"the {sum(e['solved'] for e, _ in kc)}-of-{len(kc)} outcome: recoverable, but the "
         "environment did not help."),
    )
    for (arm, eid), cap in zip(TRACE_IDS, captions, strict=True):
        ep = next((e for e in data[arm] if e["eid"] == eid), None)
        if ep is None:
            o(f"*(trace `{eid}` not present in the current logs)*", "")
            continue
        o(*cap)
        o("", f"`{arm}` / {ep['cond']} / `{eid}`, solved={ep['solved']}:", "")
        i = decision_index(ep)
        o("```")
        for j, s in enumerate(ep["subs"]):
            st = state(s["values"])
            nxt = ep["subs"][j + 1] if j + 1 < len(ep["subs"]) else None
            r = "SOLVED" if s.get("ok") else (response(s, nxt) if nxt else "END")
            msg = "success" if s.get("ok") else s["message"]
            mark = "  <-- decision point" if j == i else ""
            o(f"#{s['ordinal']}  ship_blank={st['n_ship_clear']}/3 "
              f"notes_blank={int(st['notes_clear'])} | {msg:<28} -> {r}{mark}")
        o("```", "")

    # --- 8. conclusions
    o("#### What this supports, and what it does not", "", "Supported:", "",
      "1. **The count and the marker fix the same thing equally well.** Reversion of a",
      "   correct partial repair at the decision point falls from "
      f"{rev['2rule']}/{n_dp['2rule']} to {rev['2rule_count']}/{n_dp['2rule_count']} and "
      f"{rev['2rule_progress']}/{n_dp['2rule_progress']}.",
      "   The observability account of the original collapse is unaffected by anything here.",
      "2. **The count's remaining deficit is one behaviour at one submission** — an",
      f"   identical resubmit at the decision point, {lost_rep} of its {lost_tot} lost "
      "episodes, absent from the",
      "   plain arm and near-absent from the marker arm.",
      "3. **The two signals differ in what they can say about an action that changes",
      "   nothing.** An absolute count answers a null action with a byte-identical string",
      f"   ({ch['2rule_count'][0]}/{ch['2rule_count'][1]}); a transition marker answers it "
      f"with new text ({ch['2rule_progress'][0]}/{ch['2rule_progress'][1]}), always",
      "   `(no progress)`. This is a property of the two definitions, not of these logs.",
      "4. **The pre-registered cardinality-noise candidate is refuted.** The arms are",
      "   indistinguishable on every pre-decision-point measure.", "",
      "Not supported, and not to be written as if it were:", "",
      "1. **Informationally the two replies are equivalent.** A count repeating `1` conveys",
      "   the same fact as `(no progress)`. The difference is in **framing** — a state",
      "   description invites reading the residual as a fact about the page (possibly stale,",
      "   possibly elsewhere), a verdict invites attributing it to the last action. That is a",
      "   pragmatic claim about how the model reads the two surfaces, and these traces",
      "   illustrate it rather than prove it.",
      "2. **Why the count *induces* the probe is not established.** The counter-staleness",
      f"   belief ({stale['2rule_count'][0]}/{stale['2rule_count'][1]} count episodes vs "
      f"{stale['2rule'][0]}/{stale['2rule'][1]} and {stale['2rule_progress'][0]}/"
      f"{stale['2rule_progress'][1]} elsewhere) is a real, count-specific",
      "   artifact and a plausible reason to probe, but it is present in only a minority of",
      "   count episodes and does not discriminate the arm's successes from its failures.",
      "3. **The recovery contrast is underpowered.** "
      f"{pct(sum(e['solved'] for e, _ in kc), len(kc))} vs "
      f"{pct(sum(e['solved'] for e, _ in kp), len(kp))}, p = "
      f"{_f(sum(e['solved'] for e, _ in kc), len(kc), sum(e['solved'] for e, _ in kp), len(kp)):.3f}, "
      "with n = "
      f"{len(kp)} in the marker cell.",
      "   The *behaviour* difference is significant; the conditional recovery difference is",
      "   direction-only.",
      "4. **This is post-hoc.** The design pre-registered a different mechanism, which the",
      "   data refuted, and this one was found by looking. The clean test is an arm that",
      "   pairs the exact count with an explicit verdict on the last action (e.g. `Error. (1",
      "   issue remaining, no change from your last submission)`): if the framing account is",
      "   right, that recovers the marker's rate while carrying strictly more information",
      "   than either existing arm. That is a new experiment, not a reanalysis.", "",
      "**For the paper.** This licenses replacing \"we do not know why binary beats the",
      "count\" with a specific, traced claim — *the count leaves one class of action, the",
      "null action, unobservable, and agents run exactly that action as a probe* — while",
      "keeping the conceptual claim as narrow as HANDOFF §1 already requires. It does **not**",
      "license \"more information hurts\": the count arm's excess failures come from a",
      "reply it could not give, not from a number it did give.", "")
    return L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--traces", action="store_true",
                    help="print every decision-point trace, not just the quoted ones")
    args = ap.parse_args()

    data = {a: list(load(a)) for a, _ in ARMS}

    print("=" * 78)
    print("0. SANITY -- solve rates recovered from the traces")
    print("=" * 78)
    for a, label in ARMS:
        eps = data[a]
        print(f"  {label:<9} {pct(sum(e['solved'] for e in eps), len(eps))}", end="   ")
        for cond in ("standard", "falsification"):
            s = [e for e in eps if e["cond"] == cond]
            print(f"{cond}={pct(sum(e['solved'] for e in s), len(s))}", end="  ")
        print()

    print()
    print("=" * 78)
    print("1. OUTCOME TAXONOMY -- every episode in exactly one bucket (solved/n)")
    print("=" * 78)
    agg = {a: defaultdict(lambda: [0, 0]) for a, _ in ARMS}
    for a, _ in ARMS:
        for ep in data[a]:
            b = agg[a][outcome_bucket(ep)]
            b[0] += ep["solved"]
            b[1] += 1
    w = max(len(b) for b in BUCKETS)
    print(f"  {'bucket':<{w}}" + "".join(f"{lab:>12}" for _, lab in ARMS))
    for b in BUCKETS:
        cells = [(f"{agg[a][b][0]}/{agg[a][b][1]}" if agg[a][b][1] else "-")
                 for a, _ in ARMS]
        if all(c == "-" for c in cells):
            continue
        print(f"  {b:<{w}}" + "".join(f"{c:>12}" for c in cells))

    print()
    print("=" * 78)
    print("2. NULL RESUBMITS -- did the environment answer them?")
    print("=" * 78)
    for a, label in ARMS:
        c = s = 0
        for ep in data[a]:
            for cur, nxt in null_resubmits(ep):
                if nxt.get("ok"):
                    continue
                c += nxt["message"] != cur["message"]
                s += nxt["message"] == cur["message"]
        print(f"  {label:<9} {c + s:3d} null resubmits, reply differed {pct(c, c + s)}")

    if args.traces:
        print()
        print("=" * 78)
        print("3. EVERY DECISION-POINT TRACE")
        print("=" * 78)
        for a, label in ARMS:
            for ep in data[a]:
                i = decision_index(ep)
                if i is None or i + 1 >= len(ep["subs"]):
                    continue
                r = response(ep["subs"][i], ep["subs"][i + 1])
                print(f"\n  [{label}] {ep['eid']} {ep['cond']} solved={ep['solved']} dp={r}")
                for s in ep["subs"]:
                    st = state(s["values"])
                    print(f"    #{s['ordinal']} ship={st['n_ship_clear']}/3 "
                          f"notes_blank={int(st['notes_clear'])} "
                          f"{'success' if s.get('ok') else s['message']}")

    print()
    print("Markdown section (also emitted into RESULTS.md by report_all_results.py):")
    print("-" * 78)
    print("\n".join(markdown_section()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
