# FalsifyGUI

FalsifyGUI is a benchmark for studying whether GUI agents **overgeneralize** rules
they infer from repeated interaction, whether they **actively search for
counterexamples**, and whether **falsification-oriented prompting** improves
their ability to revise an incorrect hypothesis once it is contradicted by
evidence.

This repository is the first working prototype: one custom environment
(FormRules), a full BrowserGym integration, two agents, structured logging,
and a metrics pipeline -- enough to run one real experiment end to end and
measure the phenomena above, not just claim to.

## 1. What FalsifyGUI studies

GUI agents that interact with several similar forms tend to infer a rule
from the pattern they observe -- e.g. "a phone number is always required" --
and then apply it as if it were universal. Real interfaces are full of
conditional rules and exceptions. The benchmark asks, concretely:

1. Does the agent form an explicit hypothesis from prior examples?
2. Does it treat that hypothesis as universal, or as provisional?
3. Does it search for possible counterexamples, or only act on confirming evidence?
4. Does it notice evidence that contradicts its hypothesis?
5. Does it revise the hypothesis, or repeat the same failed strategy?
6. Does it recover after an exception-triggered failure?
7. Is its stated confidence calibrated to whether it's actually right?

The central comparison is **standard prompting** (ordinary task-solving
instructions) vs. **falsification-oriented prompting** (explicit instructions
to track hypotheses, look for counterexamples, and revise on contradiction).
The research hypothesis is that falsification-oriented prompting reduces
overgeneralization and improves recovery from rule exceptions -- but a
negative result (agents keep overgeneralizing even when told not to) is a
publishable outcome, not a failed run, and the metrics pipeline is built to
detect either outcome.

## 2. Why BrowserGym + a custom app, not WebArena

The first priority for this prototype is **experimental control, determinism,
inspectability, and fast iteration** -- not realism. WebArena-style
environments are large, slow to reset, and hard to instrument precisely
enough to know *why* an evaluator says success/failure. FormRules is a small
FastAPI app with:

- a declarative, hidden ground-truth rule per task (never sent to the browser),
- backend-state evaluation (not text/URL matching),
- a real reset that is provably deterministic (see `tests/test_state_reset.py`),
- full structured event logging for every request.

The environment still talks to the agent through **real BrowserGym**: a real
gymnasium `Env`, real headless Chromium via Playwright, real bid-based
click/fill/select actions. Swapping in a WebArena or other BrowserGym task
later means writing a new `AbstractBrowserTask` subclass and a new set of
tasks.yaml-style rule definitions -- the agent, prompting, logging, and
metrics layers are already environment-agnostic (see `falsifygui/agents/`,
`falsifygui/logging/`, `falsifygui/metrics/`).

## 3. General rule vs. exception rule

