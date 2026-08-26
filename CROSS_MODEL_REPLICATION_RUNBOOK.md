# Cross-model replication runbook

**Purpose.** Reproduce the frozen grok-4.3 observability result on three further
models — **V4Pro**, **V4Flash**, **GPT OSS 120B** — using the *existing*
implementation, with the experimental controls held byte-for-byte where the
repository already fixes them.

**Source of truth for the science:** `PAPER_DIRECTION_HANDOFF.md` (frozen
story), `RESULTS.md` §4 (frozen numbers), `designs/binary_progress_feedback.md`
and `designs/placebo_progress_feedback.md` (pre-registered predictions).
**Source of truth for the mechanics:** this file.

**Rules of engagement.**

1. The grok-4.3 results are **frozen**. Never re-run, overwrite, or "top up" any
   cell under `outputs/rulecount_billing/grok/`.
2. Every new episode goes under `outputs/cross_model_replication/<model>/` and
   nowhere else. The existing trees stay untouched.
3. **Never commit credentials.** Keys live in `.env` (already gitignored).
   No key, endpoint secret, or token goes in a script, a config, a log excerpt,
   a commit message, `metrics.json`, or `summary.md`.
4. **If a configuration value is unresolved, stop and ask.** Do not guess a
   deployment name, an endpoint, a port, a replicate count, or a horizon. Every
   known gap is listed in §1 and §3 — an unlisted gap is a reason to stop, not
   to improvise.
5. Do not invent numbers. Every figure that leaves this work must be
   recomputable from `outputs/` by a command in this runbook.

---

## 1. Blocking preflight

Nothing in Priority 1 may start until every row is resolved. Rows marked
**UNRESOLVED** are the ones the group must supply; they are unresolved because
the repository genuinely does not contain them, not because they were not
looked for.

| # | Item | Status | How to resolve |
|---|---|---|---|
| BP1 | V4Pro deployment name (`agent.model_name`) and endpoint | **UNRESOLVED** — no V4Pro deployment appears anywhere in the repo | Read it off the Azure/provider deployment page; record it in `.env` as shell vars, never in a tracked file |
| BP2 | GPT OSS 120B deployment name and endpoint | **UNRESOLVED** — no gpt-oss deployment appears anywhere in the repo | Same as BP1. Also decide whether it is served Azure-style or plain OpenAI-compatible (BP4) |
| BP3 | V4Flash deployment name and endpoint | **RESOLVED** — `DeepSeek-V4-Flash` at `https://ivanhor2003-6937-resource.openai.azure.com/openai/v1` (`scripts/run_rulecount_progress_sweep.sh`) | Confirm the deployment still exists on the teammate's subscription before use |
| BP4 | Client path per model | Decided by env vars | `falsifygui/agents/llm_agent.py:83-120`: the Azure client is used when `OPENAI_API_TYPE=azure` **or** the base URL contains `openai.azure.com`. The repo `.env.example` sets `OPENAI_API_TYPE=azure` globally — if GPT OSS 120B is served by a plain OpenAI-compatible endpoint, that variable must be **unset in that sweep's process only**, or every request goes down the Azure path |
| BP5 | Ports free | Check before every launch | Use the §5 port table. Verify with `netstat -an \| grep LISTEN` — `lsof`/`ps` are unreliable in this sandbox and a stale listener with no visible owner has cost this project runs before. Never kill a process you did not start; move to an unused port instead |
| BP6 | V4Flash policy decision | **UNRESOLVED — needs the group's answer** | `outputs/rulecount_billing/deepseek/` already holds partial V4Flash data at unequal n (see D8). Default assumed by this runbook: **run V4Flash fresh in the new tree**, leave the old tree frozen as prior partial data. Confirm before spending on V4Flash |

Environment sanity (free, no API calls):

```bash
make test && make smoke-test
```

---

## 2. Canonical controls — preserve exactly

Read off `configs/rulecount_billing_form_{standard,falsification}.yaml`, the
sweep scripts, and the resolved configs of the frozen grok cells. These are the
"same task instances, seeds, horizon, inference settings, prompt split" the
brief requires.

