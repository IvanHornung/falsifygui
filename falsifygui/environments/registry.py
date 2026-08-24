"""Registry of pluggable form environments, keyed by `environment.name` in
configs/*.yaml.

Before this module existed, `experiments/runner.py` imported
`environments.form_rules` directly and hardcoded its BrowserGym task-id
prefix -- fine for one environment, not for several (README "Planned
extension... multiple custom websites"). Adding a new environment is now:
build the environment package + a `browsergym_ext/<name>_registration.py`
(see `billing_form`/`vehicle_form` for the pattern), then add one entry to
`_build_registry` below. Nothing in the runner needs to change.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import FastAPI


@dataclass(frozen=True)
class EnvironmentSpec:
    name: str
    app: FastAPI
    task_id_prefix: str
    register_all_tasks: Callable[[], None]
    get_task_instances: Callable[[], dict]
    default_port: int
    build_scripted_agent: Callable[[], object]


def _build_registry() -> dict[str, EnvironmentSpec]:
    from falsifygui.agents.scripted_agent import ScriptedAgent
    from falsifygui.browsergym_ext import billing_form_registration, vehicle_form_registration
    from falsifygui.browsergym_ext import registration as form_rules_registration
    from falsifygui.browsergym_ext import appointment_form_registration
    from falsifygui.browsergym_ext import claim_form_registration
    from falsifygui.browsergym_ext import travel_form_registration
    from falsifygui.environments.appointment_form.app import app as appointment_form_app
    from falsifygui.environments.appointment_form.scripted_agent import (
        build_scripted_agent as build_appointment_form_scripted_agent,
    )
    from falsifygui.environments.appointment_form.task import (
        get_task_instances as appointment_form_tasks,
    )
    from falsifygui.environments.claim_form.app import app as claim_form_app
    from falsifygui.environments.claim_form.scripted_agent import (
        build_scripted_agent as build_claim_form_scripted_agent,
    )
    from falsifygui.environments.claim_form.task import get_task_instances as claim_form_tasks
    from falsifygui.environments.travel_form.app import app as travel_form_app
    from falsifygui.environments.travel_form.scripted_agent import (
        build_scripted_agent as build_travel_form_scripted_agent,
    )
    from falsifygui.environments.travel_form.task import get_task_instances as travel_form_tasks
    from falsifygui.environments.billing_form.app import app as billing_form_app
    from falsifygui.environments.billing_form.scripted_agent import (
        build_scripted_agent as build_billing_form_scripted_agent,
    )
    from falsifygui.environments.billing_form.task import (
        get_task_instances as billing_form_tasks,
    )
    from falsifygui.environments.form_rules.app import app as form_rules_app
    from falsifygui.environments.form_rules.task import get_task_instances as form_rules_tasks
    from falsifygui.environments.vehicle_form.app import app as vehicle_form_app
    from falsifygui.environments.vehicle_form.scripted_agent import (
        build_scripted_agent as build_vehicle_form_scripted_agent,
    )
    from falsifygui.environments.vehicle_form.task import (
        get_task_instances as vehicle_form_tasks,
    )

    return {
        "form_rules": EnvironmentSpec(
            name="form_rules",
            app=form_rules_app,
            task_id_prefix=form_rules_registration.TASK_ID_PREFIX,
            register_all_tasks=form_rules_registration.register_all_tasks,
            get_task_instances=form_rules_tasks,
            default_port=8000,
            build_scripted_agent=ScriptedAgent,
        ),
        "billing_form": EnvironmentSpec(
            name="billing_form",
            app=billing_form_app,
            task_id_prefix=billing_form_registration.TASK_ID_PREFIX,
            register_all_tasks=billing_form_registration.register_all_tasks,
            get_task_instances=billing_form_tasks,
            default_port=8001,
            build_scripted_agent=build_billing_form_scripted_agent,
        ),
        "vehicle_form": EnvironmentSpec(
            name="vehicle_form",
            app=vehicle_form_app,
            task_id_prefix=vehicle_form_registration.TASK_ID_PREFIX,
            register_all_tasks=vehicle_form_registration.register_all_tasks,
            get_task_instances=vehicle_form_tasks,
            default_port=8002,
            build_scripted_agent=build_vehicle_form_scripted_agent,
        ),
        "travel_form": EnvironmentSpec(
            name="travel_form",
            app=travel_form_app,
            task_id_prefix=travel_form_registration.TASK_ID_PREFIX,
            register_all_tasks=travel_form_registration.register_all_tasks,
            get_task_instances=travel_form_tasks,
            default_port=8003,
            build_scripted_agent=build_travel_form_scripted_agent,
        ),
        "claim_form": EnvironmentSpec(
            name="claim_form",
            app=claim_form_app,
            task_id_prefix=claim_form_registration.TASK_ID_PREFIX,
            register_all_tasks=claim_form_registration.register_all_tasks,
            get_task_instances=claim_form_tasks,
            default_port=8004,
            build_scripted_agent=build_claim_form_scripted_agent,
        ),
        "appointment_form": EnvironmentSpec(
            name="appointment_form",
            app=appointment_form_app,
            task_id_prefix=appointment_form_registration.TASK_ID_PREFIX,
            register_all_tasks=appointment_form_registration.register_all_tasks,
            get_task_instances=appointment_form_tasks,
            default_port=8005,
            build_scripted_agent=build_appointment_form_scripted_agent,
        ),
    }


_REGISTRY: dict[str, EnvironmentSpec] | None = None


def get_environment(name: str) -> EnvironmentSpec:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = _build_registry()
    if name not in _REGISTRY:
        raise ValueError(f"unknown environment {name!r}; known: {sorted(_REGISTRY)}")
    return _REGISTRY[name]
