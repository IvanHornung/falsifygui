"""Generic BrowserGym task wrapper, shared by every FormRules-style environment.

`falsifygui.environments.form_rules` was the first environment and its
`registration.py::FormRulesTask` implements this exact mechanics -- HTTP
reset/setup/validate/teardown against a FastAPI app, nothing environment-
specific beyond the task-id prefix and default base URL. Extracted here once
a second environment (`billing_form`) needed the identical logic, per the
README's own extension note ("a new AbstractBrowserTask subclass ... for
that environment"). `form_rules/registration.py` is left as-is (it predates
this module and is exercised by existing tests); every environment added
after it should subclass `HttpFormTask` instead of duplicating this class.
"""

from __future__ import annotations

from typing import Any

import httpx
import playwright.sync_api
from browsergym.core.registration import register_task
from browsergym.core.task import AbstractBrowserTask


class HttpFormTask(AbstractBrowserTask):
    """BrowserGym task wrapper that talks to a FormRules-style FastAPI app
    purely over HTTP. Subclasses set `task_id_prefix` and pass their own
    `default_base_url` / `default_admin_token` through `register_form_environment`.
    """

    task_id_prefix: str = "falsifygui.generic_form"

    @classmethod
    def get_task_id(cls) -> str:
        return cls.task_id_prefix

    def __init__(
        self,
        seed: int,
        task_id: str,
        base_url: str,
        feedback_level: str = "moderate",
        feedback_opacity: int | None = None,
        run_id: str = "run",
        admin_token: str = "dev-admin-token",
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
            "variant": data.get("variant") or data.get("account_type"),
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


def register_form_environment(
    task_class: type[HttpFormTask],
    task_id_prefix: str,
    task_ids: list[str],
    default_base_url: str,
    default_admin_token: str,
) -> None:
    """Registers one BrowserGym gym id per task instance. Idempotent per
    `task_class` via a `_registered` flag stashed on the class itself, so
    re-importing the owning module doesn't raise gymnasium's
    duplicate-registration error."""
    if getattr(task_class, "_registered", False):
        return

    for task_id in task_ids:
        register_task(
            id=f"{task_id_prefix}.{task_id}",
            task_class=task_class,
            default_task_kwargs={
                "task_id": task_id,
                "base_url": default_base_url,
                "feedback_level": "moderate",
                "feedback_opacity": None,
                "run_id": "run",
                "admin_token": default_admin_token,
            },
        )
    task_class._registered = True
