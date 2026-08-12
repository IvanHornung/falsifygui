"""BrowserGym task registration for the BillingForm environment.

Thin per-environment wiring around the shared `generic_task.HttpFormTask` --
see `browsergym_ext/registration.py` (the original, FormRules-specific
module) for the design this was extracted from.
"""

from __future__ import annotations

import os

from falsifygui.environments.billing_form.task import get_task_instances

from .generic_task import HttpFormTask, register_form_environment

DEFAULT_BASE_URL = os.environ.get("FALSIFYGUI_BILLING_FORM_BASE_URL", "http://127.0.0.1:8001")
ADMIN_TOKEN = os.environ.get("FALSIFYGUI_ADMIN_TOKEN", "dev-admin-token")

TASK_ID_PREFIX = "falsifygui.billing_form"


class BillingFormTask(HttpFormTask):
    task_id_prefix = TASK_ID_PREFIX


def registered_task_ids() -> list[str]:
    return [f"{TASK_ID_PREFIX}.{tid}" for tid in get_task_instances()]


def register_all_tasks() -> None:
    register_form_environment(
        task_class=BillingFormTask,
        task_id_prefix=TASK_ID_PREFIX,
        task_ids=list(get_task_instances()),
        default_base_url=DEFAULT_BASE_URL,
        default_admin_token=ADMIN_TOKEN,
    )


register_all_tasks()