| Control | Canonical value | Where it is fixed |
|---|---|---|
| Environment | `billing_form` | run configs |
| Task file | `configs/billing_form_tasks_2rule.yaml` | `FALSIFYGUI_BILLING_FORM_TASKS` in each sweep script |
| Task instances & order | fixed: `checkout_physical_001`, `_002`, `_003`, `checkout_digital_001`, `checkout_pickup_001` | `tasks.order_mode: fixed` in the run configs |
| Exception tasks | `checkout_digital_001`, `checkout_pickup_001` — **2 of the 5 episodes per run** | `is_exception: true` in the task file |
| Feedback opacity | `9` (zero-fact) | `--set environment.feedback_opacity=9` |
| Horizon | `max_steps: 14` | run configs; confirmed in every frozen cell's `config_resolved.yaml` (see D3) |
| Memory | `memory_mode: persistent` | run configs |
| Seeds | `42 + repeat_id` → 42…61 for repeats 0…19 | sweep scripts |
| Temperature convention | repeat 0 at `0.0`; repeats 1–19 at `0.7` | sweep scripts |
| Prompt policies | `standard` and `falsification`, run as separate cells, **never pooled by default** | `condition:` in the two run configs |
| Replicates | 20 per prompt condition per arm | progress/placebo sweep scripts (see D4 for the plain arm) |
| Harness nudges | **enabled** (leave `FALSIFYGUI_DISABLE_NUDGES` unset) | `falsifygui/agents/llm_agent.py:288` |
| Feedback arm switches (mutually exclusive, per **process**) | `FALSIFYGUI_SHOW_VIOLATION_COUNT` / `FALSIFYGUI_SHOW_PROGRESS` / `FALSIFYGUI_SHOW_PLACEBO_PROGRESS` | `falsifygui/environments/form_rules/feedback.py:202-235` |
| Arm/port guard | each arm gets its **own port**; the runner refuses to reuse a server whose `/health` `feedback_arm` differs | `falsifygui/experiments/runner.py:81-107` |

Marker semantics, for the Priority 2 test: the binary marker is
`|V(x_t)| < |V(x_prev)|`, rendered `(progress made)` / `(no progress)`
(`feedback.py:238-283`); the count renders `(N issue[s] remaining)`.

---

## 3. Discrepancy register

Documented, not silently reconciled. Each entry says what the brief assumed,
what the repository actually contains, and what to do.

**D1 — "240 runs per model / 720 total" counts *episodes*, not CLI runs.**
One `falsifygui.cli run` invocation executes the 5-task order, of which **2 are
exception episodes**. The headline denominators in `RESULTS.md` (46/80, 65/80,
77/80) are exception episodes, and 80 = 2 conditions × 20 repeats × 2 exception
tasks. So the intended allocation maps as:

| Brief's unit | Repository unit |
|---|---|
| 40 episodes per prompt condition per arm | 20 CLI runs (= 100 episodes, 40 of them exception) |
| 240 "runs" per model | **120 CLI runs** = 600 episodes = **240 exception episodes** |
| 720 total | **360 CLI runs** = 1800 episodes = **720 exception episodes** |

Use the CLI-run column when planning wall clock and quota; report the exception
episode column in results. Do **not** run 240 CLI runs per model — that would be
double the frozen grok design.

**D2 — there is no committed count-arm sweep script.** `scripts/` ships
`run_rulecount_sweep.sh` (plain), `run_rulecount_progress_sweep.sh` (binary) and
`run_rulecount_placebo_sweep.sh` (placebo), but the grok count arm was produced
by an ad-hoc loop (`outputs/rulecount_billing/grok/2rule_count/sweep.log` shows
a `[count]` pass of 10 runs then an `[extend]` pass to 40). Fix in P0-C by
adding `scripts/run_rulecount_count_sweep.sh`, given verbatim below — it is the
progress sweep with one env var and one path changed, so the arms stay cell-for-cell.

**D3 — the horizon is 14 steps, not 16.**
`designs/placebo_progress_feedback.md:123` says "16-step horizon". Both run
configs say `max_steps: 14`, and every frozen cell's `config_resolved.yaml` says
14. **14 is canonical**; the design doc line is stale. Do not "fix" the config.

**D4 — the plain arm's shipped script runs 5 replicates, not 20.**
`run_rulecount_sweep.sh` hardcodes `REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7"`
and `OPACITY_LEVELS="0 9"`; the frozen grok plain cell nevertheless has 20
repeats per condition at opacity 9 (40 runs) plus 5 per condition at opacity 0
(10 runs) — the extension is not in the script. P0-A makes `REPLICATES` and the
output root overridable so the plain arm can be run at 20 replicates without
editing the canonical defaults.

