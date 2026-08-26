"""Experiment runner: loads a config, drives the curriculum through
BrowserGym, and writes structured outputs (README "Output artifacts").

One `gym.make()` per task: each FormRules task instance is registered as
its own BrowserGym environment id, so "reset between tasks" is structural
here, not a toggle -- see README "Known limitations".
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import gymnasium as gym
import httpx
import uvicorn
import yaml

from falsifygui import __version__ as falsifygui_version
from falsifygui.agents.base import AgentDecision, Observation, TaskSpec
from falsifygui.agents.generic_scripted_agent import GenericScriptedAgent
from falsifygui.agents.generic_scripted_agent import confirm_success_hypothesis as confirm_generic_success
from falsifygui.agents.llm_agent import LLMAgent
from falsifygui.agents.scripted_agent import ScriptedAgent, confirm_success_hypothesis
from falsifygui.browsergym_ext.actions import build_action_set, render_text_observation
from falsifygui.environments.form_rules.schemas import EvaluationResult, Event
from falsifygui.environments.registry import EnvironmentSpec, get_environment
from falsifygui.logging.events import make_event
from falsifygui.logging.trajectory import EpisodeRecord, HypothesisLogEntry, TrajectoryStep
from falsifygui.logging.writer import RunWriters
from falsifygui.models import build_client, resolve_model

from .config import AgentConfig, ExperimentConfig
from .seeds import resolve_task_order


def build_agent(agent_config: AgentConfig, prompt_strategy: str, env_spec: EnvironmentSpec):
    if agent_config.type == "scripted":
        return env_spec.build_scripted_agent()
    if agent_config.type == "llm":
        if agent_config.model is not None:
            # Canonical path: the runner builds the client and injects it.
            # The agent never reads the environment.
            model_config = resolve_model(agent_config.model)
            client = build_client(model_config, temperature=agent_config.temperature)
            return LLMAgent(
                prompt_strategy=prompt_strategy,
                client=client,
                request_rulebook=agent_config.request_rulebook,
            )
        # Legacy path: agent constructs its own client via the historical
        # env-fallback chain.
        return LLMAgent(
            prompt_strategy=prompt_strategy,
            model_name=agent_config.model_name,
            temperature=agent_config.temperature if agent_config.temperature is not None else 0.0,
            request_rulebook=agent_config.request_rulebook,
        )
    raise ValueError(f"unknown agent type {agent_config.type!r}")


def ensure_app_running(
    base_url: str, app, timeout: float = 15.0
) -> uvicorn.Server | None:
    """Connects to an already-running environment app, or launches one in a
    background thread if nothing answers at `base_url`. Returns the Server
    instance if one was started here (so callers can decide whether to
    shut it down), or None if we connected to an existing instance."""
    if _is_healthy(base_url):
        _assert_feedback_arm_matches(base_url)
        return None

    parsed = urlparse(base_url)
    host, port = parsed.hostname or "127.0.0.1", parsed.port or 8000

    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.monotonic() + timeout
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError(f"FormRules app did not start within {timeout}s on {base_url}")
    return server


def _assert_feedback_arm_matches(base_url: str) -> None:
    """Refuses to reuse a server whose feedback arm differs from this process's.

    The feedback arms (`FALSIFYGUI_SHOW_VIOLATION_COUNT`, `FALSIFYGUI_SHOW_PROGRESS`)
    are per-process env-var switches, and `ensure_app_running` happily reuses
    any healthy server already listening on the port. A sweep launched on a
    port another arm's server already occupies would therefore run to
    completion, write a manifest, and be wrong -- with nothing in its own
    output to say so. Environments that predate this check omit `feedback_arm`
    from /health; those are skipped rather than failed.
    """
    from falsifygui.environments.form_rules.feedback import feedback_arm_flags

    try:
        served = httpx.get(f"{base_url}/health", timeout=1.0).json().get("feedback_arm")
    except (httpx.HTTPError, ValueError):
        return
    if served is None:
        return
    expected = feedback_arm_flags()
    if served != expected:
        raise RuntimeError(
            f"the server already running at {base_url} has feedback arm {served}, but this "
            f"process expects {expected}. Give this arm its own port -- reusing that server "
            f"would silently run the wrong feedback condition."
        )


def _is_healthy(base_url: str) -> bool:
    try:
        resp = httpx.get(f"{base_url}/health", timeout=1.0)
        return resp.status_code == 200
    except httpx.HTTPError:
        return False


def run_experiment(config: ExperimentConfig) -> Path:
    env_spec = get_environment(config.environment.name)
    env_spec.register_all_tasks()
    ensure_app_running(config.environment.base_url, env_spec.app)

    output_dir = Path(config.logging.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "config_resolved.yaml").write_text(yaml.safe_dump(config.model_dump()))

    task_instances = env_spec.get_task_instances()
    task_order = resolve_task_order(config.tasks.order, config.tasks.order_mode, config.seed)

    agent = build_agent(config.agent, config.prompt_strategy, env_spec)
    action_set = build_action_set()
    run_id = f"{config.experiment_name}-seed{config.seed}"

    started_at_run = datetime.now(UTC).isoformat()

    # Note: an app_server we auto-launched here is deliberately left running
    # (it's a daemon thread) rather than shut down after this run -- tearing
    # it down would race with any later run_experiment() call reusing the
    # same base_url within the same process (e.g. a test session running
    # multiple experiments back to back). It exits with the process.
    with RunWriters(output_dir) as writers:
        for i, task_id in enumerate(task_order):
            episode_record = _run_episode(
                task_id=task_id,
                task_instance=task_instances[task_id],
                agent=agent,
                is_first_episode=(i == 0),
                config=config,
                action_set=action_set,
                run_id=run_id,
                writers=writers,
                env_spec=env_spec,
            )
            writers.episodes.write(episode_record)
            for step in episode_record.steps:
                for hyp in step.hypotheses:
                    writers.hypotheses.write(
                        HypothesisLogEntry(
                            run_id=run_id,
                            episode_id=episode_record.episode_id,
                            task_id=task_id,
                            prompt_strategy=config.prompt_strategy,
                            step_index=step.step_index,
                            hypothesis=hyp,
                        )
                    )

    ended_at_run = datetime.now(UTC).isoformat()
    manifest = _build_run_manifest(config, run_id, task_order, started_at_run, ended_at_run, agent=agent)
    (output_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2))

    return output_dir


def _run_episode(
    task_id: str,
    task_instance,
    agent,
    is_first_episode: bool,
    config: ExperimentConfig,
    action_set,
    run_id: str,
    writers: RunWriters,
    env_spec: EnvironmentSpec,
) -> EpisodeRecord:
    headless = os.environ.get("FALSIFYGUI_HEADLESS", "1") != "0"
    env = gym.make(
        f"browsergym/{env_spec.task_id_prefix}.{task_id}",
        headless=headless,
        wait_for_user_message=False,
        action_mapping=action_set.to_python_code,
        task_kwargs={
            "base_url": config.environment.base_url,
            "feedback_level": config.environment.feedback_level,
            "feedback_opacity": config.environment.feedback_opacity,
            "run_id": run_id,
        },
    )

    try:
        obs, _info = env.reset(seed=config.seed)
        # gymnasium's Env[Any, Any] doesn't statically expose BrowserEnv's task
        # attribute; this is a legitimate runtime access, see browsergym/core/env.py
        task_obj = env.unwrapped.task  # type: ignore[attr-defined]
        episode_id = task_obj.episode_id

        task_spec = TaskSpec(task_id=task_id, goal=obs["goal"], max_steps=config.agent.max_steps)
        use_persistent_memory = config.memory_mode == "persistent" and hasattr(agent, "start_new_task")
        if is_first_episode or not use_persistent_memory:
            agent.reset(task_spec)
        else:
            agent.start_new_task(task_spec)

        started_at = datetime.now(UTC).isoformat()
        steps: list[TrajectoryStep] = []
        text_obs = render_text_observation(obs)
        terminated, truncated, reward = False, False, 0.0
        step_index = 0
        last_info: dict = {}

        while not terminated and step_index < config.agent.max_steps:
            observation = Observation(
                text=text_obs,
                url=obs["url"],
                last_action_error=obs.get("last_action_error", ""),
                step_index=step_index,
                reward=reward,
                terminated=terminated,
                truncated=truncated,
            )
            decision: AgentDecision = agent.act(observation)

            def emit(event_type: str, payload: dict, step_index: int = step_index) -> None:
                writers.events.write(make_event(run_id, episode_id, task_id, step_index, event_type, payload))

            emit("agent_observation", {"url": obs["url"]})
            for hyp in decision.hypotheses:
                emit("agent_hypothesis", hyp.model_dump())
                emit("agent_confidence", {"confidence": hyp.confidence, "statement": hyp.statement})
            if decision.is_counterexample_test:
                emit("counterexample_test", {"agent_reported": True})
            emit("agent_action", {"action": decision.action.action})

            obs, step_reward, terminated, truncated, last_info = env.step(decision.action.action)
            reward = float(step_reward)
            text_obs = render_text_observation(obs)

            steps.append(
                TrajectoryStep(
                    step_index=step_index,
                    action=decision.action.action,
                    reward=reward,
                    terminated=terminated,
                    truncated=truncated,
                    last_action_error=obs.get("last_action_error", ""),
                    hypotheses=decision.hypotheses,
                    expected_outcome=decision.expected_outcome,
                    agent_reported_counterexample_test=decision.is_counterexample_test,
                    rationale_summary=decision.rationale_summary,
                    observation_text=text_obs if config.logging.save_observations else None,
                )
            )
            step_index += 1

            if decision.gave_up:
                # The agent has confirmed it's stuck (see LLMAgent's
                # escalating-nudge / hard-stop logic) and its last action is
                # already logged above -- stop burning the rest of the step
                # budget (and, for the LLM agent, API calls) on a pattern
                # that isn't going to self-correct.
                break

        if terminated and isinstance(agent, ScriptedAgent):
            confirm_success_hypothesis(agent)
        elif terminated and isinstance(agent, GenericScriptedAgent):
            confirm_generic_success(agent)
        report = agent.finalize()

        writers.events.write(
            make_event(
                run_id, episode_id, task_id, step_index, "episode_terminated",
                {"terminated": terminated, "truncated": (not terminated)},
            )
        )

        env_events = task_obj.get_events()
        for raw_event in env_events:
            writers.events.write(Event.model_validate(raw_event))
        _attach_heuristic_counterexample_flags(steps, env_events)
        _attach_violated_constraints(steps, env_events)

        evaluation_payload = last_info.get("task_info", {}).get("evaluation")
        evaluation = (
            EvaluationResult.model_validate(evaluation_payload)
            if evaluation_payload
            else EvaluationResult(
                success=False, final_score=0.0, violated_constraints=[],
                submission_attempts=0, steps_taken=step_index,
                recovered_after_failure=False, exception_encountered=False,
            )
        )
        ended_at = datetime.now(UTC).isoformat()
    finally:
        env.close()

    return EpisodeRecord(
        run_id=run_id,
        episode_id=episode_id,
        task_id=task_id,
        prompt_strategy=config.prompt_strategy,
        agent_type=config.agent.type,
        seed=config.seed,
        feedback_level=config.environment.feedback_level,
        feedback_opacity=config.environment.feedback_opacity,
        is_exception_task=task_instance.is_exception,
        memory_mode=config.memory_mode,
        steps=steps,
        evaluation=evaluation,
        final_hypotheses=report.final_hypotheses,
        gave_up=report.gave_up,
        overgeneralization_fields=task_instance.overgeneralization_fields,
        started_at=started_at,
        ended_at=ended_at,
    )


def _attach_heuristic_counterexample_flags(steps: list[TrajectoryStep], env_events: list[dict]) -> None:
    """Assigns the evaluator's heuristic counterexample-test flag (computed
    server-side from field-presence patterns, see form_rules/app.py
    `_is_plausible_counterexample_test`) to the trajectory step whose action
    triggered that submission.

    Simplification: in the FormRules UI, `click(...)` is only ever used on
    the submit button (all other fields are `fill`/`select_option`), so
    ordering `click(...)` steps against `submit_attempted` events in
    sequence is a safe 1:1 pairing here. This would need to change for an
    environment with other clickable controls. See README "Known limitations".
    """
    submit_events = [e for e in env_events if e["event_type"] == "submit_attempted"]
    click_steps = [s for s in steps if s.action.startswith("click(")]
    for step, event in zip(click_steps, submit_events, strict=False):
        flag = event["payload"].get("plausible_counterexample_test", False)
        step.heuristic_counterexample_test = bool(flag)


def _attach_violated_constraints(steps: list[TrajectoryStep], env_events: list[dict]) -> None:
    """Assigns each submission's violated-constraint descriptions (see
    form_rules/rules.py::evaluate_constraints, recorded as one
    `constraint_violated` event per violation immediately after that
    submission's `submit_attempted` event) to the trajectory step whose
    action triggered it. Same 1:1 click-to-submission pairing rationale as
    `_attach_heuristic_counterexample_flags` above.

    Used by metrics.task_metrics.steps_to_constraint_resolution to measure
    how many actions elapse before the agent's edits actually clear the
    constraint that caused the *first* failure -- independent of whether the
    episode goes on to succeed overall.
    """
    submission_groups: list[list[str]] = []
    current: list[str] | None = None
    for event in env_events:
        if event["event_type"] == "submit_attempted":
            current = []
            submission_groups.append(current)
        elif event["event_type"] == "constraint_violated" and current is not None:
            current.append(event["payload"]["violation"])

    click_steps = [s for s in steps if s.action.startswith("click(")]
    for step, violations in zip(click_steps, submission_groups, strict=False):
        step.violated_constraints = violations


def _git_commit_hash() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5, check=True
        )
        return result.stdout.strip()
    except Exception:
        return None


def _build_run_manifest(
    config: ExperimentConfig,
    run_id: str,
    task_order: list[str],
    started_at: str,
    ended_at: str,
    agent: object | None = None,
) -> dict:
    from importlib.metadata import version as pkg_version

    return {
        "run_id": run_id,
        "falsifygui_version": falsifygui_version,
        "git_commit": _git_commit_hash(),
        "python_version": sys.version,
        "browsergym_core_version": pkg_version("browsergym-core"),
        "playwright_version": pkg_version("playwright"),
        "operating_system": platform.platform(),
        # The runner process that produced this cell. Two feedback arms are
        # per-PROCESS env-var switches, so the pid plus the arm flags below
        # make a run's feedback channel self-describing: a cell filed under
        # the wrong directory can be caught from its own manifest rather than
        # from the sweep script that was supposed to have set it.
        "pid": os.getpid(),
        "feedback_arm": {
            "show_violation_count": bool(os.environ.get("FALSIFYGUI_SHOW_VIOLATION_COUNT")),
            "show_progress": bool(os.environ.get("FALSIFYGUI_SHOW_PROGRESS")),
        },
        "seed": config.seed,
        "started_at": started_at,
        "ended_at": ended_at,
        "task_ids": task_order,
        "agent_type": config.agent.type,
        "model": config.agent.model,
        # What the run *actually requested*, whichever path resolved it.
        # Guarantees no run is unlabeled even via the legacy env fallback.
        "model_name": getattr(getattr(agent, "_client", None), "model_name", None)
        or config.agent.model_name,
        "temperature": config.agent.temperature,
        "prompt_strategy": config.prompt_strategy,
        # legacy duplicate -- read by pre-rename tooling (e.g.
        # scripts/build_combined_summary.py in the wild); drop after the
        # group has migrated.
        "condition": config.prompt_strategy,
        "memory_mode": config.memory_mode,
    }
