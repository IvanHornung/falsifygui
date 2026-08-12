"""BrowserGym task registration for the FormRules environment.

Uses BrowserGym's real, public registration API (browsergym.core.registration
.register_task) and AbstractBrowserTask interface (browsergym.core.task),
inspected from the installed browsergym-core==0.14.3 package -- see the
README "BrowserGym integration" section for the compatibility notes this is
based on.

Each FormRulesTask talks to the FormRules FastAPI app over HTTP (not via a
direct Python import) so that the app can run as its own long-lived process,
matching `environment.base_url` in the experiment configs. The agent's
browser only ever sees the public `/episodes/...` pages; this module is the
only place, besides the metrics pipeline, allowed to call the admin-gated
`/api/...` endpoints.
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import playwright.sync_api
from browsergym.core.registration import register_task
from browsergym.core.task import AbstractBrowserTask

from falsifygui.environments.form_rules.task import get_task_instances

DEFAULT_BASE_URL = os.environ.get("FALSIFYGUI_APP_BASE_URL", "http://127.0.0.1:8000")
ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")

TASK_ID_PREFIX = "falsifygui.form_rules"


class FormRulesTask(AbstractBrowserTask):
    """BrowserGym task wrapper around one FormRules task instance.

    Hidden rule access (`get_ground_truth`) is provided for offline analysis
    only: it is not called anywhere in the agent's observation/action loop.
    """

    @classmethod
    def get_task_id(cls) -> str:
        return "form_rules"

    def __init__(
        self,
        seed: int,
        task_id: str,
        base_url: str = DEFAULT_BASE_URL,
        feedback_level: str = "moderate",
        feedback_opacity: int | None = None,
        run_id: str = "run",
        admin_token: str = ADMIN_TOKEN,
    ) -> None:
        super().__init__(seed)
        self.task_id = task_id
        self.base_url = base_url.rstrip("/")
        self.feedback_level = feedback_level
        self.feedback_opacity = feedback_opacity
        self.run_id = run_id
        self.episode_id = f"ep-{run_id}-{task_id}-{seed}"

        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"X-Falsify-Admin": admin_token},
            timeout=10.0,
        )
        self._steps_taken = 0

        # timeouts/viewport kept small & fixed for determinism (see AbstractBrowserTask defaults)
        self.timeout = 10_000
        self.slow_mo = 0

    def setup(self, page: playwright.sync_api.Page) -> tuple[str, dict]:
        resp = self._client.post(
            f"/api/episodes/{self.episode_id}/reset",
            json={
                "task_id": self.task_id,
                "run_id": self.run_id,
                "feedback_level": self.feedback_level,
                "feedback_opacity": self.feedback_opacity,
            },
        )
        resp.raise_for_status()
        data = resp.json()

        page.goto(f"{self.base_url}{data['form_url']}", timeout=self.timeout)
        self._steps_taken = 0

        goal = data["instruction"]
        info = {
            "task_id": self.task_id,
            "episode_id": self.episode_id,
            "account_type": data["account_type"],
        }
        return goal, info

    def validate(
        self, page: playwright.sync_api.Page, chat_messages: list[str]
    ) -> tuple[float, bool, str, dict]:
        self._steps_taken += 1
        resp = self._client.get(f"/api/episodes/{self.episode_id}/evaluate")
        resp.raise_for_status()
        result = resp.json()

        reward = 1.0 if result["success"] else 0.0
        done = bool(result["success"])
        message = ""
        info = {"evaluation": result}
        return reward, done, message, info

    def teardown(self) -> None:
        self._client.close()

    def get_ground_truth(self) -> dict[str, Any]:
        """Offline-analysis-only accessor for the hidden rule. Never call this
        from agent/browser-facing code -- see module docstring."""
        resp = self._client.get(f"/api/tasks/{self.task_id}/rule")
        resp.raise_for_status()
        return resp.json()

    def get_events(self) -> list[dict[str, Any]]:
        """Offline-analysis-only accessor for the episode's structured event log."""
        resp = self._client.get(f"/api/episodes/{self.episode_id}/events")
        resp.raise_for_status()
        return resp.json()


def registered_task_ids() -> list[str]:
    return [f"{TASK_ID_PREFIX}.{tid}" for tid in get_task_instances()]


def register_all_tasks() -> None:
    """Registers all FormRules task instances as BrowserGym gym environments.

    Idempotent: gymnasium raises on duplicate registration, so this guards
    against re-registering if the module is imported more than once (e.g.
    from both the runner and a notebook) via a module-level flag.
    """
    global _REGISTERED
    if _REGISTERED:
        return

    for task_id in get_task_instances():
        register_task(
            id=f"{TASK_ID_PREFIX}.{task_id}",
            task_class=FormRulesTask,
            default_task_kwargs={
                "task_id": task_id,
                "base_url": DEFAULT_BASE_URL,
                "feedback_level": "moderate",
                "feedback_opacity": None,
                "run_id": "run",
            },
        )
    _REGISTERED = True


_REGISTERED = False

register_all_tasks()