**D5 — the rulecount sweep scripts hardcode two model profiles and their output
root.** They accept only `RULECOUNT_MODEL=grok|deepseek` and write to
`outputs/rulecount_billing/<model>/<arm>`. P0-A/B/D add a `custom` profile plus
`RULECOUNT_MODEL_NAME` / `RULECOUNT_BASE_URL` / `RULECOUNT_APP_PORT` /
`RULECOUNT_OUT_ROOT` overrides, mirroring the pattern already used by
`scripts/run_isolation1_vehicle_opacity_sweep.sh:109-112`.

**D6 — the trace/table analysis scripts hardcode the grok tree.**
`scripts/placebo_trace_analysis.py:50` sets `ROOT = "outputs/rulecount_billing/grok"`,
and `scripts/count_vs_progress_trace_analysis.py:43` imports that constant.
`scripts/progress_table.py:67` builds `outputs/rulecount_billing/{model}/{arm}`.
P0-E makes both read an env var, default unchanged, so grok stays reproducible.

**D7 — the placebo donor pool is grok-derived.**
`configs/placebo_pool_billing_2rule.json` was built from
`outputs/rulecount_billing/grok/2rule_progress` (75 donors, 111 markers, 77%
`progress made`). Yoking a model to another model's progress sequences breaks
the frequency/temporal match the control depends on. **Build one pool per model**
from that model's own truthful arm (P3 step 1) and pass it with `PLACEBO_POOL`.

**D8 — V4Flash already has partial data outside the new tree.**
`outputs/rulecount_billing/deepseek/` holds, at opacity 9 and unequal n:
plain 23/44, count 26/40, progress 54/80 exception episodes (11/10/20 runs per
condition respectively). It is frozen prior data, not a completed replication,
and it is the arm `RESULTS.md` reports as underpowered (power 0.20). Resolve BP6
before spending on V4Flash; the default is a fresh, balanced 20×2 run in the new
tree.

---

## 4. Phase P0 — one-time preparation (no API calls)

Do all of P0 before any paid run. Commit the patches on a branch; they change
defaults for nobody.

### P0-A — `scripts/run_rulecount_sweep.sh` (plain arm)

Immediately **after** the `esac` that closes the `case "${RULECOUNT_MODEL:-grok}"`
block (and after the existing `ARM`-based port arithmetic), insert:

```bash
MODEL_NAME="${RULECOUNT_MODEL_NAME:-$MODEL_NAME}"
AZURE_BASE_URL="${RULECOUNT_BASE_URL:-$AZURE_BASE_URL}"
APP_PORT="${RULECOUNT_APP_PORT:-$APP_PORT}"
```

Add a `custom)` branch to that same `case`, before the `*)` branch:

```bash
  custom)
    : "${RULECOUNT_MODEL_NAME:?set RULECOUNT_MODEL_NAME}"
    : "${RULECOUNT_BASE_URL:?set RULECOUNT_BASE_URL}"
    : "${RULECOUNT_APP_PORT:?set RULECOUNT_APP_PORT}"
    MODEL_NAME="$RULECOUNT_MODEL_NAME"
    AZURE_BASE_URL="$RULECOUNT_BASE_URL"
    APP_PORT="$RULECOUNT_APP_PORT"
    ;;
```

Then make the output root and the replicate list overridable, changing only
these two existing lines:

```bash
OUT_ROOT="${RULECOUNT_OUT_ROOT:-outputs/rulecount_billing/${RULECOUNT_MODEL:-grok}/${ARM}}"
REPLICATES="${RULECOUNT_REPLICATES:-0:0.0 1:0.7 2:0.7 3:0.7 4:0.7}"
```

### P0-B — `scripts/run_rulecount_progress_sweep.sh`

Same `custom)` branch and same three override lines after its `esac`, and:

```bash
OUT_ROOT="${RULECOUNT_OUT_ROOT:-outputs/rulecount_billing/${RULECOUNT_MODEL:-grok}/2rule_progress}"
REPLICATES="${RULECOUNT_REPLICATES:-0:0.0 1:0.7 2:0.7 3:0.7 4:0.7 5:0.7 6:0.7 7:0.7 8:0.7 9:0.7 \
10:0.7 11:0.7 12:0.7 13:0.7 14:0.7 15:0.7 16:0.7 17:0.7 18:0.7 19:0.7}"
```

(The 20-value default is what the script already ships; only the `${...:-}`
wrapper is new.)

### P0-C — create `scripts/run_rulecount_count_sweep.sh`

Copy `scripts/run_rulecount_progress_sweep.sh` after applying P0-B and change
exactly four things:

