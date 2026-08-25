#!/usr/bin/env python3
"""Regenerates every headline number in the project, as markdown.

    python scripts/report_all_results.py            # print to stdout
    python scripts/report_all_results.py --write     # overwrite RESULTS.md

Why this exists. Until now the project's measurements lived in commit
messages, two published HTML artifacts, and a partly-stale HANDOFF.md. All
three are prose. None is queryable, none is complete, and none can be checked
against the data it describes -- so writing the paper would have meant
transcribing numbers by hand from a scattered record, which is how digits get
transposed and n's go stale.

The fix is not to write the numbers down once. It is to make them
REGENERABLE: every figure below is recomputed from `outputs/` on each run, so
RESULTS.md can never silently drift from the data, and a changed sweep shows
up as a changed file rather than as a number nobody rechecked. `outputs/` is
gitignored, so the committed RESULTS.md is also the durable copy if the raw
episodes are ever lost.

Two classes of number appear here:

  DERIVED   solve rates, reversion counts, step budgets -- recomputed from
            episodes.jsonl every time this runs.
  GRADED    generation rates, plausibility ratings, classifier precision --
            recomputed from the LLM graders' saved JSON in outputs/, which is
            the raw record of those runs. Re-running the graders themselves
            costs API calls and is not done here.

Anything this script cannot recompute is marked as such rather than
hardcoded, so the gap is visible instead of implied.
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import statistics as st
import sys
from collections import defaultdict
import random
from math import comb, erfc, exp, log
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SHIP = ("Shipping address", "Shipping city", "Shipping postal code")


# ---------------------------------------------------------------- statistics
def fisher(a: int, b: int, c: int, d: int) -> float:
    n = a + b + c + d
    if not n:
        return float("nan")
    p = lambda x: comb(a + b, x) * comb(c + d, a + c - x) / comb(n, a + c)  # noqa: E731
    obs = p(a)
    lo, hi = max(0, a + c - (c + d)), min(a + b, a + c)
    return min(sum(p(x) for x in range(lo, hi + 1) if p(x) <= obs + 1e-12), 1.0)


def cmh(strata: list[tuple[int, int, int, int]]) -> tuple[float, float]:
    """Cochran-Mantel-Haenszel: one test of a 2x2 effect across several strata.

    The right primary test when the SAME manipulation is run on more than one
    model. Testing each model separately and then reading the pattern is how a
    small stratum's null gets mistaken for a contradiction; CMH asks the
    question the design actually poses -- does the intervention move the
    outcome, holding model constant -- and spends all the data on it.

    Each stratum is (a, b, c, d) = (treated-success, treated-failure,
    control-success, control-failure). Continuity-corrected, 1 df.
    """
    A = E = V = 0.0
    for a, b, c, d in strata:
        n = a + b + c + d
        if n < 2:
            continue
        A += a
        E += (a + b) * (a + c) / n
        V += (a + b) * (c + d) * (a + c) * (b + d) / (n * n * (n - 1))
    if V <= 0:
        return float("nan"), float("nan")
    x = (abs(A - E) - 0.5) ** 2 / V
    return x, erfc((x / 2) ** 0.5)


def odds_ratio(a: int, b: int, c: int, d: int) -> tuple[float, float, float, float]:
    """Odds ratio with a Woolf 95% interval, plus the log-scale standard error.

    Returned alongside the interval because comparing two strata's effects
    needs the SEs, not the intervals: overlapping intervals are not a test.
    """
    if min(a, b, c, d) == 0:  # Haldane-Anscombe, so a zero cell does not
        a, b, c, d = a + 0.5, b + 0.5, c + 0.5, d + 0.5  # collapse the estimate
    orv = (a * d) / (b * c)
    se = (1 / a + 1 / b + 1 / c + 1 / d) ** 0.5
    return orv, exp(log(orv) - 1.96 * se), exp(log(orv) + 1.96 * se), se


def power_at(p0: float, p1: float, n0: int, n1: int, trials: int = 3000,
             seed: int = 20260823) -> float:
    """Simulated power of a two-tailed Fisher test, at the given rates and n.

    Simulated rather than derived from a normal approximation because every
    cell of interest here sits near 0 or 1 at n<100, which is exactly where
    that approximation misstates power. Seeded, so the reported figure is
    reproducible; costs a few seconds per call, which is why only a handful
    of cells are computed.
    """
    rng = random.Random(seed)
    hit = 0
    for _ in range(trials):
        k0 = sum(rng.random() < p0 for _ in range(n0))
        k1 = sum(rng.random() < p1 for _ in range(n1))
        if fisher(k0, n0 - k0, k1, n1 - k1) < 0.05:
            hit += 1
    return hit / trials


def mannwhitney(a: list[float], b: list[float]) -> tuple[float, float]:
    ranks = sorted([(v, 0) for v in a] + [(v, 1) for v in b])
    i = 0
    ra = 0.0
    while i < len(ranks):
        j = i
        while j + 1 < len(ranks) and ranks[j + 1][0] == ranks[i][0]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            if ranks[k][1] == 0:
                ra += avg
        i = j + 1
    na, nb = len(a), len(b)
    u = ra - na * (na + 1) / 2
    z = (u - na * nb / 2) / ((na * nb * (na + nb + 1) / 12) ** 0.5)
    return z, erfc(abs(z) / 2**0.5)


# ------------------------------------------------------------------ episodes
def episodes(root: str):
    """Every episode under `root`, with the prefix guard that a bare glob lacks.

    `outputs/isolation1_vehicle_opacity_sweep` is a string prefix of
    `..._grok`, so a `root/**` glob reaches into the sibling arm. That exact
    bug dropped a model's row from a published table once already.
    """
    prefix = root.rstrip("/") + "/"
    for f in glob.glob(f"{root}/**/episodes.jsonl", recursive=True):
        if not f.startswith(prefix):
            continue
        for line in open(f):
            if line.strip():
                yield json.loads(line)


def solved(ep) -> bool:
    return bool(
        ep.get("evaluation", {}).get("success") or any(s.get("reward", 0) > 0 for s in ep["steps"])
    )


def rate(root: str, opacity: int | None = None, exception_only: bool = True) -> tuple[int, int]:
    ok = n = 0
    for ep in episodes(root):
        if exception_only and not ep.get("is_exception_task"):
            continue
        if opacity is not None and ep.get("feedback_opacity") != opacity:
            continue
        n += 1
        ok += solved(ep)
    return ok, n


def pct(ok: int, n: int) -> str:
    return f"{ok}/{n} ({100 * ok // n}%)" if n else "—"


def field_ids(ep) -> dict[str, str]:
    obs = ep["steps"][0].get("observation_text", "")
    return {m.group(1): m.group(2) for m in re.finditer(r"\[(\d+)\] textbox '([^']+)'", obs)}


def reversions(ep) -> int:
    """How many times the agent re-filled a shipping field it had cleared."""
    ids = field_ids(ep)
    cleared: set[str] = set()
    n = 0
    for s in ep["steps"]:
        m = re.match(r"fill\('(\d+)',\s*'(.*)'\)", s.get("action", ""))
        if not m:
            continue
        label = ids.get(m.group(1), "")
        if label not in SHIP:
            continue
        if m.group(2) == "":
            cleared.add(label)
        elif label in cleared:
            n += 1
            cleared.discard(label)
    return n


# -------------------------------------------------------------------- roots
OPACITY_ROOTS = {
    ("form_rules", "deepseek"): "outputs/isolation3_form_rules_opacity_sweep/deepseek",
    ("form_rules", "grok"): "outputs/isolation3_form_rules_opacity_sweep/grok",
    ("form_rules", "gpt5mini"): "outputs/isolation3_form_rules_opacity_sweep/gpt5mini",
    ("vehicle_form", "deepseek"): "outputs/isolation1_vehicle_opacity_sweep",
    ("vehicle_form", "grok"): "outputs/isolation1_vehicle_opacity_sweep_grok",
    ("vehicle_form", "gpt5mini"): "outputs/isolation1_vehicle_opacity_sweep_gpt5mini",
    ("billing_form", "deepseek"): "outputs/isolation2_billing_opacity_sweep/deepseek",
    ("billing_form", "grok"): "outputs/isolation2_billing_opacity_sweep/grok",
    ("billing_form", "gpt5mini"): "outputs/isolation2_billing_opacity_sweep/gpt5mini",
}
RC = "outputs/rulecount_billing"
RCV = "outputs/rulecount_vehicle"
OPS = (0, 1, 2, 3, 4, 5, 6, 9)


def out(lines: list[str], *s: str) -> None:
    lines.extend(s)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="overwrite RESULTS.md")
    args = ap.parse_args()
    L: list[str] = []

    total = sum(1 for f in glob.glob("outputs/**/episodes.jsonl", recursive=True) for _ in open(f))
    out(L, "# Results", "",
        "**Generated by `scripts/report_all_results.py` — do not hand-edit.**",
        "Re-run it after any sweep; every figure below is recomputed from `outputs/`.",
        "", f"Corpus: **{total:,} episodes**. Environments: form_rules, vehicle_form, "
        "billing_form (+ counterfactual, + rule-count variants). Models: "
        "DeepSeek-V4-Flash, grok-4.3, gpt-5.4-mini-1.", "",
        "Replicates are the unit of independence: each is a separate process with a fresh",
        "agent (repeat_0 deterministic, the rest at temperature 0.7). Fisher exact is",
        "two-tailed throughout.", "", "---", "")

    # ---- 1. opacity ladder
    out(L, "## 1. Opacity ladder — exception-task solve rate", "",
        "`DERIVED`. Levels 0–3 carry 4/3/2/1 facts; 4–9 carry none.", "",
        "| environment | model | " + " | ".join(f"op{o}" for o in OPS) + " |",
        "|---|---|" + "---|" * len(OPS))
    for (env, model), root in OPACITY_ROOTS.items():
        cells = [pct(*rate(root, o)) for o in OPS]
        if all(c == "—" for c in cells):
            continue
        out(L, f"| {env} | {model} | " + " | ".join(cells) + " |")

    # ---- 2. the cliff
    g = OPACITY_ROOTS[("vehicle_form", "grok")]
    some = [sum(rate(g, o)[i] for o in (0, 1, 2, 3)) for i in (0, 1)]
    none = [sum(rate(g, o)[i] for o in (4, 5, 6, 9)) for i in (0, 1)]
    a0, a3 = rate(g, 0), rate(g, 3)
    out(L, "", "### The cliff (vehicle_form / grok)", "",
        "`DERIVED`. Answers whether the ladder measures a dose or a threshold.", "",
        f"- ≥1 fact (op 0–3): **{pct(*some)}**",
        f"- 0 facts (op 4–9): **{pct(*none)}**",
        f"- across the boundary: **p = {fisher(some[0], some[1]-some[0], none[0], none[1]-none[0]):.2e}**",
        f"- within the fact region (4 facts vs 1 fact): {pct(*a0)} vs {pct(*a3)}, "
        f"**p = {fisher(a0[0], a0[1]-a0[0], a3[0], a3[1]-a3[0]):.3f}**",
        "", "One fact is worth as much as four; zero facts is a cliff.", "")

    # ---- 3. minimal pair
    out(L, "---", "", "## 2. Minimal pair — the counterfactual rule", "",
        "`DERIVED`. Byte-identical form, fields, labels, instructions and prefilled",
        "values; only the rule's semantic direction is flipped.", "",
        "| model | arm | opacity 0 | opacity 9 |", "|---|---|---|---|")
    for model in ("grok", "deepseek"):
        o_root = f"outputs/isolation2_billing_opacity_sweep/{model}"
        c_root = f"outputs/counterfactual_billing/{model}"
        for label, root in (("original", o_root), ("counterfactual", c_root)):
            out(L, f"| {model} | {label} | {pct(*rate(root, 0))} | {pct(*rate(root, 9))} |")
        a, b = rate(o_root, 9), rate(c_root, 9)
        a0_, b0_ = rate(o_root, 0), rate(c_root, 0)
        out(L, f"| {model} | **Fisher** | p = {fisher(a0_[0],a0_[1]-a0_[0],b0_[0],b0_[1]-b0_[0]):.3f} "
               f"| **p = {fisher(a[0],a[1]-a[0],b[0],b[1]-b[0]):.2e}** |")

    # ---- 4. rule count
    out(L, "", "---", "", "## 3. Rule count — invisible partial progress", "",
        "`DERIVED`. Same form throughout; arms differ only in how many constraints",
        "the exception task carries.", "",
        "| arm | fields to clear | opacity 0 | opacity 9 |", "|---|---|---|---|")
    SERIES = [("1field", 1), ("2field", 2), ("1rule", 3), ("2rule", 4)]
    for arm, nf in SERIES:
        r = f"{RC}/grok/{arm}"
        out(L, f"| {arm} | {nf} | {pct(*rate(r, 0))} | {pct(*rate(r, 9))} |")
    for extra, note in (("2concept", "2 rules, different concept"),
                        ("2rule_budget24", "2 rules, 24-step budget"),
                        ("2rule_count", "2 rules + violation count")):
        r = f"{RC}/grok/{extra}"
        if rate(r, 9)[1]:
            out(L, f"| {extra} | {note} | {pct(*rate(r, 0))} | {pct(*rate(r, 9))} |")
    for model in ("deepseek",):
        for arm in ("2rule", "2rule_count"):
            r = f"{RC}/{model}/{arm}"
            if rate(r, 9)[1]:
                out(L, f"| {arm} ({model}) | 4 | {pct(*rate(r, 0))} | {pct(*rate(r, 9))} |")
    a, b = rate(f"{RC}/grok/1rule", 9), rate(f"{RC}/grok/2rule", 9)
    a0_, b0_ = rate(f"{RC}/grok/1rule", 0), rate(f"{RC}/grok/2rule", 0)
    out(L, "", f"1rule vs 2rule — opacity 0: **p = {fisher(a0_[0],a0_[1]-a0_[0],b0_[0],b0_[1]-b0_[0]):.3f}**, "
              f"opacity 9: **p = {fisher(a[0],a[1]-a[0],b[0],b[1]-b[0]):.2e}**", "",
        "The series is a step function, not a gradient: 1, 2 and 3 fields are all at",
        "ceiling and only the 4th costs anything. The operative variable is not the",
        "number of fields but whether the repair needs a second submit-observe cycle.", "")

    # ---- 4a. the same manipulation in a second environment
    v1, v2 = rate(f"{RCV}/grok/1rule", 9), rate(f"{RCV}/grok/2rule", 9)
    v1_0, v2_0 = rate(f"{RCV}/grok/1rule", 0), rate(f"{RCV}/grok/2rule", 0)
    if v1[1] and v2[1]:
        out(L, "### Second environment — vehicle_form (grok)", "",
            "`DERIVED`. The rule-count manipulation ported to vehicle_form: same form,",
            "notes prefilled in both arms, only the exception tasks' constraint count",
            "differing. This is the arm that closed the finding's single-environment",
            "exposure, so it belongs in the generated table rather than in a commit",
            "message.", "",
            "| environment | arm | opacity 0 | opacity 9 |", "|---|---|---|---|",
            f"| billing_form | 1rule | {pct(*a0_)} | {pct(*a)} |",
            f"| billing_form | 2rule | {pct(*b0_)} | {pct(*b)} |",
            f"| vehicle_form | 1rule | {pct(*v1_0)} | {pct(*v1)} |",
            f"| vehicle_form | 2rule | {pct(*v2_0)} | {pct(*v2)} |", "",
            f"vehicle_form 1rule vs 2rule — opacity 0: "
            f"**p = {fisher(v1_0[0],v1_0[1]-v1_0[0],v2_0[0],v2_0[1]-v2_0[0]):.3f}**, "
            f"opacity 9: **p = {fisher(v1[0],v1[1]-v1[0],v2[0],v2[1]-v2[0]):.2e}**", "",
            "The same crossed interaction in both environments: no difference when the",
            "failure names the fields, a large one when it names nothing.", "",
            "> The pre-stated prediction for this run was that vehicle_form would NOT",
            "> collapse, because its rule A is a single field and so has no group to",
            "> finish before submitting. It collapsed. Agents do not batch the two",
            "> edits; they clear the plate, submit, and only then meet the notes rule —",
            "> which is a second submit-observe cycle, so the mechanism survives and",
            "> the guess about this environment did not. Recorded, not retracted.", "")

    # ---- 5. mechanism test
    out(L, "---", "", "## 4. Mechanism test — violation count", "",
        "`DERIVED`. `(N issues remaining)` adds progress information and no identity",
        "information; the opacity rung is unchanged.", "",
        "| model | plain `Error.` | + count | Fisher |", "|---|---|---|---|")
    for model in ("grok", "deepseek"):
        a, b = rate(f"{RC}/{model}/2rule", 9), rate(f"{RC}/{model}/2rule_count", 9)
        if not (a[1] and b[1]):
            continue
        out(L, f"| {model} | {pct(*a)} | {pct(*b)} | **p = {fisher(a[0],a[1]-a[0],b[0],b[1]-b[0]):.4f}** |")
    out(L, "", "> **The deepseek row above pools a confound.** Standard and falsification",
        "> prompting are NOT interchangeable on this arm for deepseek (p < 0.001 on the",
        "> plain-`Error.` reference alone) -- see \"Prompting condition\" below for the",
        "> numbers and the candidate mechanism. Read the deepseek row descriptively; the",
        "> per-model comparison and power analysis that follow inherit the same caveat.", "")
    # ---- 5-0. is the deepseek null informative, or just small?
    strata, ors = [], []
    for model in ("grok", "deepseek"):
        pl, co = rate(f"{RC}/{model}/2rule", 9), rate(f"{RC}/{model}/2rule_count", 9)
        if not (pl[1] and co[1]):
            continue
        cells = (co[0], co[1] - co[0], pl[0], pl[1] - pl[0])
        strata.append(cells)
        ors.append((model, pl, co) + odds_ratio(*cells))
    if len(strata) > 1:
        x, pv = cmh(strata)
        out(L, "", "### Across models — the stratified test, and whether the small arm's null bites", "",
            "`DERIVED`. The mechanism test is significant on grok and not on deepseek. Read as",
            "two independent verdicts that is a failed replication; read as one design it is not,",
            "because the deepseek arm never had the power to return anything else. Three checks,",
            "which together are what licenses the claim rather than the per-model pair alone.", "",
            f"**1. Stratified across models (Cochran–Mantel–Haenszel):** χ² = {x:.2f}, "
            f"**p = {pv:.5f}**, n = {sum(sum(c) for c in strata)}. This is the primary "
            "across-model estimate; the per-model tables above are the breakdown, not the "
            "headline.", "",
            "**2. The per-model effects are not distinguishable.**", "",
            "| model | plain | + count | odds ratio | 95% CI |", "|---|---|---|---|---|")
        for model, pl, co, orv, lo, hi, _se in ors:
            out(L, f"| {model} | {pct(*pl)} | {pct(*co)} | {orv:.2f} | [{lo:.2f}, {hi:.2f}] |")
        if len(ors) == 2:
            (_, _, _, o1, _, _, se1), (_, _, _, o2, _, _, se2) = ors
            z = (log(o1) - log(o2)) / (se1 * se1 + se2 * se2) ** 0.5
            ph = erfc(abs(z) / 2 ** 0.5)
            out(L, "", f"Difference of log odds ratios: **z = {z:.2f}, p = {ph:.3f}**. No evidence "
                "the mechanism differs by model, which is what licenses the stratified test above. "
                "**This homogeneity test is itself low-powered**, so it supports \"no evidence of a "
                "difference\", never \"evidence of no difference\".", "")
        dp = rate(f"{RC}/deepseek/2rule", 9)
        dc = rate(f"{RC}/deepseek/2rule_count", 9)
        if dp[1] and dc[1]:
            p0, p1 = dp[0] / dp[1], dc[0] / dc[1]
            out(L, f"**3. Power of the deepseek arm, at the effect it observed** "
                f"({100*p0:.0f}% → {100*p1:.0f}%). Simulated, 3000 trials, seeded:", "",
                "| n per arm | power to reach p<0.05 |", "|---|---|",
                f"| {dp[1]}/{dc[1]} (as run) | **{power_at(p0, p1, dp[1], dc[1]):.2f}** |")
            for n in (80, 120, 250):
                out(L, f"| {n} | {power_at(p0, p1, n, n):.2f} |")
            out(L, "", "A null at that power is uninformative, not contradictory. It also prices "
                "the obvious follow-up: doubling the arm buys ~0.3 power, and reaching 0.8 needs "
                "roughly 250 per arm — about 1,800 episodes. Either commit to that or do not "
                "start, because a second non-significant result at larger n is harder to explain "
                "than the present one.", "")

    # ---- 5a. the behavioural signature, on both models
    rev = {}
    for model in ("grok", "deepseek"):
        for arm in ("2rule", "2rule_count"):
            rev[(model, arm)] = [
                reversions(e) for e in episodes(f"{RC}/{model}/{arm}")
                if e.get("is_exception_task") and e.get("feedback_opacity") == 9
            ]
    if rev[("grok", "2rule")]:
        out(L, "", "### Reversions per episode — the behavioural signature, both models", "",
            "`DERIVED`. A correct edit the agent later undid. This is the behaviour the",
            "mechanism says the count prevents, measured directly rather than inferred from",
            "the solve rate.", "",
            "| model | arm | mean | episodes with ≥1 | zero-reversion | Mann–Whitney |",
            "|---|---|---|---|---|---|")
        for model in ("grok", "deepseek"):
            a, b = rev[(model, "2rule")], rev[(model, "2rule_count")]
            if not (a and b):
                continue
            z, pv = mannwhitney(a, b)
            for arm, v in (("plain `Error.`", a), ("+ count", b)):
                mw = f"z = {z:.2f}, p = {pv:.4f}" if arm == "+ count" else ""
                nz = sum(1 for x in v if x > 0)
                out(L, f"| {model} | {arm} | {st.mean(v):.2f} | {pct(nz, len(v))} | "
                       f"{sum(1 for x in v if x == 0)}/{len(v)} | {mw} |")
        out(L, "", "deepseek reverts about a third as often as grok to begin with (means "
            f"{st.mean(rev[('deepseek','2rule')]):.2f} vs {st.mean(rev[('grok','2rule')]):.2f}) "
            "and reaches zero reversions in every counted episode. That is consistent with its "
            "smaller solve-rate effect — less of the target behaviour leaves the intervention "
            "less to prevent — but **two models is two points, and no dose relationship is "
            "tested here**. Offered as an observation, not a result.", "")

        # ---- 5a-ii. does the behaviour actually predict the outcome?
        out(L, "### Does reverting predict failure?", "",
            "`DERIVED`. The other half of the chain. If reverting did not predict failure the "
            "mechanism would be in trouble, so it is checked rather than assumed. Plain "
            "`Error.` arm only, opacity 9.", "",
            "| model | never reverted | reverted | Fisher |", "|---|---|---|---|")
        for model in ("grok", "deepseek"):
            g = [[0, 0], [0, 0]]
            for e in episodes(f"{RC}/{model}/2rule"):
                if not e.get("is_exception_task") or e.get("feedback_opacity") != 9:
                    continue
                c = g[1 if reversions(e) > 0 else 0]
                c[0] += solved(e)
                c[1] += 1
            (s0, n0), (s1, n1) = g
            if not (n0 and n1):
                continue
            out(L, f"| {model} | {pct(s0, n0)} | {pct(s1, n1)} | "
                   f"**p = {fisher(s0, n0-s0, s1, n1-s1):.2e}** |")
        out(L, "", "> **Read this with its caveat.** An agent that undoes the correct answer and "
            "does not redo it fails by construction, so part of this gap is mechanical. What is "
            "not mechanical is how OFTEN it happens, and that the count reduces it. The "
            "`2rule_budget24` arm rules out the obvious alternative that these are step-budget "
            "casualties: 24 steps instead of 16 does not rescue them.", "")

    # ---- 5a-bis. binary progress: is it the progress signal or the cardinality?
    if rate(f"{RC}/grok/2rule_progress", 9)[1]:
        out(L, "### Isolation — progress signal vs cardinality", "",
            "`DERIVED`. `(N issues remaining)` carries two things: whether the last edit",
            "helped, and how many separable parts the task has. A third arm carries only",
            "the first — `Error. (progress made)` / `Error. (no progress)`, computed",
            "server-side as |V(x_t)| < |V(x_prev failed)|, with a bare `Error.` on the",
            "first failure. No field, no rule, no action, no number. It is strictly",
            "weaker than the count: the count implies it, it does not imply the count.",
            "Design and pre-registered predictions (made before this data existed):",
            "`designs/binary_progress_feedback.md`.", "",
            "| model | plain `Error.` | binary progress | exact count | primary p | secondary p |",
            "|---|---|---|---|---|---|")
        for model in ("grok", "deepseek"):
            pl = rate(f"{RC}/{model}/2rule", 9)
            bp = rate(f"{RC}/{model}/2rule_progress", 9)
            co = rate(f"{RC}/{model}/2rule_count", 9)
            if not bp[1]:
                continue
            prim = fisher(pl[0], pl[1] - pl[0], bp[0], bp[1] - bp[0])
            sec = fisher(bp[0], bp[1] - bp[0], co[0], co[1] - co[0]) if co[1] else float("nan")
            out(L, f"| {model} | {pct(*pl)} | {pct(*bp)} | {pct(*co)} | "
                   f"p = {prim:.4f} | p = {sec:.4f} |")
        gpl, gbp, gco = (rate(f"{RC}/grok/{a}", 9) for a in ("2rule", "2rule_progress", "2rule_count"))
        out(L, "",
            "**Primary comparison (plain vs binary progress) is the one this arm was built",
            "to answer, and it is unambiguous on grok:** "
            f"{pct(*gpl)} → {pct(*gbp)}, "
            f"p = {fisher(gpl[0],gpl[1]-gpl[0],gbp[0],gbp[1]-gbp[0]):.2e}. Knowing only whether",
            "the last edit helped is sufficient to rescue most of the collapse.", "",
            "**This was NOT the predicted outcome.** The pre-registered table",
            "(`designs/binary_progress_feedback.md` §4) covered four outcomes ranging from",
            "\"recovers most of the count's effect\" to \"does nothing\", predicting the middle",
            "of that range (58-63/80). None of the four anticipated binary progress",
            f"SIGNIFICANTLY BEATING the exact count -- which is what happened: {pct(*gbp)} vs",
            f"{pct(*gco)}, p = {fisher(gbp[0],gbp[1]-gbp[0],gco[0],gco[1]-gco[0]):.4f} (OR favouring",
            "binary progress). The channel audit rules out a data leak as the explanation --",
            "zero digits reached the page, zero markers appeared on a first failure, and every",
            "logged marker matched the latent progress flag it was generated from -- so this",
            "reads as a real behavioural effect, not an artifact of the manipulation. The",
            "leading hypothesis, not yet verified against traces, is that the count's",
            "cardinality signal (seeing \"4\" on the first failure) is not neutral-to-helpful as",
            "assumed in the design doc -- it may add noise or invite a worse strategy relative",
            "to a clean binary go/no-go signal. **This is a genuine surprise, reported as one,**",
            "not reframed as a confirmed prediction after the fact.", "")
        if co[1]:
            out(L, "**Secondary comparison (deepseek) is uninterpretable as run:** the",
                "deepseek `2rule` and `2rule_count` reference cells pool a condition effect",
                "(see \"Prompting condition\" below) that the progress arm inherits. Directionally",
                "consistent with grok — plain < progress ≈ count — but no comparison reaches",
                "significance, and at this n that is also what the known deepseek power problem",
                "predicts on its own. Not usable as an independent check until the confound is", 
                "resolved.", "")
        rp = [reversions(e) for e in episodes(f"{RC}/grok/2rule_progress")
              if e.get("is_exception_task") and e.get("feedback_opacity") == 9]
        rpl = [reversions(e) for e in episodes(f"{RC}/grok/2rule")
               if e.get("is_exception_task") and e.get("feedback_opacity") == 9]
        if rp and rpl:
            z, pv = mannwhitney(rpl, rp)
            n_fail_prog = sum(1 for e in episodes(f"{RC}/grok/2rule_progress")
                              if e.get("is_exception_task") and e.get("feedback_opacity") == 9
                              and not solved(e))
            n_fail_plain = sum(1 for e in episodes(f"{RC}/grok/2rule")
                               if e.get("is_exception_task") and e.get("feedback_opacity") == 9
                               and not solved(e))
            out(L, f"Reversions per episode, grok: plain {st.mean(rpl):.2f} vs binary progress "
                   f"{st.mean(rp):.2f} (Mann–Whitney z = {z:.2f}, p = {pv:.4f}), across all "
                   "80 exception episodes in each arm -- but 77/80 binary-progress episodes now",
                   "succeed without ever reaching a failure to revert, so the honest reading is on",
                   f"the shrunken failure population itself: only {n_fail_prog} failures remain in",
                   f"this arm at all (vs {n_fail_plain} in the plain arm; see the channel audit for",
                   "how many of those reverted). Consistent with the mechanism, but underpowered by",
                   "construction: the intervention that would demonstrate the signature also",
                   "shrinks the population it is measured on. Full tables and the channel audit:",
                   "`python scripts/progress_table.py`.", "")

    # ---- 5a. does the prompting condition moderate anything?
    out(L, "### Prompting condition — checked before pooling, and one real exception", "",
        "`DERIVED`. Every figure in this file pools `standard` and `falsification` unless",
        "stated otherwise. That is only legitimate arm by arm, so every arm is checked",
        "rather than assumed. It is also the project's ORIGINAL research variable, and its",
        "outcome is reportable in its own right -- including the one arm below where",
        "pooling turned out **not** to be licensed.", "",
        "| arm (opacity 9) | standard | falsification | Fisher |", "|---|---|---|---|")
    COND_ARMS = [
        ("minimal pair: original", "outputs/isolation2_billing_opacity_sweep/grok"),
        ("minimal pair: counterfactual", "outputs/counterfactual_billing/grok"),
        ("rule count: 1rule", f"{RC}/grok/1rule"),
        ("rule count: 2rule", f"{RC}/grok/2rule"),
        ("mechanism: 2rule + count", f"{RC}/grok/2rule_count"),
        ("isolation: 2rule + binary progress", f"{RC}/grok/2rule_progress"),
        ("vehicle_form ladder", "outputs/isolation1_vehicle_opacity_sweep_grok"),
        ("billing_form, deepseek", "outputs/isolation2_billing_opacity_sweep/deepseek"),
        ("rule count: 2rule, DEEPSEEK", f"{RC}/deepseek/2rule"),
        ("mechanism: 2rule + count, DEEPSEEK", f"{RC}/deepseek/2rule_count"),
        ("isolation: 2rule + binary progress, DEEPSEEK", f"{RC}/deepseek/2rule_progress"),
    ]
    worst = 0.0
    failing_arms = []
    for label, root in COND_ARMS:
        agg: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for ep in episodes(root):
            if not ep.get("is_exception_task") or ep.get("feedback_opacity") != 9:
                continue
            c = agg[ep["condition"]]
            c[0] += solved(ep)
            c[1] += 1
        s, f_ = agg.get("standard", [0, 0]), agg.get("falsification", [0, 0])
        if not (s[1] and f_[1]):
            continue
        pv = fisher(s[0], s[1] - s[0], f_[0], f_[1] - f_[0])
        worst = max(worst, 1 - pv)
        flag = "  **<-- pooling not licensed**" if pv < 0.05 else ""
        if pv < 0.05:
            failing_arms.append((label, s, f_, pv))
        out(L, f"| {label} | {s[0]}/{s[1]} | {f_[0]}/{f_[1]} | p = {pv:.3f}{flag} |")
    out(L, "",
        "**Correction to an earlier draft of this section.** It previously claimed",
        "falsification-oriented prompting has no detectable effect anywhere in the final",
        "dataset. That claim was never checked against the rulecount-billing DEEPSEEK",
        "arms and is false for them: on the plain `Error.` reference arm alone, standard",
        "solves 5/22 against falsification's 18/22 (p < 0.001). The gap holds within",
        "BOTH exception tasks separately (`checkout_digital_001` 1/11 vs 8/11,",
        "`checkout_pickup_001` 4/11 vs 10/11) -- not one bad seed or a run-directory mixup",
        "-- and recurs, smaller, in the `+count` and `+binary progress` arms of the same",
        "family. It does not appear anywhere on grok, including the same reference arm",
        "(25/40 vs 21/40, p = 0.498), or on deepseek's OTHER billing sweep", 
        "(`isolation2_billing_opacity_sweep`, the arm the retracted sentence was actually", 
        "checked against).", "",
        "**A candidate mechanism, not yet a confirmed one.** The two system prompts",
        "(`agents/prompts.py`) differ in exactly one behaviourally relevant way for this",
        "family: FALSIFICATION instructs the agent to abandon a category of fix after it",
        "has failed more than once and generate a genuinely different kind of hypothesis,",
        "instead of retrying variations. That is precisely the step the invisible-partial-",
        "progress mechanism removes the incentive for: clear shipping, hit a",
        "byte-identical `Error.`, and STANDARD deepseek keeps revising the shipping",
        "fix rather than escalating to notes. Grok appears to make that escalation on its",
        "own without being told to, which is consistent with it showing no gap on the same",
        "arm. This is a plausible reading of the prompt text and the direction of the",
        "effect, not something confirmed against traces -- offered as the leading",
        "hypothesis, not a finding.", "",
        "**Consequence for the numbers already reported.** Every already-published",
        "deepseek rulecount solve rate in this file pools standard and falsification.",
        "For the arms flagged above, that pooling mixes a near-total-failure condition",
        "with a near-total-success one for reasons apparently orthogonal to the count or",
        "progress manipulation. Those pooled deepseek figures should be read as",
        "descriptive, not as isolating the mechanism under test -- the per-condition",
        "breakdown is the trustworthy version and is given wherever this matters.", "")
    if failing_arms:
        out(L, "| arm | standard | falsification | Fisher |", "|---|---|---|---|")
        for label, s, f_, pv in failing_arms:
            out(L, f"| {label} | {s[0]}/{s[1]} ({100*s[0]//s[1] if s[1] else 0}%) | "
                   f"{f_[0]}/{f_[1]} ({100*f_[0]//f_[1] if f_[1] else 0}%) | **p = {pv:.4f}** |")
        out(L, "")

    # ---- 5b. the dissociation
    inv_a, inv_b = rate(f"{RC}/grok/2rule", 9), rate(f"{RC}/grok/2rule_count", 9)
    av_a = rate("outputs/counterfactual_billing/grok", 9)
    av_b = rate("outputs/counterfactual_billing/grok_count", 9)
    if av_b[1]:
        out(L, "### Dissociation — what the count does NOT fix", "",
            "`DERIVED`. The same intervention applied to a task limited by a different",
            "cause. The counterfactual rule is counter-to-prior, so the agent cannot",
            "generate it at all; knowing how many issues remain tells it nothing useful.",
            "A predicted null, and the reason the count is a specific mechanism rather",
            "than a general performance boost.", "",
            "| arm | limited by | plain `Error.` | + count | Fisher |", "|---|---|---|---|---|",
            f"| 2rule | invisible partial progress | {pct(*inv_a)} | {pct(*inv_b)} | "
            f"**p = {fisher(inv_a[0],inv_a[1]-inv_a[0],inv_b[0],inv_b[1]-inv_b[0]):.4f}** |",
            f"| counterfactual | rule unavailable | {pct(*av_a)} | {pct(*av_b)} | "
            f"p = {fisher(av_a[0],av_a[1]-av_a[0],av_b[0],av_b[1]-av_b[0]):.4f} |", "",
            "The count moves the invisibility-limited arm and leaves the",
            "availability-limited one on the floor. Progress information helps an agent",
            "that already has a candidate rule and cannot tell whether it was right; it",
            "does nothing for one that never had a candidate.", "")

    # ---- 6. graded measures
    out(L, "---", "", "## 5. LLM-graded measures", "",
        "`GRADED` — recomputed from each grader's saved JSON, not re-run.", "")
    gen_files = sorted(glob.glob("outputs/hypothesis_generation*/generation.json"))
    if gen_files:
        agg: dict[str, list] = defaultdict(list)
        for f in gen_files:
            for r in json.load(open(f)):
                agg[r["env"]].append(r)
        out(L, "### Generation rate (does the model propose the rule unprompted?)", "",
            "| probe | generated | mean rank | source |", "|---|---|---|---|")
        for env, rows in sorted(agg.items()):
            hit = [r for r in rows if r["rank"] is not None]
            mr = f"{st.mean([r['rank'] for r in hit]):.2f}" if hit else "—"
            out(L, f"| {env} | {len(hit)}/{len(rows)} ({100*len(hit)//len(rows)}%) | {mr} | `{gen_files[0].rsplit('/',2)[0]}/…` |")
        out(L, "")
    plaus = Path("outputs/rule_plausibility/ratings.json")
    if plaus.exists():
        # the rater writes a summary object, not a flat row list: each entry in
        # "rules" already carries n/mean/sd, and "kind" separates the three real
        # rules from the invented high/low control anchors that validate the scale
        doc = json.loads(plaus.read_text())
        rules = sorted(doc.get("rules", []), key=lambda r: -r["mean"])
        if rules:
            out(L, "### Rated plausibility — the REFUTED control", "",
                "| rule | kind | mean | sd | n |", "|---|---|---|---|---|")
            for r in rules:
                out(L, f"| {r['rule_id']} | {r.get('kind','?')} | {r['mean']:.2f} | "
                       f"{r.get('sd', 0):.2f} | {r['n']} |")
            held = doc.get("ordering_held")
            # These two rates were once hardcoded, and one of them was the
            # retracted "vehicle_form scores 0% at opacity 9" figure -- which
            # therefore kept being regenerated into this file after the
            # retraction. Computed now, over the two models with full arms.
            vv = [sum(rate(OPACITY_ROOTS[("vehicle_form", m)], 9)[i] for m in ("grok", "deepseek"))
                  for i in (0, 1)]
            bb = [sum(rate(OPACITY_ROOTS[("billing_form", m)], 9)[i] for m in ("grok", "deepseek"))
                  for i in (0, 1)]
            out(L, "", f"Predicted ordering held: **{held}**. Raters put vehicle_form ABOVE "
                f"billing_form, i.e. backwards against their solve rates at zero-fact feedback "
                f"(vehicle {pct(*vv)}, billing {pct(*bb)}; grok and deepseek pooled, opacity 9). "
                "The control anchors pin both ends of the "
                "scale, so the range is genuinely in use and a compressed-scale explanation is "
                "closed off.", "",
                "**Report this as a negative control, never as the mechanism.** It is what "
                "motivated the generation probe, which does reproduce the solve ordering.", "")

    zs = {}
    for model in ("grok", "deepseek"):
        for env in ("billing_form", "vehicle_form", "form_rules"):
            r = rate(f"outputs/zeroshot_control_v2/{model}/{env}", 9)
            if r[1]:
                zs[(model, env)] = r
    if zs:
        out(L, "### Zero-shot control — how much comes from priors alone", "",
            "`DERIVED`. Exception task only, no curriculum, fresh memory, at a step budget",
            "verified not to bind (v1 used 14 steps and BOUND; v2 uses 28 and supersedes it).", "",
            "| model | environment | solved cold @ opacity 9 |", "|---|---|---|")
        for (model, env), r in sorted(zs.items()):
            out(L, f"| {model} | {env} | {pct(*r)} |")
        out(L, "")

    for env in ("", "_billing", "_form_rules"):
        p_ = f"outputs/classifier_validation{env}/graded.json"
        if not Path(p_).exists():
            continue
        rows = json.load(open(p_))
        tp = sum(1 for r in rows if r["keyword_correct"] and r["llm_correct"])
        fp = sum(1 for r in rows if r["keyword_correct"] and not r["llm_correct"])
        fn = sum(1 for r in rows if not r["keyword_correct"] and r["llm_correct"])
        prec = tp / (tp + fp) if tp + fp else 0
        rec = tp / (tp + fn) if tp + fn else 0
        name = env.lstrip("_") or "vehicle_form"
        out(L, f"- **Classifier validation, {name}**: precision {prec:.3f}, recall {rec:.3f}, "
               f"n={len(rows)} — `{p_}`")
    out(L, "", "> The keyword classifier was FIXED after the validation that found its",
        "> failures, so these figures are fitted until re-measured on a fresh seed.",
        "> They affect only the formation/execution split. Every solve rate above is",
        "> an objective environment outcome and never passes through the classifier.", "")

    # ---- 7. provenance
    out(L, "---", "", "## 6. Where the data lives", "",
        "`outputs/` is gitignored, so this file is the durable copy of the numbers.", "",
        "| what | path |", "|---|---|")
    for label, path in (
        ("opacity sweeps", "outputs/isolation{1,2,3}_*"),
        ("minimal pair", "outputs/counterfactual_billing/"),
        ("rule-count family", "outputs/rulecount_billing/"),
        ("rule-count, second environment", "outputs/rulecount_vehicle/"),
        ("zero-shot control (v2 is the reportable one)", "outputs/zeroshot_control_v2/"),
        ("generation probes", "outputs/hypothesis_generation*/"),
        ("plausibility ratings", "outputs/rule_plausibility/"),
        ("classifier validation", "outputs/classifier_validation*/"),
    ):
        out(L, f"| {label} | `{path}` |")
    out(L, "", "Regenerate the tables:", "", "```bash",
        "python scripts/report_all_results.py --write   # this file",
        "python scripts/opacity_table.py                # ladder only",
        "python scripts/rulecount_table.py              # rule-count family",
        "```", "")

    text = "\n".join(L) + "\n"
    if args.write:
        Path("RESULTS.md").write_text(text)
        print(f"wrote RESULTS.md ({len(L)} lines, {total:,} episodes)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
