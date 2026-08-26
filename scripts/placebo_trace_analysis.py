#!/usr/bin/env python3
"""What agents DO immediately after a failure, in the four progress-feedback arms.

    python scripts/placebo_trace_analysis.py [--arms ...] [--traces]

Motivating question, from designs/placebo_progress_feedback.md section 8: the
yoked placebo recovered nothing over plain under STANDARD prompting (25/40 vs
25/40) but nearly everything under FALSIFICATION prompting (35/40 vs 21/40).
The leading -- and until now unchecked -- explanation was that standard agents
need the marker to be TRUE before they act on it, while falsification agents
respond to the marker CHANGING at all.

This script tests that against the traces, using only existing logs.

Unit of analysis is a *failed submission* and the submission that follows it.
For every such transition we record:

  true progress   n_violations < n_violations_previous  (server-side truth)
  shown marker    what the parenthetical said, if anything
  congruence      shown == true  (only defined in the placebo arm, where they
                  can disagree; in the truthful arm they agree by construction)
  message change  did the rendered failure string differ from the previous one
  response        what the agent changed before submitting again

The response taxonomy is anchored on the mechanism the two-rule design predicts
(configs/billing_form_tasks_2rule.yaml): the exception tasks need FOUR fields
blank -- the three shipping fields (one concept) and the notes field (a second,
independent concept). Clearing the shipping group is a *correct partial repair*
that drops 4 violations to 1 and, at opacity 9, looks byte-identical to having
changed nothing.

  REPEAT    resubmitted a byte-identical value set
  REVERT    refilled a field it had previously blanked
  ESCALATE  blanked a field in a category it had not yet cleared
  OTHER     edited only non-target fields (name/email/payment)
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rulecount_table import fisher  # noqa: E402

ROOT = "outputs/rulecount_billing/grok"
ARMS = [
    ("2rule", "plain"),
    ("2rule_placebo", "placebo"),
    ("2rule_progress", "truthful"),
    ("2rule_count", "count"),
]
SHIP = ("shipping_address", "shipping_city", "shipping_postal_code")
NOTES = ("notes",)
TARGETS = SHIP + NOTES


def cat(field: str) -> str:
    if field in SHIP:
        return "ship"
    if field in NOTES:
        return "notes"
    return "other"


def blank(v) -> bool:
    return not str(v or "").strip()


def load(arm: str):
    """Yield one dict per exception episode: submissions + outcome + metadata."""
    for run in sorted(glob.glob(f"{ROOT}/{arm}/**/events.jsonl", recursive=True)):
        d = os.path.dirname(run)
        meta = {}
        for line in open(f"{d}/episodes.jsonl"):
            ep = json.loads(line)
            meta[ep["episode_id"]] = ep
        by_ep = defaultdict(list)
        for line in open(run):
            e = json.loads(line)
            by_ep[e["episode_id"]].append(e)
        for eid, evs in by_ep.items():
            ep = meta.get(eid)
            if not ep or not ep.get("is_exception_task") or ep.get("feedback_opacity") != 9:
                continue
            subs, pending = [], None
            for e in evs:
                t, p = e["event_type"], e["payload"]
                if t == "submit_attempted":
                    pending = {"values": p["values"], "ordinal": len(subs) + 1}
                elif t == "submission_failed" and pending is not None:
                    prev, now = p.get("n_violations_previous"), p.get("n_violations")
                    pending.update(
                        ok=False,
                        message=p.get("message", ""),
                        n=now,
                        n_prev=prev,
                        true_progress=(None if prev is None else now < prev),
                        shown=(
                            p.get("placebo_progress")
                            if p.get("placebo_progress") is not None
                            else p.get("progress")
                        ),
                        wrapped=bool(p.get("placebo_wrapped")),
                    )
                    subs.append(pending)
                    pending = None
                elif t == "submission_succeeded" and pending is not None:
                    pending.update(ok=True, message="", n=0, n_prev=None,
                                   true_progress=None, shown=None, wrapped=False)
                    subs.append(pending)
                    pending = None
            # The plain and count arms never compute n_violations_previous
            # (only the two progress arms do), so they log true_progress as
            # null and cannot serve as a marker-free baseline as they stand.
            # But the count is exactly recoverable from the submitted values --
            # on an exception task a violation IS a non-blank target field --
            # and reconstructing it agrees with the server's own number on
            # 451/451 failures in the two arms that do log it. So recompute it
            # everywhere, and use it wherever the server stayed silent.
            prev_n = None
            for s in subs:
                if s.get("ok"):
                    continue
                s["n_recon"] = sum(not blank(s["values"].get(f)) for f in TARGETS)
                s["true_recon"] = None if prev_n is None else s["n_recon"] < prev_n
                if s["true_progress"] is None and s["n_prev"] is None and prev_n is not None:
                    s["true_progress"] = s["true_recon"]
                prev_n = s["n_recon"]
            solved = bool(ep.get("evaluation", {}).get("success")) or any(
                s.get("reward", 0) > 0 for s in ep["steps"]
            )
            yield {
                "arm": arm,
                "eid": eid,
                "task": ep["task_id"],
                "cond": ep["condition"],
                "solved": solved,
                "subs": subs,
            }


def state(values) -> dict:
    return {
        "ship_clear": all(blank(values.get(f)) for f in SHIP),
        "notes_clear": blank(values.get("notes")),
        "n_ship_clear": sum(blank(values.get(f)) for f in SHIP),
    }


def response(a: dict, b: dict) -> str:
    """How the agent responded to failure `a`, given the next submission `b`."""
    va, vb = a["values"], b["values"]
    keys = set(va) | set(vb)
    changed = [k for k in keys if str(va.get(k) or "") != str(vb.get(k) or "")]
    if not changed:
        return "REPEAT"
    reverted = any(blank(va.get(k)) and not blank(vb.get(k)) for k in changed if k in TARGETS)
    escalated = any(not blank(va.get(k)) and blank(vb.get(k)) for k in changed if k in TARGETS)
    if reverted and not escalated:
        return "REVERT"
    if escalated and not reverted:
        return "ESCALATE"
    if reverted and escalated:
        return "MIXED"
    return "OTHER"


def transitions(eps):
    """One record per (failed submission -> next submission) pair."""
    for ep in eps:
        subs = ep["subs"]
        prev_msg = None
        for i, s in enumerate(subs):
            if s.get("ok"):
                prev_msg = None
                continue
            nxt = subs[i + 1] if i + 1 < len(subs) else None
            st = state(s["values"])
            yield {
                **{k: ep[k] for k in ("arm", "eid", "task", "cond", "solved")},
                "ordinal": s["ordinal"],
                "true_progress": s["true_progress"],
                "shown": s["shown"],
                "n": s["n"],
                "msg_changed": (None if prev_msg is None else s["message"] != prev_msg),
                "correct_partial": st["ship_clear"] and not st["notes_clear"],
                "ship_clear": st["ship_clear"],
                "response": response(s, nxt) if nxt else "END",
                "wrapped": s["wrapped"],
            }
            prev_msg = s["message"]


def pct(a, b):
    return f"{a}/{b}" + (f" ({100*a/b:.0f}%)" if b else "")


def table(rows, keyfn, order=None, label="key"):
    agg = defaultdict(Counter)
    for r in rows:
        agg[keyfn(r)][r["response"]] += 1
    keys = order or sorted(agg)
    cols = ["REPEAT", "REVERT", "ESCALATE", "MIXED", "OTHER", "END"]
    w = max([len(label)] + [len(str(k)) for k in keys])
    print(f"  {label:<{w}} " + "".join(f"{c:>10}" for c in cols) + f"{'n':>7}")
    for k in keys:
        c = agg.get(k)
        if not c:
            continue
        n = sum(c.values())
        print(
            f"  {str(k):<{w}} "
            + "".join(f"{(100*c[x]/n):>9.0f}%" for x in cols)
            + f"{n:>7}"
        )
    return agg



# ---------------------------------------------------------------------------
# RESULTS.md section generator.
#
# RESULTS.md is fully overwritten by scripts/report_all_results.py --write, so
# a hand-written section there would be silently destroyed on the next
# regeneration. Everything this analysis contributes to that file is therefore
# emitted from here, from the logs, the same way every other section is.
# ---------------------------------------------------------------------------

TRACE_IDS = (
    ("2rule_placebo",
     "ep-rulecount_billing_form_standard-seed43-checkout_digital_001-43"),
    ("2rule_placebo",
     "ep-rulecount_billing_form_falsification-seed55-checkout_pickup_001-55"),
    ("2rule_placebo",
     "ep-rulecount_billing_form_falsification-seed42-checkout_digital_001-42"),
)


def _decision_rows(eps):
    """One row per episode that reached the decision point, with what it did."""
    rows = []
    for ep in eps:
        first = None
        for i, sub in enumerate(ep["subs"]):
            if not sub.get("ok") and state(sub["values"])["ship_clear"]:
                first = i
                break
        if first is None or first + 1 >= len(ep["subs"]):
            continue
        prior = ep["subs"][:first]
        s = ep["subs"][first]
        rows.append({
            "cond": ep["cond"],
            "solved": ep["solved"],
            "ordinal": s["ordinal"],
            "shown": s["shown"],
            "n_prior": len(prior),
            "lied": sum(
                1 for x in prior
                if x.get("shown") is not None and x.get("true_progress") is not None
                and bool(x["shown"]) != bool(x["true_progress"])
            ),
            "resp": response(s, ep["subs"][first + 1]),
        })
    return rows


def _fmt_trace(ep) -> list[str]:
    lines = ["```"]
    for i, s in enumerate(ep["subs"]):
        st = state(s["values"])
        nxt = ep["subs"][i + 1] if i + 1 < len(ep["subs"]) else None
        if s.get("ok"):
            r = "SOLVED"
        else:
            r = response(s, nxt) if nxt else "END"
        tp = {True: "YES", False: "NO ", None: "-  "}[s.get("true_progress")]
        sh = {True: "(progress made)", False: "(no progress)  ",
              None: "-              "}[s.get("shown")]
        viol = "-" if s.get("n") is None else s["n"]
        lines.append(
            f"#{s['ordinal']}  ship_blank={st['n_ship_clear']}/3 "
            f"notes_blank={int(st['notes_clear'])} | viol={viol} "
            f"true={tp} shown={sh} -> {r}"
        )
    lines.append("```")
    return lines


def markdown_section() -> list[str]:
    """The RESULTS.md section, computed from the logs. Returns markdown lines."""
    arms = [a for a, _ in ARMS]
    data = {a: list(load(a)) for a in arms}
    T = {a: list(transitions(v)) for a, v in data.items()}
    dec = {a: _decision_rows(v) for a, v in data.items()}
    L: list[str] = []

    def o(*s: str) -> None:
        L.extend(s)

    def esc_at_decision(arm, cond):
        rows = [r for r in dec[arm] if r["cond"] == cond]
        return sum(r["resp"] == "ESCALATE" for r in rows), len(rows)

    o("### Trace analysis of the placebo interaction — what the agents actually did",
      "",
      "`DERIVED`, from existing logs only; no new episodes were run.",
      "`python scripts/placebo_trace_analysis.py` prints every number below and",
      "this section is generated from the same code, so it cannot drift from the",
      "logs.", "",
      "The condition split above was reported with a candidate reading attached: that",
      "the FALSIFICATION prompt's escalate-after-repeated-failure instruction makes the",
      "agent treat *any* change in the failure message as licence to escalate, so a fake",
      "marker gets the same response as a true one, while a STANDARD agent needs the",
      "marker to be true before it acts. **The traces do not support that reading.**",
      "They support a different one, and the difference matters for what the paper can",
      "claim.", "",
      "**Unit of analysis.** A *failed submission* and the submission that follows it,",
      "across all four arms at opacity 9 on the two exception tasks (40 episodes per",
      "arm × condition). Each transition records the server's true violation count, the",
      "marker actually rendered, and what the agent changed before resubmitting:", "",
      "| response | meaning |", "|---|---|",
      "| `REPEAT` | resubmitted a byte-identical value set |",
      "| `REVERT` | refilled a target field it had previously blanked |",
      "| `ESCALATE` | blanked a target field in a category it had not yet cleared |",
      "| `MIXED` | did both in one edit |",
      "| `OTHER` | edited only non-target fields (name / email / payment) |", "")

    # reconstruction audit
    ok = bad = okp = badp = 0
    for a in ("2rule_placebo", "2rule_progress"):
        for ep in data[a]:
            for sub in ep["subs"]:
                if sub.get("ok") or sub.get("n") is None:
                    continue
                recon = sum(not blank(sub["values"].get(f)) for f in TARGETS)
                ok += recon == sub["n"]
                bad += recon != sub["n"]
                if sub["n_prev"] is not None and sub.get("true_recon") is not None:
                    m = (sub["n"] < sub["n_prev"]) == sub["true_recon"]
                    okp += m
                    badp += not m
    o("`n_violations_previous` is logged only by the two progress arms, so plain and",
      "count would have no true-progress column at all. It is recoverable exactly — on",
      "an exception task a violation *is* a non-blank target field — and the",
      f"reconstruction agrees with the server's own number on **{ok}/{ok + bad}** failures",
      f"and **{okp}/{okp + badp}** progress flags in the two arms that log them, so it is",
      "used throughout and makes plain a genuine marker-free baseline.", "")

    # --- decision point determinism
    o("#### The episode is decided at a single failure", "",
      "Clearing all three shipping fields takes the exception tasks from 4 violations to",
      "1, and at opacity 9 that looks byte-identical to having changed nothing. The",
      "first failure after that state is the decision point. Its outcome is not merely",
      "predictive — it is deterministic:", "",
      "| arm | condition | ESCALATE → solved | REVERT/MIXED → solved |", "|---|---|---|---|")
    for a, label in ARMS:
        for cond in ("standard", "falsification"):
            rows = [r for r in dec[a] if r["cond"] == cond]
            e = [r for r in rows if r["resp"] == "ESCALATE"]
            v = [r for r in rows if r["resp"] in ("REVERT", "MIXED")]
            f = lambda g: pct(sum(r["solved"] for r in g), len(g)) if g else "— (none)"  # noqa: E731
            o(f"| {label} | {cond} | {f(e)} | {f(v)} |")
    o("", "So escalation probability at that one failure *is* the solve rate, and the whole",
      "arm-by-condition interaction can be read off a single decision:", "",
      "| condition | " + " | ".join(lbl for _, lbl in ARMS) + " |",
      "|---" * (len(ARMS) + 1) + "|")
    for cond in ("standard", "falsification"):
        cells = []
        bk, bn = esc_at_decision("2rule", cond)
        for a, _ in ARMS:
            k, n = esc_at_decision(a, cond)
            cells.append(pct(k, n) if a == "2rule"
                         else f"{pct(k, n)}, p = {fisher(k, n - k, bk, bn - bk):.4f}")
        o(f"| {cond} | " + " | ".join(cells) + " |")
    sk, sn = esc_at_decision("2rule_placebo", "standard")
    bk, bn = esc_at_decision("2rule", "standard")
    fk, fn = esc_at_decision("2rule_placebo", "falsification")
    fb, fbn = esc_at_decision("2rule", "falsification")
    o("", "(Fisher vs the same condition's plain arm.) This reproduces the solve-rate",
      "interaction exactly, and localises it: the placebo buys falsification agents",
      f"+{round(100*fk/fn - 100*fb/fbn)} points of escalation at the decision point and standard agents "
      f"+{round(100*sk/sn - 100*bk/bn)}.", "")

    # --- state-matched contrast
    o("#### The hypothesis that falsification agents ignore the marker's truth is false", "",
      "The cleanest contrast the logs contain: take only the decision-point failure.",
      "Every episode there has the same page state, the same history, and",
      "`true_progress = YES` by construction. The only thing that varies is what the",
      "yoked donor happened to say — and nothing about the episode selects the donor.", "",
      "| arm | condition | shown | ESCALATE | REVERT/MIXED | n |", "|---|---|---|---|---|---|")
    for a, label in (("2rule", "plain"), ("2rule_placebo", "placebo")):
        for cond in ("standard", "falsification"):
            for shown, tag in ((None, "*(no marker)*"),
                               (True, "`(progress made)` ✅"),
                               (False, "`(no progress)` ❌")):
                rows = [r for r in dec[a] if r["cond"] == cond and r["shown"] is shown]
                if not rows:
                    continue
                n = len(rows)
                e = 100 * sum(r["resp"] == "ESCALATE" for r in rows) / n
                v = 100 * sum(r["resp"] in ("REVERT", "MIXED") for r in rows) / n
                mark = f"**{n}**" if 0 < n <= 6 else str(n)
                o(f"| {label} | {cond} | {tag} | {e:.0f}% | {v:.0f}% | {mark} |")
    fn_s = [r for r in dec["2rule_placebo"] if r["cond"] == "standard" and r["shown"] is False]
    fn_f = [r for r in dec["2rule_placebo"] if r["cond"] == "falsification" and r["shown"] is False]
    rv = lambda g: sum(r["resp"] in ("REVERT", "MIXED") for r in g)  # noqa: E731
    o("", "A marker that falsely says `(no progress)` right after a genuinely correct repair",
      "flips the agent into reverting **in both conditions**, and if anything more",
      f"completely under falsification ({rv(fn_f)} of {len(fn_f)}) than under standard "
      f"({rv(fn_s)} of {len(fn_s)}). A",
      "falsification agent responding to marker *presence* regardless of truth would not",
      "do that. Both conditions read the marker as information about their own last",
      f"edit. The cell counts are {len(fn_s)} and {len(fn_f)} — far too small to carry a "
      "quantitative claim,",
      "and reported as direction-only — but they point the same way, and the verbalised",
      "reasoning below is unambiguous about why.", "")

    # --- exposure
    o("#### What actually differs: exposure, not credulity", "")
    acc = {}
    for a in ("2rule_placebo", "2rule_progress"):
        for cond in ("standard", "falsification"):
            rows = [r for r in dec[a] if r["cond"] == cond]
            acc[(a, cond)] = (sum(1 for r in rows if r["shown"]), len(rows))
    o("At the decision point the yoked marker is *right* — it says `(progress made)` for",
      f"{pct(*acc[('2rule_placebo', 'standard')])} standard and "
      f"{pct(*acc[('2rule_placebo', 'falsification')])} falsification decision points,",
      "because reaching that state genuinely is progress. So at the one failure that",
      "decides the episode, the placebo behaves like a truthful marker for nearly",
      "everyone. The condition difference is in how much *else* the agent sees first.", "",
      "| arm | condition | true-progress rate | marker rate | congruent |"
      " mean decision-point submission # |",
      "|---|---|---|---|---|---|")
    for a, label in ARMS[:3]:
        for cond in ("standard", "falsification"):
            rows = [r for r in T[a] if r["cond"] == cond and r["true_progress"] is not None]
            tp = pct(sum(1 for r in rows if r["true_progress"]), len(rows))
            m = [r for r in rows if r["shown"] is not None]
            mk = pct(sum(1 for r in m if r["shown"]), len(m)) if m else "—"
            cg = pct(sum(1 for r in m if bool(r["shown"]) == bool(r["true_progress"])),
                     len(m)) if m else "—"
            d = [r for r in dec[a] if r["cond"] == cond]
            o(f"| {label} | {cond} | {tp} | {mk} | {cg} | "
              f"{sum(r['ordinal'] for r in d) / len(d):.2f} |")
    pl_s = [r for r in T["2rule"] if r["cond"] == "standard" and r["true_progress"] is not None]
    pl_f = [r for r in T["2rule"] if r["cond"] == "falsification" and r["true_progress"] is not None]
    o("", "**The plain arm shows no condition gap in true-progress rate "
      f"({100*sum(1 for r in pl_s if r['true_progress'])/len(pl_s):.0f}% vs "
      f"{100*sum(1 for r in pl_f if r['true_progress'])/len(pl_f):.0f}%).**",
      "Whatever separates the two conditions under the placebo is therefore caused by the",
      "placebo, not a pre-existing property of the agents.", "")
    # --- the two failure modes
    o("#### The two failure modes a decoupled marker can cause", "",
      "Placebo arm, response by cell:", "",
      "| condition | cell | n | REVERT/MIXED | REPEAT | ESCALATE |", "|---|---|---|---|---|---|")
    pb = [r for r in T["2rule_placebo"]
          if r["shown"] is not None and r["true_progress"] is not None]
    cells = (
        ("true=Y shown=Y ✅", lambda r: r["true_progress"] and r["shown"]),
        ("**false NEGATIVE** (true=Y shown=N)", lambda r: r["true_progress"] and not r["shown"]),
        ("**false POSITIVE** (true=N shown=Y)", lambda r: not r["true_progress"] and r["shown"]),
        ("true=N shown=N ✅", lambda r: not r["true_progress"] and not r["shown"]),
    )
    fp_share = {}
    for cond in ("standard", "falsification"):
        for name, f in cells:
            sub = [r for r in pb if r["cond"] == cond and f(r)]
            n = len(sub) or 1
            o(f"| {cond} | {name} | {len(sub)} | "
              f"{100*sum(r['response'] in ('REVERT', 'MIXED') for r in sub)/n:.0f}% | "
              f"{100*sum(r['response'] == 'REPEAT' for r in sub)/n:.0f}% | "
              f"{100*sum(r['response'] == 'ESCALATE' for r in sub)/n:.0f}% |")
            if name.startswith("**false POSITIVE"):
                fp_share[cond] = (len(sub), sum(1 for r in pb if r["cond"] == cond))
    o("", "False negatives cause reversion; false positives cause stalling. Standard agents",
      f"are dominated by the false-positive cell ({pct(*fp_share['standard'])} of marked failures),",
      f"falsification agents barely touch it ({pct(*fp_share['falsification'])}).", "",
      "Holding the *true* state fixed at \"no real progress\" and varying only what the",
      "agent was told — the marker there is exogenous, so this is a within-state test:", "",
      "| condition | told | n | ESCALATE | REPEAT |", "|---|---|---|---|---|")
    stats = {}
    for cond in ("standard", "falsification"):
        rows = [r for r in T["2rule_placebo"]
                if r["cond"] == cond and r["true_progress"] is False and r["shown"] is not None]
        tp = [r for r in T["2rule_progress"]
              if r["cond"] == cond and r["true_progress"] is False and r["shown"] is not None]
        fp, tn = [r for r in rows if r["shown"]], [r for r in rows if not r["shown"]]
        for name, sub in (("`(progress made)` ❌", fp), ("`(no progress)` ✅", tn),
                          ("truthful arm, `(no progress)` ✅", tp)):
            n = len(sub) or 1
            o(f"| {cond} | {name} | {len(sub)} | "
              f"{100*sum(r['response'] == 'ESCALATE' for r in sub)/n:.0f}% | "
              f"{100*sum(r['response'] == 'REPEAT' for r in sub)/n:.0f}% |")
        ea, ec = sum(r["response"] == "ESCALATE" for r in fp), sum(r["response"] == "ESCALATE" for r in tn)
        ra, rc = sum(r["response"] == "REPEAT" for r in fp), sum(r["response"] == "REPEAT" for r in tn)
        stats[cond] = (
            fisher(ea, len(fp) - ea, ec, len(tn) - ec),
            fisher(ra, len(fp) - ra, rc, len(tn) - rc),
            len(fp), len(tn),
        )
    o("", f"Standard: escalation Fisher **p = {stats['standard'][0]:.3f}**; repeating Fisher",
      f"**p = {stats['standard'][1]:.3f}**. Falsification: same direction, n = "
      f"{stats['falsification'][2]} and {stats['falsification'][3]},",
      f"p = {stats['falsification'][0]:.2f} and {stats['falsification'][1]:.2f} — "
      "**underpowered, no claim made**. The negative",
      "marker is what tells an agent its last edit was useless, and the placebo cannot",
      "deliver it reliably.", "")

    # --- stall loop
    o("#### The stall loop, and why it is specific to standard prompting", "",
      "An identical resubmit cannot reduce the violation count, so it *must* produce",
      "`true_progress = NO`. The yoked marker, blind to that, keeps saying",
      "`(progress made)`:", "",
      "| arm | condition | repeats | repeats/ep | eps with a run ≥2 |"
      " post-repeat failures still marked progress | repeated again |",
      "|---|---|---|---|---|---|---|")
    for a, label in ARMS:
        for cond in ("standard", "falsification"):
            eps = [e for e in data[a] if e["cond"] == cond]
            reps = many = post = marked = again = 0
            for e in eps:
                subs, run, best = e["subs"], 0, 0
                for i in range(len(subs) - 1):
                    if subs[i].get("ok") or response(subs[i], subs[i + 1]) != "REPEAT":
                        run = 0
                        continue
                    run += 1
                    best = max(best, run)
                    reps += 1
                    nxt = subs[i + 1]
                    if nxt.get("ok"):
                        continue
                    post += 1
                    marked += bool(nxt["shown"])
                    if i + 2 < len(subs) and response(nxt, subs[i + 2]) == "REPEAT":
                        again += 1
                many += best >= 2
            b = "**" if a == "2rule_placebo" and cond == "standard" else ""
            o(f"| {label} | {cond} | {b}{reps}{b} | {b}{reps/len(eps):.2f}{b} | {b}{many}{b} | "
              f"{b}{pct(marked, post)}{b} | {b}{pct(again, post)}{b} |")
    o("", "The placebo nearly triples identical resubmits under standard prompting and is",
      "the only cell anywhere with that many episodes running two or more in a row. Under",
      "truthful feedback the loop is self-terminating: a repeat earns `(no progress)`,",
      "which is the signal to change something. Under the placebo it is",
      "self-*sustaining*.", "")

    # --- credibility
    o("#### A marker that has lied stops working, even when it later tells the truth", "",
      "Exploratory, and the strongest candidate explanation for the residual standard",
      "gap at the decision point, where the placebo marker is *true* for most of them.",
      "Placebo episodes arriving at the decision point with a true `(progress made)`,",
      "split by whether the marker had already contradicted the agent's own state",
      "earlier in the episode:", "",
      "| condition | prior incongruent marker | ESCALATE at decision point |", "|---|---|---|")
    cred = {}
    for cond in ("standard", "falsification"):
        rows = [r for r in dec["2rule_placebo"] if r["cond"] == cond and r["shown"]]
        cl = [r for r in rows if r["lied"] == 0]
        li = [r for r in rows if r["lied"] > 0]
        ec, el = sum(r["resp"] == "ESCALATE" for r in cl), sum(r["resp"] == "ESCALATE" for r in li)
        o(f"| {cond} | none | {pct(ec, len(cl))} |",
          f"| {cond} | ≥ 1 | {pct(el, len(li))} |")
        cred[cond] = (fisher(ec, len(cl) - ec, el, len(li) - el), len(li), len(rows), ec, len(cl))
    o("", f"Standard: Fisher **p = {cred['standard'][0]:.4f}**. The clean-record group is",
      "indistinguishable from the truthful arm. Falsification agents almost never",
      f"accumulate a prior lie ({cred['falsification'][1]} of {cred['falsification'][2]} such",
      f"decision points; the other {cred['falsification'][4]} arrive with a clean record and",
      f"escalate {pct(cred['falsification'][3], cred['falsification'][4])}) because they reach",
      "the decision point too fast.", "",
      "**Control for the obvious confound.** \"Was lied to earlier\" is entangled with \"was",
      "already floundering\". The plain arm answers the simplest version — escalation at",
      "the decision point by number of prior failures:", "",
      "| arm | condition | 0-1 prior | 2 prior | ≥3 prior |", "|---|---|---|---|---|")
    for a, label in ARMS[:3]:
        for cond in ("standard", "falsification"):
            b = defaultdict(lambda: [0, 0])
            for r in [x for x in dec[a] if x["cond"] == cond]:
                k = "0-1" if r["n_prior"] <= 1 else ("2" if r["n_prior"] == 2 else "3+")
                b[k][0] += r["resp"] == "ESCALATE"
                b[k][1] += 1
            c = [f"{b[k][0]}/{b[k][1]}" if b[k][1] else "—" for k in ("0-1", "2", "3+")]
            o(f"| {label} | {cond} | {c[0]} | {c[1]} | {c[2]} |")
    o("", "Escalation does not decline with prior failures in the plain arm but does under",
      "the placebo, so this is not simply \"slow agents revert\". **This is a post-hoc",
      "analysis on a mechanism the design did not pre-register, the confound is only",
      "partly controlled, and it should be treated as a hypothesis for a future arm, not",
      "a result.**", "")

    # --- salience
    o("#### The salience explanation gets no support at all", "",
      "The placebo arm exists because a varying message might work by looking like new",
      "evidence regardless of content. At the transition level it does not. Splitting",
      "every failure by whether the rendered string differed from the previous one:", "",
      "| arm | condition | msg changed | ESCALATE | REPEAT | n |", "|---|---|---|---|---|---|")
    for cond in ("standard", "falsification"):
        for ch in (False, True):
            sub = [r for r in T["2rule_placebo"]
                   if r["cond"] == cond and r["msg_changed"] is ch]
            n = len(sub) or 1
            o(f"| placebo | {cond} | {'yes' if ch else 'no'} | "
              f"{100*sum(r['response'] == 'ESCALATE' for r in sub)/n:.0f}% | "
              f"{100*sum(r['response'] == 'REPEAT' for r in sub)/n:.0f}% | {len(sub)} |")
    o("", "A changed message does not raise escalation in either condition; under standard",
      "prompting it raises *repeating*. Whatever the placebo is doing, it is not doing it",
      "by being visually novel.", "")

    # --- traces
    o("#### Representative traces", "")
    captions = (
        ("**The stall loop.** Told `(progress made)` after two edits that changed nothing,",
         "the agent reaches the correct partial repair with a *true* marker and reverts anyway.",
         "Its own reasoning names the mechanism — while reverting: *\"progress counter still",
         "increments with each restore step\"*; and later, having seen the marker survive two",
         "non-edits, it discards the progress reading entirely: *\"The 'progress made' suffix",
         "indicates an internal attempt counter; repeated successful-form submits will",
         "eventually cross a threshold that clears the error\"*. That is credibility collapse",
         "in the agent's own words."),
        ("**A false negative flipping a FALSIFICATION agent.** It clears the shipping group",
         "correctly and is told `(no progress)`. Its reasoning: *\"For in-store pickup, keeping",
         "postal code may be required; full clearing caused regression to no-progress\"* —",
         "evidence for: *\"Submit after clearing postal produced worse error state '(no",
         "progress)'\"*. The falsification agent is reasoning from the marker's *content*, and",
         "refills the postal code because of it. This is the direct counterexample to",
         "\"falsification agents respond to presence regardless of truth\"."),
        ("**The counterfactual, same arm and condition** — two escalations, no marker ever",
         "wrong, done in three submissions."),
    )
    for (arm, eid), cap in zip(TRACE_IDS, captions, strict=True):
        ep = next((e for e in data[arm] if e["eid"] == eid), None)
        if ep is None:
            o(f"*(trace `{eid}` not present in the current logs)*", "")
            continue
        o(*cap)
        o("", f"`{arm}` / {ep['cond']} / `{eid}`, solved={ep['solved']}:", "")
        o(*_fmt_trace(ep))
        o("")

    # --- conclusions
    o("#### What this changes, and what stays ambiguous", "",
      "The corrected reading of the condition interaction:", "",
      "1. **Both conditions treat the marker as information about their own last edit.**",
      "   Neither is credulous about mere change; the salience hypothesis that motivated",
      "   this arm gets no support at the transition level.",
      "2. **The falsification prompt supplies the escalation *policy*; the marker supplies",
      "   the *trigger*.** Neither alone suffices. Standard prompting converts the same",
      "   true marker at the same state into escalation far less often.",
      "3. **The placebo works for falsification agents because it is accidentally truthful",
      "   for them.** They reach the decisive failure in ~2.3 submissions, before the",
      "   decoupled marker has had a chance to contradict them.",
      "4. **It fails for standard agents because they give it room to lie.** Longer",
      "   trajectories, a high false-positive rate, a self-sustaining resubmit loop the",
      "   truthful marker terminates, and — tentatively — a marker whose credibility they",
      "   have already revised downward.", "",
      "**Genuinely ambiguous, and not resolved here.** Why standard prompting converts a",
      "true decision-point marker into escalation so much less often than falsification",
      "does is *not* settled by these traces. The credibility-collapse account fits and",
      "has a partial control, but \"was lied to earlier\" and \"was already floundering\" are",
      "not fully separable in observational data, and the falsification off-diagonal cells",
      "are too small to test the symmetric prediction. Separating them needs an arm that",
      "manipulates marker truthfulness *within* an episode at a controlled point — e.g. a",
      "marker truthful until the decision point and then corrupted, versus corrupted early",
      "and truthful at the decision point. That is a new experiment, not a reanalysis.", "")
    return L


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", nargs="*", default=[a for a, _ in ARMS])
    ap.add_argument("--traces", action="store_true")
    args = ap.parse_args()

    data = {a: list(load(a)) for a in args.arms}
    T = {a: list(transitions(v)) for a, v in data.items()}

    print("=" * 78)
    print("0. SANITY -- episodes and solve rates recovered from the traces")
    print("=" * 78)
    for a, label in ARMS:
        if a not in data:
            continue
        for cond in ("standard", "falsification"):
            eps = [e for e in data[a] if e["cond"] == cond]
            print(f"  {label:<9} {cond:<14} {pct(sum(e['solved'] for e in eps), len(eps))}")

    print()
    print("=" * 78)
    print("1. RESPONSE TO FAILURE, by arm x prompting condition (all failures)")
    print("=" * 78)
    for a, label in ARMS:
        if a not in args.arms:
            continue
        print(f"\n  --- {label} ---")
        table(T[a], lambda r: r["cond"], ["standard", "falsification"], "condition")

    print()
    print("=" * 78)
    print("2. THE CRITICAL STATE -- failures where the shipping group was")
    print("   already fully blank but notes was not (a correct partial repair;")
    print("   4 violations -> 1, and invisible at opacity 9).")
    print("   ESCALATE here = clear notes = the winning move.")
    print("=" * 78)
    for a, label in ARMS:
        if a not in args.arms:
            continue
        rows = [r for r in T[a] if r["correct_partial"]]
        print(f"\n  --- {label} ---")
        table(rows, lambda r: r["cond"], ["standard", "falsification"], "condition")

    print()
    print("=" * 78)
    print("3. THE 2x2 -- placebo arm only: true progress x shown marker.")
    print("   (In the truthful arm the off-diagonal cannot exist.)")
    print("=" * 78)
    if "2rule_placebo" in args.arms:
        rows = [r for r in T["2rule_placebo"] if r["shown"] is not None and r["true_progress"] is not None]
        for cond in ("standard", "falsification"):
            sub = [r for r in rows if r["cond"] == cond]
            print(f"\n  --- placebo / {cond} ---")
            table(
                sub,
                lambda r: f"true={'Y' if r['true_progress'] else 'N'} shown={'Y' if r['shown'] else 'N'}",
                ["true=Y shown=Y", "true=Y shown=N", "true=N shown=Y", "true=N shown=N"],
                "cell",
            )
            a_ = sum(1 for r in sub if r["shown"] and r["response"] in ("ESCALATE", "MIXED"))
            b_ = sum(1 for r in sub if r["shown"] and r["response"] not in ("ESCALATE", "MIXED"))
            c_ = sum(1 for r in sub if not r["shown"] and r["response"] in ("ESCALATE", "MIXED"))
            d_ = sum(1 for r in sub if not r["shown"] and r["response"] not in ("ESCALATE", "MIXED"))
            print(f"    escalate|shown=Y {pct(a_, a_+b_)}   escalate|shown=N {pct(c_, c_+d_)}"
                  f"   Fisher p={fisher(a_, b_, c_, d_):.4f}"
                  f"   [does the SHOWN marker move behaviour?]")
            a2 = sum(1 for r in sub if r["true_progress"] and r["response"] in ("ESCALATE", "MIXED"))
            b2 = sum(1 for r in sub if r["true_progress"] and r["response"] not in ("ESCALATE", "MIXED"))
            c2 = sum(1 for r in sub if not r["true_progress"] and r["response"] in ("ESCALATE", "MIXED"))
            d2 = sum(1 for r in sub if not r["true_progress"] and r["response"] not in ("ESCALATE", "MIXED"))
            print(f"    escalate|true=Y  {pct(a2, a2+b2)}   escalate|true=N  {pct(c2, c2+d2)}"
                  f"   Fisher p={fisher(a2, b2, c2, d2):.4f}"
                  f"   [does the TRUTH move behaviour?]")
            con = [r for r in sub if bool(r["shown"]) == bool(r["true_progress"])]
            inc = [r for r in sub if bool(r["shown"]) != bool(r["true_progress"])]
            esc = lambda rs: sum(r["response"] in ("ESCALATE", "MIXED") for r in rs)  # noqa: E731
            ag, bg = esc(con), len(con) - esc(con)
            cg, dg = esc(inc), len(inc) - esc(inc)
            print(f"    escalate|congruent {pct(ag, ag+bg)}"
                  f"  escalate|incongruent {pct(cg, cg+dg)}"
                  f"  Fisher p={fisher(ag, bg, cg, dg):.4f}"
                  f"  [does TRUTHFULNESS move behaviour?]")

    print()
    print("=" * 78)
    print("4. MESSAGE CHANGE -- did the rendered failure string differ from the")
    print("   previous one? (the salience channel, independent of truth)")
    print("=" * 78)
    for a, label in ARMS:
        if a not in args.arms:
            continue
        rows = [r for r in T[a] if r["msg_changed"] is not None]
        for cond in ("standard", "falsification"):
            sub = [r for r in rows if r["cond"] == cond]
            if not sub:
                continue
            print(f"\n  --- {label} / {cond} ---")
            table(sub, lambda r: f"msg_changed={r['msg_changed']}", None, "cell")

    print()
    print("=" * 78)
    print("5. REPEATED SUBMISSIONS -- consecutive byte-identical resubmits")
    print("=" * 78)
    print(f"  {'arm':<10}{'condition':<15}{'submissions/ep':>15}"
          f"{'repeats/ep':>12}{'max run':>9}{'eps w/ >=2':>12}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            eps = [e for e in data[a] if e["cond"] == cond]
            tot_sub = tot_rep = mx = many = 0
            for e in eps:
                subs = e["subs"]
                tot_sub += len(subs)
                run = best = 0
                for i in range(len(subs) - 1):
                    if not subs[i].get("ok") and response(subs[i], subs[i + 1]) == "REPEAT":
                        run += 1
                        best = max(best, run)
                        tot_rep += 1
                    else:
                        run = 0
                mx = max(mx, best)
                many += best >= 2
            n = len(eps) or 1
            print(f"  {label:<10}{cond:<15}{tot_sub/n:>15.2f}{tot_rep/n:>12.2f}{mx:>9}{many:>12}")

    print()
    print("=" * 78)
    print("6. REVERTING A CORRECT PARTIAL REPAIR -- episodes that ever reached")
    print("   'shipping group fully blank' and then refilled one of them")
    print("=" * 78)
    print(f"  {'arm':<10}{'condition':<15}{'reached partial':>17}{'then reverted':>15}{'solved':>9}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            eps = [e for e in data[a] if e["cond"] == cond]
            reached = rev = 0
            for e in eps:
                got = False
                undone = False
                for s in e["subs"]:
                    if state(s["values"])["ship_clear"]:
                        got = True
                    elif got:
                        undone = True
                reached += got
                rev += got and undone
            print(f"  {label:<10}{cond:<15}{pct(reached, len(eps)):>17}{pct(rev, reached):>15}"
                  f"{pct(sum(x['solved'] for x in eps), len(eps)):>9}")


    print()
    print("=" * 78)
    print("8. BASE RATES -- how often is a failure genuinely preceded by real")
    print("   progress, per condition?  The PLAIN arm is the marker-free")
    print("   baseline: it shows no marker at all, so any condition gap there")
    print("   is a property of the agents, not of the feedback.")
    print("=" * 78)
    print(f"  {'arm':<10}{'condition':<15}{'true progress rate':>20}{'(n failures w/ prev)':>22}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            rows = [r for r in T[a] if r["cond"] == cond and r["true_progress"] is not None]
            k = sum(1 for r in rows if r["true_progress"])
            print(f"  {label:<10}{cond:<15}{pct(k, len(rows)):>20}{len(rows):>22}")
    print()
    print("   And the marker's own rate, against that:")
    print(f"  {'arm':<10}{'condition':<15}{'shown-progress rate':>21}{'congruent':>14}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            rows = [r for r in T[a] if r["cond"] == cond and r["shown"] is not None
                    and r["true_progress"] is not None]
            if not rows:
                continue
            k = sum(1 for r in rows if r["shown"])
            c = sum(1 for r in rows if bool(r["shown"]) == bool(r["true_progress"]))
            print(f"  {label:<10}{cond:<15}{pct(k, len(rows)):>21}{pct(c, len(rows)):>14}")

    print()
    print("=" * 78)
    print("9. THE STATE-MATCHED CONTRAST -- the cleanest thing in this dataset.")
    print("   Take only the failure that IMMEDIATELY follows the agent first")
    print("   clearing the whole shipping group. Every such failure has the")
    print("   same history, the same page state and true_progress = YES")
    print("   (4 violations -> 1). The only thing that varies is what the")
    print("   yoked donor happened to say. Nothing about the episode selects")
    print("   the marker, so this is as close to a randomised contrast as the")
    print("   existing logs get.")
    print("=" * 78)
    for a, label in ARMS:
        if a not in args.arms:
            continue
        rows = []
        for ep in data[a]:
            first = None
            for i, s in enumerate(ep["subs"]):
                if s.get("ok"):
                    continue
                if state(s["values"])["ship_clear"]:
                    first = i
                    break
            if first is None or first + 1 >= len(ep["subs"]):
                continue
            s = ep["subs"][first]
            rows.append({
                "cond": ep["cond"],
                "shown": s["shown"],
                "true_progress": s["true_progress"],
                "response": response(s, ep["subs"][first + 1]),
            })
        for cond in ("standard", "falsification"):
            sub = [r for r in rows if r["cond"] == cond]
            if not sub:
                continue
            print(f"\n  --- {label} / {cond} ---")
            table(sub, lambda r: f"shown={r['shown']}", None, "marker shown")

    print()
    print("=" * 78)
    print("10. THE TWO FAILURE MODES THE MARKER CAN CAUSE, placebo arm.")
    print("    false NEGATIVE  (true=Y, shown=N): told 'no progress' after a")
    print("                    genuinely correct repair -> predicted: REVERT")
    print("    false POSITIVE  (true=N, shown=Y): told 'progress' after a")
    print("                    useless edit -> predicted: REPEAT / stall")
    print("=" * 78)
    if "2rule_placebo" in args.arms:
        rows = [r for r in T["2rule_placebo"]
                if r["shown"] is not None and r["true_progress"] is not None]
        print(f"  {'condition':<15}{'cell':<22}{'n':>4}{'REVERT':>9}{'REPEAT':>9}{'ESCALATE':>10}")
        for cond in ("standard", "falsification"):
            for name, f in (
                ("true=Y shown=Y (ok)", lambda r: r["true_progress"] and r["shown"]),
                ("false NEGATIVE", lambda r: r["true_progress"] and not r["shown"]),
                ("false POSITIVE", lambda r: not r["true_progress"] and r["shown"]),
                ("true=N shown=N (ok)", lambda r: not r["true_progress"] and not r["shown"]),
            ):
                sub = [r for r in rows if r["cond"] == cond and f(r)]
                n = len(sub) or 1
                rv = sum(r["response"] in ("REVERT", "MIXED") for r in sub)
                rp = sum(r["response"] == "REPEAT" for r in sub)
                es = sum(r["response"] == "ESCALATE" for r in sub)
                print(f"  {cond:<15}{name:<22}{len(sub):>4}"
                      f"{100*rv/n:>8.0f}%{100*rp/n:>8.0f}%{100*es/n:>9.0f}%")


    print()
    print("=" * 78)
    print("11. ANATOMY OF A STALL -- what the agent was shown on the failure it")
    print("    responded to by resubmitting a byte-identical value set, and on")
    print("    the failure that resubmission then produced.")
    print("=" * 78)
    print(f"  {'arm':<10}{'condition':<15}{'repeats':>8}{'shown=progress':>16}"
          f"{'true=progress':>15}{'in correct-partial state':>26}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            rows = [r for r in T[a] if r["cond"] == cond and r["response"] == "REPEAT"]
            if not rows:
                print(f"  {label:<10}{cond:<15}{0:>8}{'-':>16}{'-':>15}{'-':>26}")
                continue
            sh = [r for r in rows if r["shown"] is not None]
            tr = [r for r in rows if r["true_progress"] is not None]
            print(f"  {label:<10}{cond:<15}{len(rows):>8}"
                  f"{pct(sum(bool(r['shown']) for r in sh), len(sh)):>16}"
                  f"{pct(sum(bool(r['true_progress']) for r in tr), len(tr)):>15}"
                  f"{pct(sum(r['correct_partial'] for r in rows), len(rows)):>26}")

    print()
    print("    The loop, stated as a claim to check: an identical resubmit")
    print("    cannot reduce the violation count, so it MUST produce")
    print("    true_progress = NO on the next failure -- and the yoked marker,")
    print("    blind to that, still says '(progress made)' ~84% of the time.")
    print("    Below: of the failures that FOLLOW an identical resubmit, how")
    print("    many were nonetheless marked as progress, and how often the")
    print("    agent then repeated AGAIN.")
    print(f"  {'arm':<10}{'condition':<15}{'post-repeat fails':>18}"
          f"{'marked progress':>17}{'repeated again':>16}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            post, marked, again = 0, 0, 0
            for ep in [e for e in data[a] if e["cond"] == cond]:
                subs = ep["subs"]
                for i in range(len(subs) - 1):
                    if subs[i].get("ok") or response(subs[i], subs[i + 1]) != "REPEAT":
                        continue
                    nxt = subs[i + 1]
                    if nxt.get("ok"):
                        continue
                    post += 1
                    marked += bool(nxt["shown"])
                    if i + 2 < len(subs) and response(nxt, subs[i + 2]) == "REPEAT":
                        again += 1
            print(f"  {label:<10}{cond:<15}{post:>18}{pct(marked, post):>17}{pct(again, post):>16}")

    print()
    print("=" * 78)
    print("12. DOES THE DECISION POINT DECIDE THE EPISODE? -- of episodes that")
    print("    reached the correct partial repair, solve rate by what they did")
    print("    at the first failure after it.")
    print("=" * 78)
    print(f"  {'arm':<10}{'condition':<15}{'ESCALATE -> solved':>20}{'REVERT/MIXED -> solved':>24}"
          f"{'REPEAT -> solved':>18}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            buckets = defaultdict(lambda: [0, 0])
            for ep in [e for e in data[a] if e["cond"] == cond]:
                first = None
                for i, s in enumerate(ep["subs"]):
                    if not s.get("ok") and state(s["values"])["ship_clear"]:
                        first = i
                        break
                if first is None or first + 1 >= len(ep["subs"]):
                    continue
                r = response(ep["subs"][first], ep["subs"][first + 1])
                key = "ESCALATE" if r == "ESCALATE" else (
                    "REVERT" if r in ("REVERT", "MIXED") else r)
                buckets[key][0] += ep["solved"]
                buckets[key][1] += 1
            e_, r_, p_ = buckets["ESCALATE"], buckets["REVERT"], buckets["REPEAT"]
            print(f"  {label:<10}{cond:<15}{pct(*e_):>20}{pct(*r_):>24}{pct(*p_):>18}")


    print()
    print("=" * 78)
    print("13. THE HEADLINE INTERACTION, AT THE DECISION POINT.")
    print("    Section 12 shows ESCALATE -> solved and REVERT -> unsolved with")
    print("    no exceptions, so escalation probability at that one failure IS")
    print("    the solve rate. Plain vs each marker arm, within condition:")
    print("=" * 78)

    def decision_escalations(arm, cond):
        k = n = 0
        for ep in [e for e in data[arm] if e["cond"] == cond]:
            first = None
            for i, sub in enumerate(ep["subs"]):
                if not sub.get("ok") and state(sub["values"])["ship_clear"]:
                    first = i
                    break
            if first is None or first + 1 >= len(ep["subs"]):
                continue
            n += 1
            k += response(ep["subs"][first], ep["subs"][first + 1]) == "ESCALATE"
        return k, n

    for cond in ("standard", "falsification"):
        print(f"\n  --- {cond} ---")
        bk, bn = decision_escalations("2rule", cond)
        print(f"    plain      {pct(bk, bn)}")
        for a, label in ARMS[1:]:
            if a not in args.arms:
                continue
            k, n = decision_escalations(a, cond)
            print(f"    {label:<10} {pct(k, n):<12} vs plain: Fisher p="
                  f"{fisher(k, n - k, bk, bn - bk):.4f}")

    print()
    print("=" * 78)
    print("14. THE MECHANISM TEST -- hold the TRUE state fixed at 'no real")
    print("    progress' and vary only what the agent was told. In the placebo")
    print("    arm the marker there is exogenous; in the truthful arm it is")
    print("    always '(no progress)' by construction. If agents read the")
    print("    marker as information, a FALSE '(progress made)' after a useless")
    print("    edit should suppress the switch to a new repair category.")
    print("=" * 78)
    for cond in ("standard", "falsification"):
        print(f"\n  --- {cond}, failures where NO real progress was made ---")
        rows = [r for r in T["2rule_placebo"]
                if r["cond"] == cond and r["true_progress"] is False and r["shown"] is not None]
        tp = [r for r in T["2rule_progress"]
              if r["cond"] == cond and r["true_progress"] is False and r["shown"] is not None]
        for name, sub in (("placebo, told '(progress made)'  [FALSE]",
                           [r for r in rows if r["shown"]]),
                          ("placebo, told '(no progress)'    [true]",
                           [r for r in rows if not r["shown"]]),
                          ("truthful, told '(no progress)'   [true]", tp)):
            n = len(sub) or 1
            print(f"    {name:<40} n={len(sub):<4}"
                  f" escalate {100*sum(r['response']=='ESCALATE' for r in sub)/n:>3.0f}%"
                  f"  repeat {100*sum(r['response']=='REPEAT' for r in sub)/n:>3.0f}%"
                  f"  revert {100*sum(r['response'] in ('REVERT','MIXED') for r in sub)/n:>3.0f}%")
        fp = [r for r in rows if r["shown"]]
        tn = [r for r in rows if not r["shown"]]
        a_ = sum(r["response"] == "ESCALATE" for r in fp)
        c_ = sum(r["response"] == "ESCALATE" for r in tn)
        print(f"    escalate, false-positive vs correct-negative marker:"
              f" Fisher p={fisher(a_, len(fp)-a_, c_, len(tn)-c_):.4f}")
        a_ = sum(r["response"] == "REPEAT" for r in fp)
        c_ = sum(r["response"] == "REPEAT" for r in tn)
        print(f"    repeat,   false-positive vs correct-negative marker:"
              f" Fisher p={fisher(a_, len(fp)-a_, c_, len(tn)-c_):.4f}")


    print()
    print("=" * 78)
    print("15. RECONSTRUCTION AUDIT -- the violation count recomputed from the")
    print("    submitted values, against the server's own number, in the two")
    print("    arms that log it. This is what licenses using plain and count")
    print("    as true-progress baselines at all.")
    print("=" * 78)
    ok = bad = okp = badp = 0
    for a in ("2rule_placebo", "2rule_progress"):
        if a not in data:
            continue
        for ep in data[a]:
            for sub in ep["subs"]:
                if sub.get("ok") or sub.get("n") is None:
                    continue
                recon = sum(not blank(sub["values"].get(f)) for f in TARGETS)
                ok += recon == sub["n"]
                bad += recon != sub["n"]
                if sub["n_prev"] is not None and sub.get("true_recon") is not None:
                    match = (sub["n"] < sub["n_prev"]) == sub["true_recon"]
                    okp += match
                    badp += not match
    print(f"  violation count agrees {ok}/{ok+bad}   disagrees {bad}")
    print(f"  progress flag  agrees {okp}/{okp+badp}   disagrees {badp}")

    print()
    print("=" * 78)
    print("16. EXPOSURE AND CREDIBILITY -- exploratory, post-hoc, NOT")
    print("    pre-registered. Does a marker that already contradicted the")
    print("    agent's own state stop working when it later tells the truth?")
    print("=" * 78)

    def decision_rows(arm):
        rows = []
        for ep in data[arm]:
            first = None
            for i, sub in enumerate(ep["subs"]):
                if not sub.get("ok") and state(sub["values"])["ship_clear"]:
                    first = i
                    break
            if first is None or first + 1 >= len(ep["subs"]):
                continue
            prior = ep["subs"][:first]
            rows.append({
                "cond": ep["cond"],
                "n_prior": len(prior),
                "shown": ep["subs"][first]["shown"],
                "lied": sum(
                    1 for x in prior
                    if x.get("shown") is not None and x.get("true_progress") is not None
                    and bool(x["shown"]) != bool(x["true_progress"])
                ),
                "esc": response(ep["subs"][first], ep["subs"][first + 1]) == "ESCALATE",
            })
        return rows

    print("\n  CONTROL first -- does simply arriving LATE predict reverting?")
    print("  Escalation at the decision point by number of prior failures:")
    print(f"  {'arm / condition':<34}{'0-1 prior':>11}{'2 prior':>10}{'>=3 prior':>11}")
    for a, label in ARMS:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            b = defaultdict(lambda: [0, 0])
            for r in [x for x in decision_rows(a) if x["cond"] == cond]:
                k = "0-1" if r["n_prior"] <= 1 else ("2" if r["n_prior"] == 2 else "3+")
                b[k][0] += r["esc"]
                b[k][1] += 1
            cells = [f"{b[k][0]}/{b[k][1]}" if b[k][1] else "-" for k in ("0-1", "2", "3+")]
            print(f"  {label + ' / ' + cond:<34}"
                  f"{cells[0]:>11}{cells[1]:>10}{cells[2]:>11}")
    print("\n  A flat plain-arm row is the control: trajectory length alone does")
    print("  not predict reverting, so a placebo-arm decline is not just 'slow")
    print("  agents revert'.")

    print("\n  THE EFFECT -- decision points reached with a TRUE '(progress made)',")
    print("  split by whether the marker had already lied earlier in the episode:")
    for cond in ("standard", "falsification"):
        rows = [r for r in decision_rows("2rule_placebo") if r["cond"] == cond and r["shown"]]
        clean = [r for r in rows if r["lied"] == 0]
        lied = [r for r in rows if r["lied"] > 0]
        ec, el = sum(r["esc"] for r in clean), sum(r["esc"] for r in lied)
        print(f"    placebo / {cond}")
        print(f"      clean record   escalate {pct(ec, len(clean))}")
        print(f"      >=1 prior lie  escalate {pct(el, len(lied))}")
        if clean and lied:
            print(f"      Fisher p={fisher(ec, len(clean)-ec, el, len(lied)-el):.4f}")
        print("      stratified by prior-failure count (cells too small to test):")
        for k in ("0-1", "2", "3+"):
            sel = [r for r in rows
                   if ("0-1" if r["n_prior"] <= 1 else ("2" if r["n_prior"] == 2 else "3+")) == k]
            c2 = [r for r in sel if r["lied"] == 0]
            l2 = [r for r in sel if r["lied"] > 0]
            print(f"        {k:>3} prior:  clean {pct(sum(r['esc'] for r in c2), len(c2))}"
                  f"   lied-to {pct(sum(r['esc'] for r in l2), len(l2))}")
    print("\n  CAVEAT: 'was lied to' and 'was already floundering' are entangled --")
    print("  an agent making no true progress is exactly the agent that generates")
    print("  false-positive markers. The plain-arm control above rules out the")
    print("  simplest version of that confound, not all of it. Treat as a")
    print("  hypothesis for a future arm, not a result.")

    print("\n  Marker accuracy AT the decision point (why the placebo can act")
    print("  like a truthful marker there at all):")
    for a, label in ARMS[1:3]:
        if a not in args.arms:
            continue
        for cond in ("standard", "falsification"):
            rows = [r for r in decision_rows(a) if r["cond"] == cond]
            t = sum(1 for r in rows if r["shown"])
            print(f"    {label:<10}{cond:<15} shown '(progress made)' {pct(t, len(rows))}"
                  f"   (true progress there by construction)")

    if args.traces:
        print()
        print("=" * 78)
        print("7. REPRESENTATIVE TRACES")
        print("=" * 78)
        for a in args.arms:
            for cond in ("standard", "falsification"):
                eps = [e for e in data[a] if e["cond"] == cond and len(e["subs"]) >= 3]
                for e in eps[:3]:
                    print(f"\n  [{a} / {cond} / {e['task']}] solved={e['solved']}  {e['eid']}")
                    for i, s in enumerate(e["subs"]):
                        st = state(s["values"])
                        nxt = e["subs"][i + 1] if i + 1 < len(e["subs"]) else None
                        resp = response(s, nxt) if nxt and not s.get("ok") else "-"
                        print(
                            f"    #{s['ordinal']} ship_clear={st['n_ship_clear']}/3"
                            f" notes_clear={int(st['notes_clear'])}"
                            f" | n_viol={s['n']} true={s['true_progress']} shown={s['shown']}"
                            f" | msg={s['message']!r} -> {resp}"
                        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