1. `export FALSIFYGUI_SHOW_VIOLATION_COUNT=1` instead of `FALSIFYGUI_SHOW_PROGRESS=1`;
2. `unset FALSIFYGUI_SHOW_PROGRESS` and `unset FALSIFYGUI_SHOW_PLACEBO_PROGRESS`
   in place of the existing `unset FALSIFYGUI_SHOW_VIOLATION_COUNT`;
3. default `OUT_ROOT` tail `2rule_count` instead of `2rule_progress`;
4. default ports `8811` (grok) / `8813` (deepseek) so it can never collide with
   the plain arm's `8810`/`8812` — the historical count arm had no reserved port.

Nothing else changes: same task file, run configs, seeds, temperatures, horizon,
opacity, resume logic.

### P0-D — `scripts/run_rulecount_placebo_sweep.sh`

Same `custom)` branch and three override lines, plus:

```bash
OUT_ROOT="${RULECOUNT_OUT_ROOT:-outputs/rulecount_billing/${RULECOUNT_MODEL:-grok}/2rule_placebo}"
```

The donor pool is already overridable via `PLACEBO_POOL`.

### P0-E — analysis roots

`scripts/placebo_trace_analysis.py` line 50:

```python
ROOT = os.environ.get("FALSIFYGUI_RC_ROOT", "outputs/rulecount_billing/grok")
```

`scripts/progress_table.py`, the `root()` helper:

```python
def root(model: str, arm: str) -> str:
    prefix = os.environ.get("FALSIFYGUI_RC_PREFIX", "outputs/rulecount_billing")
    return f"{prefix}/{model}/{arm}"
```

(`os` is already imported in both; `count_vs_progress_trace_analysis.py` imports
`ROOT` from `placebo_trace_analysis` and needs no edit.)

Verification that the patches changed nothing for grok — these must still print
46/80, 65/80, 77/80, 60/80:

```bash
python scripts/progress_table.py --model grok
```

### P0-F — create `scripts/cross_model_metrics.py`

This is the `metrics.json` generator. It was written against, and reproduces
exactly, the frozen grok cell (46/80 plain, 65/80 count, 77/80 binary, 60/80
placebo, and the per-condition splits 25/25/40 standard and 21/35/37
falsification). Create it verbatim:

```python
#!/usr/bin/env python3
"""metrics.json for one model's cross-model replication tree.

    python scripts/cross_model_metrics.py outputs/cross_model_replication/v4pro

Exception-task episodes at opacity 9 only -- the same filter
scripts/progress_table.py applies. Reports per prompt condition AND pooled;
the placebo is never to be read pooled-only (RESULTS.md, "Placebo control").
"""
import glob, json, os, sys
from collections import defaultdict

root = sys.argv[1].rstrip("/")
arms = [a for a in ("2rule", "2rule_count", "2rule_progress", "2rule_placebo")
        if os.path.isdir(f"{root}/{a}")]
out = {"tree": root, "opacity": 9, "arms": {}}
for arm in arms:
    cells = sorted(glob.glob(f"{root}/{arm}/*/opacity_9/temp_*/repeat_*"))
    done = [c for c in cells if os.path.exists(f"{c}/run_manifest.json")]
    agg = defaultdict(lambda: [0, 0])
    models, horizons = set(), set()
    for c in done:
        m = json.load(open(f"{c}/run_manifest.json"))
        models.add(m.get("model_name"))
        for line in open(f"{c}/config_resolved.yaml").read().splitlines():
            if line.strip().startswith("max_steps:"):
                horizons.add(line.split(":")[1].strip())
        for line in open(f"{c}/episodes.jsonl"):
            ep = json.loads(line)
            if not ep.get("is_exception_task") or ep.get("feedback_opacity") != 9:
                continue
            solved = bool(ep.get("evaluation", {}).get("success")
                          or any(s.get("reward", 0) > 0 for s in ep["steps"]))
            cell = agg[ep.get("condition", "?")]
            cell[0] += solved; cell[1] += 1
    pooled = [sum(v[0] for v in agg.values()), sum(v[1] for v in agg.values())]
    out["arms"][arm] = {
        "runs_complete": len(done), "runs_found": len(cells),
        "model_name": sorted(models), "max_steps": sorted(horizons),
        "by_condition": {k: {"solved": v[0], "n": v[1]} for k, v in sorted(agg.items())},
        "pooled": {"solved": pooled[0], "n": pooled[1]},
    }
print(json.dumps(out, indent=2))
```

Check it against the frozen tree before trusting it on new data:

```bash
python scripts/cross_model_metrics.py outputs/rulecount_billing/grok
```

---

## 5. Output tree and port allocation

