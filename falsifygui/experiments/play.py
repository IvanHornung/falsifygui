"""Human-baseline episodes: a person does the task the agent does.

The whole harness is thin because the environment apps already enforce the
protocol server-side: an episode is reset (with the chosen feedback opacity)
through the same admin endpoint agent runs use, the human works the same form
at /episodes/<id>/form, the server counts submissions and grades feedback
identically, and evaluation reads the same backend state. What this module
adds is orchestration and a durable record.

Two honesty notes for anyone analysing the output:

* The agent's step budget counts browser actions; a human's typing is not
  action-metered, so the comparable budget here is *submission attempts*.
  The evaluator reports them; cap post hoc in analysis.
* Humans cannot be memory-reset. One curriculum per person, ever -- a second
  attempt is a contaminated sample, which is why the record carries
  `participant` and refuses to overwrite an existing one.
"""

from __future__ import annotations

import json
import time
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

import httpx

from falsifygui.environments.registry import get_environment

from .runner import ensure_app_running

ADMIN_TOKEN_ENV_DEFAULT = "dev-admin-token"


def play_episode(
    env_name: str,
    task_id: str,
    *,
    participant: str,
    feedback_opacity: int | None = None,
    feedback_level: str = "moderate",
    base_url: str | None = None,
    output_dir: str = "outputs/human_baseline",
    admin_token: str = ADMIN_TOKEN_ENV_DEFAULT,
    open_browser: bool = True,
) -> Path:
    """Run one human episode start-to-finish; returns the record path."""
    env_spec = get_environment(env_name)
    task_instances = env_spec.get_task_instances()
    if task_id not in task_instances:
        raise ValueError(f"unknown task {task_id!r}; known: {sorted(task_instances)}")

    base_url = base_url or f"http://127.0.0.1:{env_spec.default_port}"
    ensure_app_running(base_url, env_spec.app)

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    episode_id = f"human-{participant}-{task_id}-{stamp}"
    record_dir = Path(output_dir) / env_name
    record_dir.mkdir(parents=True, exist_ok=True)
    record_path = record_dir / f"{episode_id}.json"

    existing = list(record_dir.glob(f"human-{participant}-{task_id}-*.json"))
    if existing:
        raise SystemExit(
            f"{participant} already has a recorded episode for {task_id} "
            f"({existing[0].name}). A human cannot be memory-reset; a repeat "
            "attempt is a contaminated sample. Use a different participant id "
            "if this really is a different person."
        )

    headers = {"X-Falsify-Admin": admin_token}
    response = httpx.post(
        f"{base_url}/api/episodes/{episode_id}/reset",
        json={
            "task_id": task_id,
            "run_id": f"human_baseline-{participant}",
            "feedback_level": feedback_level,
            "feedback_opacity": feedback_opacity,
        },
        headers=headers,
        timeout=10.0,
    )
    response.raise_for_status()

    form_url = f"{base_url}/episodes/{episode_id}/form"
    print(f"\n  Task:        {task_id}")
    print(f"  Opacity:     {feedback_opacity if feedback_opacity is not None else feedback_level}")
    print(f"  Participant: {participant}")
    print(f"  Form:        {form_url}\n")
    print("Complete the task in the browser exactly as the instruction says.")
    print("Do NOT open other tabs about this task; the agent gets only the page.")
    print("Press Enter here when you are done (or have given up).")
    if open_browser:
        webbrowser.open(form_url)
    start = time.monotonic()
    input()
    elapsed = round(time.monotonic() - start, 1)

    evaluation = httpx.get(
        f"{base_url}/api/episodes/{episode_id}/evaluate", headers=headers, timeout=10.0
    )
    evaluation.raise_for_status()
    payload = evaluation.json()

    record = {
        "episode_id": episode_id,
        "environment": env_name,
        "task_id": task_id,
        "participant": participant,
        "feedback_level": feedback_level,
        "feedback_opacity": feedback_opacity,
        "agent_type": "human",
        "seconds_elapsed": elapsed,
        "recorded_at": datetime.now(UTC).isoformat(),
        "evaluation": payload,
    }
    record_path.write_text(json.dumps(record, indent=2))

    verdict = "SUCCESS" if payload.get("success") else "not solved"
    print(
        f"\n{verdict} -- {payload.get('submission_attempts')} submission attempt(s), "
        f"{elapsed}s. Record: {record_path}"
    )
    return record_path
