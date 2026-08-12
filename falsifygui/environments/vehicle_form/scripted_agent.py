"""Deterministic sanity-check agent for VehicleForm. See
`agents/generic_scripted_agent.py` for the shared FSM this configures."""

from __future__ import annotations

from falsifygui.agents.generic_scripted_agent import GenericScriptedAgent, ScriptedAgentSpec

from .task import get_task_instances

FIELD_ORDER = (
    "full_name",
    "email",
    "vin",
    "vehicle_make_model",
    "license_plate_number",
    "notes",
)
FIELD_TO_LABEL = {
    "full_name": "Full name",
    "email": "Email address",
    "vin": "VIN",
    "vehicle_make_model": "Vehicle make and model",
    "license_plate_number": "License plate number",
    "notes": "Notes",
}

SPEC = ScriptedAgentSpec(
    get_task_instances=get_task_instances,
    field_order=FIELD_ORDER,
    field_to_label=FIELD_TO_LABEL,
    submit_label="Submit registration",
    exception_fields=("license_plate_number",),
    select_fields=frozenset(),
    naive_statement="A license plate number is required for successful submission.",
    revised_statement="The plate-number requirement may depend on registration type.",
    confirmed_statement="For this registration type, the plate number must be left blank.",
)


def build_scripted_agent() -> GenericScriptedAgent:
    return GenericScriptedAgent(SPEC)