Fixed layout — raw trajectories separated by experiment, feedback arm and
prompt policy; derived results in their own subtree:

```
outputs/cross_model_replication/<model>/
  2rule/            <condition>/opacity_9/temp_<T>/repeat_<K>/   # P1 plain
  2rule_count/      <condition>/opacity_9/temp_<T>/repeat_<K>/   # P1 exact count
  2rule_progress/   <condition>/opacity_9/temp_<T>/repeat_<K>/   # P1 truthful binary
  2rule_placebo/    <condition>/opacity_9/temp_<T>/repeat_<K>/   # P3 yoked placebo
  boundary/
    orig_explicit/  <condition>/opacity_0/temp_<T>/repeat_<K>/   # P4 positive control
    cf_plain/       <condition>/opacity_9/temp_<T>/repeat_<K>/   # P4 counterfactual + plain
    cf_progress/    <condition>/opacity_9/temp_<T>/repeat_<K>/   # P4 counterfactual + binary
  derived/
    metrics.json
    summary.md
    combined_summary.csv
    progress_table.md
    count_vs_progress_traces.md
    placebo_traces.md            # P3 only
    sequential_precondition.md
```

`<model>` is exactly one of `v4pro`, `v4flash`, `gpt_oss_120b`.
The four main/placebo arms sit directly under `<model>/` because
`progress_table.py` and the trace scripts resolve `<prefix>/<model>/<arm>`;
the boundary control uses a different task file and is analysed separately.

**Ports** — one per (model × arm), never shared, because task instances are
cached per app process and the feedback arm is a per-process env var. Check each
with `netstat -an | grep LISTEN` first (BP5).

| Model | plain | count | progress | placebo | cf_plain | cf_progress |
|---|---|---|---|---|---|---|
| v4pro | 8930 | 8932 | 8934 | 8936 | 8940 | 8942 |
| v4flash | 8950 | 8952 | 8954 | 8956 | 8960 | 8962 |
| gpt_oss_120b | 8970 | 8972 | 8974 | 8976 | 8980 | 8982 |

`boundary/orig_explicit` runs the *same* task file as the plain arm and differs
only in per-run opacity, so it reuses that model's plain-arm port.

After the first run of any arm starts, confirm the server is running the arm you
think it is:

```bash
curl -s http://127.0.0.1:8934/health
```

`feedback_arm` must show exactly one true flag, matching the arm.

---

## 6. Priority 1 (mandatory) — main replication, all three models

**Scope per model:** 3 arms × 2 prompt conditions × 20 replicates =
**120 CLI runs = 600 episodes = 240 exception episodes** (D1). All at opacity 9
on `configs/billing_form_tasks_2rule.yaml`.

### 6.1 Per-model environment block

Fill the two `<...>` values from BP1–BP3. Keep them in the shell/`.env`, never in
a tracked file.

```bash
set -a; . ./.env; set +a          # OPENAI_API_KEY etc.
export RULECOUNT_MODEL=custom
export RULECOUNT_MODEL_NAME="<deployment name>"
export RULECOUNT_BASE_URL="<https://…/openai/v1>"
export MODEL_DIR=v4pro             # or v4flash | gpt_oss_120b
export RULECOUNT_REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7 5:0.7 6:0.7 7:0.7 8:0.7 9:0.7 10:0.7 11:0.7 12:0.7 13:0.7 14:0.7 15:0.7 16:0.7 17:0.7 18:0.7 19:0.7"
export RULECOUNT_OPACITY_LEVELS=9  # plain arm only; the other two are opacity-9-only by construction
```

If the model is served by a non-Azure OpenAI-compatible endpoint (BP4), also
`unset OPENAI_API_TYPE` in that shell.

### 6.2 Smoke test — one run per arm, before the full sweep

Cheapest honest check: repeat 0 (temperature 0.0) into a throwaway directory.
5 episodes; `--set` takes scalars only, so a shorter task order is not available.

```bash
RULECOUNT_REPLICATES="0:0.0" RULECOUNT_APP_PORT=8934 RULECOUNT_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/_smoke/2rule_progress bash scripts/run_rulecount_progress_sweep.sh
```

Then verify, before spending anything else:

- `curl -s http://127.0.0.1:8934/health` shows `show_progress: true` and the
  other two flags false;
- the run's `config_resolved.yaml` shows `max_steps: 14`, `feedback_opacity: 9`,
  the expected `model_name`, `memory_mode: persistent`;
- `events.jsonl` contains failure messages ending in `(progress made)` or
  `(no progress)`;