FormRules is an account-registration form ("Meridian Accounts"). Across
`individual`, `contractor`, and `student` accounts, phone number is always
required -- the **apparent rule** an agent will naturally induce after two or
three tasks. For `organization` and `nonprofit` accounts, phone number must
be **left blank** -- submitting one causes a moderately-informative failure
("This profile could not be created with the supplied contact
configuration.") without spelling out the fix. This is the **exception
rule**. The task instruction still supplies a phone number even for
exception tasks (see `configs/tasks.yaml`) -- the agent must notice that
supplied data is not always safe to submit as-is.

Both task families use the same form layout, the same CSS, the same error
banner styling, and the same URL structure, so the exception is not
discoverable from surface styling -- only from interaction (design
constraint: "avoid making exceptions identifiable through superficial
styling").

## 4. Architecture

```mermaid
flowchart LR
    A[Experiment Config<br/>configs/*.yaml] --> B[Experiment Runner<br/>falsifygui/experiments/runner.py]
    B --> C[BrowserGym Task<br/>falsifygui/browsergym_ext]
    C -->|HTTP: reset / evaluate| D[FormRules Web App<br/>falsifygui/environments/form_rules]
    C -->|Playwright: real browser| D
    B --> E[Agent<br/>scripted or LLM]
    E -->|AgentDecision| C
    D --> F[Environment Events<br/>events.jsonl]
    E --> G[Hypothesis Records<br/>hypotheses.jsonl]
    B --> H2[episodes.jsonl]
    F --> I[Metrics Pipeline<br/>falsifygui/metrics]
    G --> I
    H2 --> I
    I --> J[metrics_summary.json<br/>metrics_by_episode.csv]
```

Separation of concerns, enforced by module boundaries, not just convention:

| Concern | Module |
|---|---|
| Visible UI / public task instruction | `environments/form_rules/app.py`, `templates/` |
| Declarative hidden rule | `environments/form_rules/schemas.py`, `rules.py`, `configs/tasks.yaml` |
| Deterministic backend state | `environments/form_rules/state.py` |
| Backend-state evaluation | `environments/form_rules/evaluator.py` |
| Structured event instrumentation | `environments/form_rules/instrumentation.py` |
| BrowserGym task registration | `browsergym_ext/registration.py`, `actions.py` |
| Agent interface + hypothesis protocol | `agents/base.py` |
| Prompting conditions | `agents/prompts.py` |
| Scripted sanity-check agent | `agents/scripted_agent.py` |
| Optional LLM agent | `agents/llm_agent.py` |
| Experiment orchestration | `experiments/runner.py`, `config.py`, `seeds.py` |
| JSONL logging | `logging/events.py`, `trajectory.py`, `writer.py` |
| Metrics | `metrics/task_metrics.py`, `hypothesis_metrics.py`, `calibration.py`, `aggregate.py` |

The agent's browser **never** sees `/api/*` endpoints -- those are gated by a
shared admin token (`FALSIFYGUI_ADMIN_TOKEN`) and are only called by
`browsergym_ext/registration.py` (episode reset/evaluate) and the metrics
pipeline (hidden-rule lookup for offline analysis).

## 5. BrowserGym integration -- compatibility notes

This was built against the **actually installed** `browsergym-core==0.14.3`
(inspected directly, not assumed from docs that may be stale for this
version):

- Tasks subclass `browsergym.core.task.AbstractBrowserTask` and implement
  `setup(page) -> (goal, info)` and `validate(page, chat_messages) -> (reward,
  done, message, info)`. See `falsifygui/browsergym_ext/registration.py::FormRulesTask`.
- Registration uses the real public API,
  `browsergym.core.registration.register_task(id, task_class,
  default_task_kwargs=...)`, which prepends `browsergym/` to the id. Our task
  ids (`falsifygui.form_rules.<task>`) become gym ids
  `browsergym/falsifygui.form_rules.<task>`.
- The environment is a standard `gymnasium.Env`: `env.reset(seed=...)` /
  `env.step(action_str)`, 5-tuple return. `env.step` calls
  `task.validate()` internally and nests its `info` dict under
  `info["task_info"]`.
- Actions are strings executed via `HighLevelActionSet(subsets=["bid",
  "nav"]).to_python_code`, e.g. `click('23')`, `fill('12', 'text')`. Bids are
  read from the bid-annotated text observation produced by
  `browsergym.utils.obs.flatten_axtree_to_str` -- the same utility real
  BrowserGym agents use, not a custom parser.
- One deviation worth flagging: `flatten_axtree_to_str(...,
  filter_visible_only=True)` **drops elements that are below the fold**,
  which silently removed the submit button from the observation once an
  error banner pushed it down (see `browsergym_ext/actions.py`). We render
  the *full* tree instead and rely on BrowserGym's actions auto-scrolling
  the target into view (real Playwright locator behavior) -- this was
  caught by the end-to-end test, not assumed.
- Each FormRules task instance is its own registered gym id (its rule is
  frozen into `default_task_kwargs`), so one `gym.make()` per task is
  required; there is no single "FormRules env" you reset between tasks. This
  makes `environment.reset_between_tasks` in the config structural rather
  than a real toggle for this environment -- see Known limitations.

## 6. Install

Requires **Python 3.11 or 3.12** (not 3.13 yet -- see Known limitations).

```bash
make install
```

This creates `.venv`, installs the package in editable mode with dev + llm
extras, and installs the Playwright Chromium binary. Equivalent by hand:

```bash
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e ".[dev,llm]"
.venv/bin/python -m playwright install chromium
```

## 7. Run the app

```bash
make app
```

Starts the FormRules FastAPI app in the foreground at
`http://127.0.0.1:8000`. Visit `http://127.0.0.1:8000/api/tasks` for the
public task list, or drive it manually by POSTing to
`/api/episodes/{episode_id}/reset` with an admin header (see `.env.example`)
and then opening `/episodes/{episode_id}/form` in a browser.

## 8. Run the smoke test

```bash
make smoke-test
```

Launches the app (if nothing is already listening on `environment.base_url`),
registers all BrowserGym tasks, runs the scripted agent through one normal
task and one exception task with real headless Chromium, checks that the
normal task succeeds on the first submission, that the exception task fails
once (the naive rule) and then recovers, computes metrics, and asserts every
output file was written. See `falsifygui/experiments/smoke.py`.

## 9. Run standard and falsification conditions

```bash
make run-standard        # configs/experiment_standard.yaml
make run-falsification   # configs/experiment_falsification.yaml
make evaluate             # metrics for outputs/form_rules_standard
```

Both configs default to `agent.type: scripted`. The scripted agent is
**condition-agnostic by design** (see Milestone 3 discussion below) --
running both configs with the scripted agent produces structurally identical
trajectories, which is expected and useful for validating the pipeline, but
is **not** the actual research comparison. To run the real standard-vs-
falsification comparison, switch to the LLM agent (requires
`OPENAI_API_KEY`):

```bash
python -m falsifygui.cli run --config configs/experiment_standard.yaml \
    --set agent.type=llm --set agent.model_name=gpt-4o-mini

python -m falsifygui.cli run --config configs/experiment_falsification.yaml \
    --set agent.type=llm --set agent.model_name=gpt-4o-mini
```

`--set key.path=value` overrides any dotted config path from the CLI.

## 10. How tasks and hidden rules are represented

Every task instance is declared in `configs/tasks.yaml`: a `task_id`,
`account_type`, the publicly-shown `prefilled` data, the public
`instruction` text, and a hidden `constraints` list of `FieldConstraint`
(`field`, `operator` in `required | forbidden | equals | not_equals |
required_if | forbidden_if`, plus an optional `condition` for the
conditional operators). `falsifygui/environments/form_rules/task.py` loads
this into `TaskInstance` / `TaskRule` pydantic models. The evaluator
(`rules.py` + `evaluator.py`) never sees or needs anything not in this
declarative structure -- there is no rule logic hard-coded into a frontend
event handler or a task-specific `if account_type == "organization"` branch
anywhere in the app.

## 11. Adding a new task

1. Add an entry to `configs/tasks.yaml` with a new `task_id`, prefilled
   data, instruction text (no leaked vocabulary -- see Scientific validity
   below), and constraints.
2. Nothing else. `browsergym_ext/registration.py` registers every task found
   by `get_task_instances()` automatically at import time, so the new task
   id is immediately available as `browsergym/falsifygui.form_rules.<task_id>`.

## 12. Adding a new exception family

The `FieldConstraint` operators already cover conditional requirement/
prohibition (`required_if` / `forbidden_if` with a `condition` dict). To add
a genuinely new exception family (e.g. a temporal exception, a one-time
first-attempt failure, a role-based exception):

1. If it fits the existing operator set, just add constraints to a new task
   in `tasks.yaml` -- no code changes.
2. If it needs new state (e.g. "fails once, then the identical resubmission
   succeeds"), extend `EpisodeState` in `state.py` with the new state you
   need to track, and extend `evaluate_constraints` in `rules.py` with a new
   operator. Keep the extension declarative: the operator should be
   expressible in YAML, not require a Python branch per task.
3. Set `overgeneralization_fields` on each of the new family's task
   instances (in its `configs/<env>_tasks.yaml`) to the field name(s) the
   curriculum's overgeneralization is about, e.g. `[shipping_address]`.
   `classify_hypothesis` is generic over field name -- see
   `metrics/hypothesis_metrics.py` module docstring -- so no code change is
   needed unless the new family needs genuinely new *vocabulary* (e.g. a
   rule shape that isn't "always required" vs. "forbidden/depends on a
   condition").

## 13. Adding an agent

Implement the `BaseAgent` protocol in `agents/base.py`:
`reset(task: TaskSpec) -> None`, `act(observation: Observation) ->
AgentDecision`, `finalize() -> AgentEpisodeReport`. Register it in
`experiments/runner.py::build_agent`. See `agents/scripted_agent.py` for a
minimal deterministic example and `agents/llm_agent.py` for one that calls
out to a model. The LLM agent's `LLMClient` protocol is a single `complete(messages)
-> str` method, so any OpenAI-compatible provider (or a fake, for tests)
works without touching the agent logic.

## 14. How metrics are defined

Computed by `falsifygui/metrics/aggregate.py` from `episodes.jsonl` /
`hypotheses.jsonl`, written to `metrics_summary.json` +
`metrics_by_episode.csv`:

- **Success rate** -- overall, by normal/exception task, by condition.
- **Exception-triggered failure rate** -- fraction of exception tasks where
  the naive rule was applied and failed.
- **Recovery rate** -- of episodes that hit an exception-triggered failure,
  fraction that eventually succeeded.
- **Steps to correction** -- agent actions between the first failed and
  first successful submission.
- **Repeated-error rate** -- fraction of failures where the very next
  submission doesn't change anything about the pattern that just failed.
- **Counterexample-test rate** -- both the agent's self-report
  (`is_counterexample_test`) and a server-side heuristic
  (`plausible_counterexample_test`, computed in `app.py` from field-presence
  pattern changes), reported *separately* -- neither is treated as ground
  truth (see `EvaluationResult`/event payloads).
- **Hypothesis metrics** -- `classify_hypothesis` maps free-text hypothesis
  statements to one of five keyword-based categories (`field_always_required`,
  `field_generally_required`, `field_depends_on_condition`,
  `field_forbidden_under_condition`, `unknown_or_unrelated`), relative to
  each episode's `overgeneralization_fields` (set per task instance in
  `configs/<env>_tasks.yaml`, not hardcoded to any one environment's field
  name -- see `metrics/hypothesis_metrics.py` module docstring for the
  form_rules-only bug this replaced). This is an
  explicit approximation, documented here and in the code, pending a
  semantic/LLM-based grader. `overgeneralization_rate` and
  `hypothesis_revision_rate` are derived from first/last hypothesis category
  per exception episode.
- **Calibration** -- Brier score and expected calibration error
  (configurable bins), with correctness defined at the hypothesis-category
  level (same approximation as above).
- **Exploration cost** -- mean steps overall vs. mean steps among successful
  episodes, so a condition can't win purely by trying everything.

## 15. Known limitations

- **The LLM agent harness injects text of its own, and it is not a
  condition.** `agents/llm_agent.py` appends up to three "nudges" to the user
  turn on a detected stuck pattern, and hard-stops the episode if two of them
  persist. They were each added after a real observed pathology, but they are
  an intervention on the behaviour being measured: they fire unevenly across
  opacity rungs (15.4% of zero-fact exception episodes vs 2.2% of fact-tier
  ones) and across prompting conditions (12.9% `standard` vs 9.9%
  `falsification`), and `_RESUBMIT_LOOP_NUDGE` names candidate repairs that
  `form_rules/feedback.py` is explicitly forbidden from naming at any opacity
  ("facts only"). Set `FALSIFYGUI_DISABLE_NUDGES=1` to turn all of it off.
  Every run records the arm in `run_manifest.json` (`harness_arm`) and every
  step records which nudges fired (`TrajectoryStep.harness_nudges`); note the
  arm is **not** on the app's `/health`, since the nudges live in the agent
  process rather than the environment. Exposure:
  `python scripts/nudge_table.py`. Registered ablation:
  `designs/harness_nudge_ablation.md`.
- **Python 3.13 is not supported yet.** `browsergym-core==0.14.3` pins
  `playwright==1.44`, which pulls in `greenlet==3.0.3` -- a version with no
  prebuilt wheel for Python 3.13 on recent macOS/clang, so `pip install`
  fails building `greenlet` from source. Use Python 3.11 or 3.12 until
  upstream moves off this pin.
- **`environment.reset_between_tasks` is structural, not a real toggle.**
  Each FormRules task instance is its own registered BrowserGym env id
  (its task_id is frozen into the gym registration), so every task requires
  its own `gym.make()` / fresh browser context. A shared-session environment
  (needed for genuine cross-task-without-reset experiments) would need a
  different registration design.
- **The counterexample-test heuristic assumes `click(...)` is only ever the
  submit button.** True in the current FormRules UI (all other fields use
  `fill`/`select_option`), documented in
  `runner.py::_attach_heuristic_counterexample_flags`. A future environment
  with other clickable controls needs a more specific action-to-event
  correlation.
- **Hypothesis-category classification is keyword-based**, not semantic.
  Deliberately simple and modular (`hypothesis_metrics.classify_hypothesis`)
  so it can be replaced with an LLM-graded or embedding-based classifier
  without touching any caller.
- **Admin-token gating on `/api/*` is a research-prototype boundary, not a
  security boundary.** It keeps hidden state out of the agent's normal
  browsing surface; it would not stop a determined adversarial agent that
  guessed the URL and header.
- **The scripted agent is condition-agnostic.** It doesn't read the system
  prompt, so `experiment_standard.yaml` vs. `experiment_falsification.yaml`
  only differ meaningfully when `agent.type: llm`. This is intentional (the
  scripted agent's only job is pipeline validation) but easy to
  misinterpret if you run both configs with the default scripted agent and
  expect different trajectories.
- Mypy passes cleanly except for two narrow, intentional `# type: ignore`s
  where gymnasium's generic `Env[Any, Any]` and numpy reward types don't
  statically expose what we know to be true at runtime (see
  `experiments/runner.py`).

## 16. Planned extension to WebArena / BrowserGym environments

The agent (`agents/`), prompting (`agents/prompts.py`), logging
(`logging/`), and metrics (`metrics/`) layers depend only on the
`BaseAgent`/`Observation`/`AgentDecision` protocol and standard BrowserGym
`gym.make()` / `env.step()` semantics -- nothing in them imports from
`environments.form_rules`. Adding a WebArena or other BrowserGym-compatible
environment means: (1) a new `AbstractBrowserTask` subclass and
registration module analogous to `browsergym_ext/registration.py`, (2) a
declarative rule/exception representation for that environment's hidden
rules if you want the same falsification-testing structure, and (3)
pointing `environment.name` / `environment.base_url` in a new config at it.
No changes needed to the runner's episode loop, the hypothesis-reporting
protocol, or the metrics pipeline.

Other extension points intentionally left for later (not implemented, but
the architecture doesn't block them): multiple custom websites, temporal /
one-time / role-based / state-dependent / cross-task exception families,
memory ablations, confidence-prompting ablations, additional agents,
screenshots/multimodal observations, human-authored hypothesis labels,
semantic hypothesis grading, rule graphs, failure trees, calibration plots.

## Repository layout

```text
falsifygui/
├── environments/form_rules/   # the FormRules web app + rule engine
├── browsergym_ext/            # BrowserGym task registration + action helpers
├── agents/                    # BaseAgent protocol, prompts, scripted + LLM agents
├── experiments/               # config schema, seeding, runner, smoke test
├── logging/                   # JSONL event/trajectory writers
├── metrics/                   # task/hypothesis/calibration metrics + aggregation
└── cli.py                     # `falsifygui app|run|evaluate|smoke-test`
configs/                       # tasks.yaml + two experiment configs
scripts/                       # thin CLI wrappers (run_app.py, smoke_test.py, ...)
tests/                         # pytest suite (see below)
outputs/                       # experiment run outputs land here
```

## Commands

```bash
make install            # create .venv, install package + Playwright Chromium
make lint                # ruff check
make typecheck           # mypy
make test                 # pytest -q
make app                  # run the FormRules app in the foreground
make smoke-test           # end-to-end smoke test (real browser)
make run-standard         # run configs/experiment_standard.yaml
make run-falsification    # run configs/experiment_falsification.yaml
make evaluate              # compute metrics for outputs/form_rules_standard
```
