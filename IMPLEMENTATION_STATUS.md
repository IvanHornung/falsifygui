# Implementation status

Tracked against the suggested implementation sequence. All milestones below
are implemented and verified (real headless Chromium via BrowserGym, real
FastAPI server, `pytest` suite, `ruff`, `mypy`) -- not stubs or pseudocode.

## Milestone 1: Local application -- DONE
- FormRules FastAPI app (`environments/form_rules/app.py`), declarative
  constraints (`rules.py`, `schemas.py`), deterministic reset (`state.py`),
  backend-state evaluator (`evaluator.py`), structured event instrumentation
  (`instrumentation.py`).
- Verified manually via `TestClient`: reset determinism, exception
  failure -> recovery -> success, event log ordering.

## Milestone 2: BrowserGym task -- DONE
- Inspected the actually-installed `browsergym-core==0.14.3` API before
  writing any registration code (see README "BrowserGym integration").
- `FormRulesTask(AbstractBrowserTask)` + `register_task(...)` for all 5
  tasks (`browsergym_ext/registration.py`).
- Verified against a real headless Chromium instance: `gym.make()`,
  `env.reset()`, bid-based `click`/`fill` actions via
  `HighLevelActionSet`, `env.step()` invoking `task.validate()`.
- Found and fixed a real integration bug during this verification:
  `flatten_axtree_to_str(..., filter_visible_only=True)` dropped the submit
  button once an error banner pushed it below the fold. Switched to the
  unfiltered tree (`browsergym_ext/actions.py`).

## Milestone 3: Scripted agent -- DONE
- Deterministic FSM (`agents/scripted_agent.py`): fill everything -> submit
  -> on failure, clear phone -> resubmit.
- Runs both a normal task (succeeds on first submission) and an exception
  task (fails once, recovers) through the real BrowserGym stack.
- Synthetic-but-schema-valid `HypothesisRecord`s emitted at each phase, so
  the hypothesis logging/metrics pipeline has real data to exercise even
  without an LLM agent.

## Milestone 4: Experiment runner -- DONE
- YAML config loading + validation + dotted-path CLI overrides
  (`experiments/config.py`).
- Full 5-task curriculum runs end to end; outputs
  (`episodes.jsonl`, `events.jsonl`, `hypotheses.jsonl`, `run_manifest.json`,
  `config_resolved.yaml`) verified present and well-formed.
- Metrics computed (`metrics/aggregate.py`) -> `metrics_summary.json`,
  `metrics_by_episode.csv`.

## Milestone 5: Prompt conditions -- DONE
- `agents/prompts.py`: standard vs. falsification system prompts (the
  falsification prompt never discloses the actual hidden rule).
- `agents/base.py`: `HypothesisRecord` / `AgentDecision` structured
  hypothesis-reporting schemas.
- `agents/llm_agent.py`: optional ReAct-style adapter, provider-agnostic via
  an injectable `LLMClient`, lazily imports `openai` so its absence doesn't
  break anything else. Works with a fake client with no API key (see
  `tests` and the module's own inline example).

## Milestone 6: Tests and documentation -- DONE
- 27 tests across `tests/test_rules.py`, `test_state_reset.py`,
  `test_evaluator.py`, `test_task_registration.py`, `test_event_logging.py`,
  `test_end_to_end.py`. All pass; no test needs a paid API (LLM agent tests
  use a fake `LLMClient`).
- `ruff check` and `mypy` both clean.
- README with architecture (mermaid), BrowserGym compatibility notes,
  install/run/test/experiment commands, extension guides, metrics
  definitions, and known limitations.
- `make smoke-test` demonstrates the full "definition of done" flow: app
  starts, BrowserGym drives real Chromium against it, a normal task
  succeeds, an exception task fails on the naive rule and then recovers,
  JSONL logs are written, episode metrics are produced.

## Verified, not assumed

Every claim above was checked by actually running the code against a real
headless browser and a real FastAPI server in this environment, not
inferred from reading the implementation. In particular:

- `make smoke-test` (`falsifygui.cli smoke-test`) passes.
- `python -m falsifygui.cli run --config configs/experiment_standard.yaml`
  produces a 5-episode run where the 3 normal tasks succeed on the first
  submission and both exception tasks fail once then recover
  (`recovered_after_failure: true`, `exception_encountered: true`).
- `python -m falsifygui.cli evaluate --input outputs/form_rules_standard`
  produces a sane `metrics_summary.json` (success_rate.overall = 1.0,
  recovery_rate = 1.0, counterexample_test_rate > 0, etc.)
- `pytest -q`: 27 passed.
- `ruff check falsifygui tests scripts`: all checks passed.
- `mypy falsifygui --ignore-missing-imports`: no issues found.

## What's explicitly out of scope for this prototype

See README "Planned extension to WebArena / BrowserGym environments" and
"Known limitations" -- multiple environments, additional exception families,
memory/confidence-prompting ablations, semantic hypothesis grading,
screenshots/multimodal observations, and WebArena integration are deferred
by design, not forgotten.