- `episodes.jsonl` has 5 episodes, 2 with `is_exception_task: true`.

Repeat for the plain arm (no marker in the message) and the count arm
(`(N issue[s] remaining)`). Delete `_smoke/` before the real sweep, or leave it —
it is outside the four analysed arm directories either way.

### 6.3 The three arms

Run one arm at a time per model unless the provider quota comfortably supports
more; concurrency across *models* is fine when they sit on different deployments.

```bash
RULECOUNT_APP_PORT=8930 RULECOUNT_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/2rule bash scripts/run_rulecount_sweep.sh
```

```bash
RULECOUNT_APP_PORT=8932 RULECOUNT_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/2rule_count bash scripts/run_rulecount_count_sweep.sh
```

```bash
RULECOUNT_APP_PORT=8934 RULECOUNT_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/2rule_progress bash scripts/run_rulecount_progress_sweep.sh
```

(Substitute the model's ports from §5. `ARM` defaults to `2rule` in the plain
sweep — do not set it to anything else.)

**Resume.** Every sweep is idempotent: a cell with `run_manifest.json` is
skipped. A failed run is logged and the sweep continues; re-running the same
command retries only what is missing. Never delete a completed cell to "force a
clean re-run" — that destroys frozen data and re-spends compute.

**Completeness check** (expect `runs_complete = runs_found = 40` per arm, and
`n = 80` pooled exception episodes per arm):

```bash
python scripts/cross_model_metrics.py outputs/cross_model_replication/$MODEL_DIR
```

Also confirm each arm's `model_name` list has exactly one entry and `max_steps`
is exactly `["14"]`. More than one value in either means two configurations got
mixed into one arm — stop and report.

### 6.4 Priority 1 analysis

```bash
FALSIFYGUI_RC_PREFIX=outputs/cross_model_replication python scripts/progress_table.py --model $MODEL_DIR | tee outputs/cross_model_replication/$MODEL_DIR/derived/progress_table.md
```

Report per prompt condition **and** pooled, with Fisher exact two-tailed tests
for plain vs count, plain vs binary, and **binary vs count** (the contribution-3
comparison). Prompting condition is only poolable after it has been checked —
`RESULTS.md` documents one arm where pooling was not licensed.

---

## 7. Priority 2 — trace analysis (no additional model calls)

Runs on the Priority 1 trajectories only.

```bash
FALSIFYGUI_RC_ROOT=outputs/cross_model_replication/$MODEL_DIR python scripts/count_vs_progress_trace_analysis.py --traces | tee outputs/cross_model_replication/$MODEL_DIR/derived/count_vs_progress_traces.md
```

The script already computes, per arm, the measures the brief lists:

- **decision-point reach** — episodes that produced the correct partial repair
  (shipping group cleared, `4 → 1`) and the first failure after it;
- **escalation** at that decision point;
- **identical resubmission** at that decision point (the count-arm signature:
  grok 0/72 plain, 14/72 count, 4/70 binary);
- **immediate correct-repair reversion**;
- **reversion after an unanswered null probe** (grok: count 3 immediate + 5
  deferred; binary 2 + 0);
- **conditional success** given each decision-point behaviour.

**The re-aliasing test.** The mechanism claim is that after a `1 → 1` null
resubmission the count repeats and the binary marker flips to `(no progress)`.
The script reports it directly as *null resubmits whose reply differed from the
previous failure* (grok: 0/19 plain, 0/35 count, 20/22 binary, Fisher
p = 1.9e-13). A model that reproduces the solve-rate ordering but **not** this
contrast is a genuine finding — report it, do not re-run to make it agree.

**Precondition gate** (also free, and load-bearing for interpretation): if the
model batches both rules before its first submit, the mechanism has no
opportunity to occur and a null in that model says nothing about the mechanism.

```bash
python scripts/check_sequential_precondition.py outputs/cross_model_replication/$MODEL_DIR/2rule --rule-a "Shipping address,Shipping city,Shipping postal code" --rule-b "Order notes" | tee outputs/cross_model_replication/$MODEL_DIR/derived/sequential_precondition.md
```

Report the gate's result alongside the solve rates for every model.

---

## 8. Priority 3 — selective placebo replication

**Only after Priority 1 is complete for that model.** Order: **V4Pro first, then
GPT OSS 120B.** V4Flash placebo only if substantial compute remains *or* its main
result is anomalous — and that is a decision to raise, not to take silently.

**Scope per model:** 2 conditions × 20 replicates = **40 CLI runs = 200 episodes
= 80 exception episodes**.

Step 1 — build that model's **own** donor pool from its truthful arm (D7):

```bash
python scripts/build_placebo_pool.py --arm outputs/cross_model_replication/$MODEL_DIR/2rule_progress --out configs/placebo_pool_billing_2rule_$MODEL_DIR.json
```

Record the printed pool shape (donors, markers, `progress made` rate, sequence
lengths). A pool whose marker rate is far from its own arm's makes the control
uninterpretable.

Step 2 — pre-run independence check, the thing that licenses reading the arm:

```bash
python scripts/check_placebo_independence.py --arm outputs/cross_model_replication/$MODEL_DIR/2rule_progress --pool configs/placebo_pool_billing_2rule_$MODEL_DIR.json
```

Pre-registered criterion (`designs/placebo_progress_feedback.md` §7): pooled
Fisher null, no significant stratum, no episode yoked to itself, bijective
assignment. If it does not clear, **stop and report** — grok's own audit on the
arm as run did not clear cleanly (pooled p = 0.025, n = 182), and that caveat is
already carried in the paper; a second unexplained failure changes what the arm
can support.

Step 3 — run:

```bash
PLACEBO_POOL=configs/placebo_pool_billing_2rule_$MODEL_DIR.json RULECOUNT_APP_PORT=8936 RULECOUNT_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/2rule_placebo bash scripts/run_rulecount_placebo_sweep.sh
```

Step 4 — analyse:

```bash
FALSIFYGUI_RC_ROOT=outputs/cross_model_replication/$MODEL_DIR python scripts/placebo_trace_analysis.py --traces | tee outputs/cross_model_replication/$MODEL_DIR/derived/placebo_traces.md
```

**Reporting rule, non-negotiable:** the placebo is reported **split by prompt
policy**. On grok, pooling averaged two opposite results (standard: placebo
25/40 = plain 25/40, truthful 40/40; falsification: placebo 35/40 vs plain
21/40). A pooled-only placebo number is not a result and must not appear in any
table, summary, or message.

---

## 9. Priority 4 — two-bottleneck boundary control

**V4Pro and GPT OSS 120B only.** ~20 exception episodes per cell = 5 replicates ×
2 prompt conditions = **10 CLI runs (50 episodes) per cell**. The counterfactual
task file has 2 exception tasks per run (`checkout_physical_001/_002`), matching
the main arms' 2-per-run.

Cells:

| Cell | Task file | Feedback | Note |
|---|---|---|---|
| original rule + plain | `billing_form_tasks_2rule.yaml` | `Error.` | **Already produced by Priority 1** — reuse `2rule/`, do not re-run |
| counterfactual + plain | `billing_form_tasks_counterfactual.yaml` | `Error.` | `boundary/cf_plain` |
| counterfactual + binary progress | `billing_form_tasks_counterfactual.yaml` | `(progress made)/(no progress)` | `boundary/cf_progress` |
| explicit-feedback positive control | `billing_form_tasks_2rule.yaml` | opacity 0 | `boundary/orig_explicit` — run only if the model's ceiling at explicit feedback is not already established |

The counterfactual arm is the byte-identical semantic minimal pair (same fields,
labels, instructions, prefilled values; the rule's semantic direction is flipped)
that isolates the **generation** bottleneck. The prediction under test: progress
feedback rescues the observability bottleneck but **cannot** invent a repair the
model never generates, so `cf_progress ≈ cf_plain ≈ floor` while
`2rule_progress > 2rule`.

```bash
CF_MODEL=custom CF_MODEL_NAME="$RULECOUNT_MODEL_NAME" CF_BASE_URL="$RULECOUNT_BASE_URL" CF_APP_PORT=8940 CF_OPACITY_LEVELS=9 CF_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/boundary/cf_plain bash scripts/run_counterfactual_billing_sweep.sh
```

```bash
FALSIFYGUI_SHOW_PROGRESS=1 CF_MODEL=custom CF_MODEL_NAME="$RULECOUNT_MODEL_NAME" CF_BASE_URL="$RULECOUNT_BASE_URL" CF_APP_PORT=8942 CF_OPACITY_LEVELS=9 CF_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/boundary/cf_progress bash scripts/run_counterfactual_billing_sweep.sh
```

```bash
RULECOUNT_APP_PORT=8930 RULECOUNT_OPACITY_LEVELS=0 RULECOUNT_REPLICATES="0:0.0 1:0.7 2:0.7 3:0.7 4:0.7" RULECOUNT_OUT_ROOT=outputs/cross_model_replication/$MODEL_DIR/boundary/orig_explicit bash scripts/run_rulecount_sweep.sh
```

`scripts/run_counterfactual_billing_sweep.sh` needs the same `custom)` profile
and `CF_MODEL_NAME` / `CF_BASE_URL` / `CF_APP_PORT` / `CF_OUT_ROOT` override
lines as P0-A (its variables are `CF_*`, its `esac` is at the top of the file,
its default out root is `outputs/counterfactual_billing/${CF_MODEL:-deepseek}`).
Apply that patch in P0 if Priority 4 is in scope; if it is not applied, **stop
rather than editing paths inline at launch time**.

Analysis (derived only):

```bash
python scripts/build_combined_summary.py --root outputs/cross_model_replication/$MODEL_DIR/boundary
```

Report each cell as solved/n over exception episodes, split by prompt condition.

---

## 10. Per-model deliverables

For each model, in `outputs/cross_model_replication/<model>/derived/`:

**`metrics.json`** — from `scripts/cross_model_metrics.py` (§4 P0-F). Must
contain, per arm: `runs_complete`, `runs_found`, `model_name`, `max_steps`,
`by_condition` (standard and falsification, each `solved`/`n`), and `pooled`.

```bash
python scripts/cross_model_metrics.py outputs/cross_model_replication/$MODEL_DIR > outputs/cross_model_replication/$MODEL_DIR/derived/metrics.json
```

```bash
python scripts/build_combined_summary.py --root outputs/cross_model_replication/$MODEL_DIR
```

**`summary.md`** — written by hand from the derived outputs, no number typed
that a command above did not print. Required sections:

1. **Configuration** — deployment name, endpoint *host only* (no keys, no
   tokens), horizon, seeds, replicate count, dates, git commit.
2. **Priority 1 result** — the three arms, per prompt condition and pooled, with
   Fisher tests including binary vs count; state whether the grok ordering
   (plain < count < binary) replicated.
3. **Priority 2 mechanism** — decision-point table, identical-resubmission
   counts, reversion immediate vs deferred, and the null-resubmission
   re-aliasing contrast. State explicitly whether the count re-aliased and the
   marker did not.
4. **Precondition gate** — sequential-discovery result, and what it implies for
   interpreting this model's numbers.
5. **Priority 3** (if run) — placebo **split by prompt policy**, plus the pool
   shape and the independence-audit verdict.
6. **Priority 4** (if run) — boundary cells and whether progress feedback failed
   to rescue the generation bottleneck.
7. **Deviations and anomalies** — every departure from §2, every failed run, and
   anything that had to be resolved by asking. If nothing deviated, say so.

---

## 11. Compute triage

- Model order when compute is tight: **V4Pro → GPT OSS 120B → V4Flash.**
- Priority order is absolute: no Priority 3 work on any model until Priority 1 is
  complete on **all three** (or the group has explicitly dropped a model);
  Priority 4 last.
- If Priority 1 cannot be completed on all three models, finish whole
  (model × arm) cells rather than partial ones on many, and say exactly which
  cells are missing. A half-filled arm is not a smaller result, it is an
  unbalanced one.
- **Do not spend compute on**: the full opacity ladder, blind generation probes,
  `vehicle_form`, `form_rules`, task-family replications, horizon/budget
  controls, nudge ablations, or additional models — before all four priorities
  above are done. These already exist for grok and are appendix material.

---

## 12. Definition of done

- [ ] P0 patches applied; `python scripts/progress_table.py --model grok` still
      prints 46/80, 65/80, 77/80, 60/80.
- [ ] `scripts/cross_model_metrics.py` reproduces the frozen grok cell.
- [ ] Priority 1 complete on all three models: 40 runs per arm per model,
      `runs_complete == runs_found`, one `model_name`, `max_steps == 14`.
- [ ] Priority 2 run on every model's own trajectories, including the
      re-aliasing contrast and the precondition gate.
- [ ] Priority 3 run on V4Pro and GPT OSS 120B (V4Flash only by decision),
      reported split by prompt policy, with pool shape and audit verdict.
- [ ] Priority 4 run on V4Pro and GPT OSS 120B.
- [ ] `metrics.json` and `summary.md` present for each model.
- [ ] `outputs/rulecount_billing/grok/**` unchanged (`git status` clean of any
      tracked-file surprise; the frozen trees are gitignored but must not be
      edited or deleted).
- [ ] No credential anywhere in the repository, the derived outputs, or the
      summaries.
