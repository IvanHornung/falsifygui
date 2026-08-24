"""Deterministic sanity-check agent for AppointmentForm. See
`agents/generic_scripted_agent.py` for the shared FSM this configures."""

from __future__ import annotations

from falsifygui.agents.generic_scripted_agent import GenericScriptedAgent, ScriptedAgentSpec

from .task import get_task_instances

FIELD_ORDER = (
    "patient_name",
    "email",
    "referring_clinician",
    "appointment_date",
    "clinic_room_preference",
    "parking_access_notes",
)
FIELD_TO_LABEL = {
    "patient_name": "Patient name",
    "email": "Email address",
    "referring_clinician": "Referring clinician",
    "appointment_date": "Appointment date",
    "clinic_room_preference": "Clinic room preference",
    "parking_access_notes": "Parking and access notes",
}

SPEC = ScriptedAgentSpec(
    get_task_instances=get_task_instances,
    field_order=FIELD_ORDER,
    field_to_label=FIELD_TO_LABEL,
    submit_label="Submit",
    exception_fields=("clinic_room_preference", "parking_access_notes"),
    select_fields=frozenset(),
    naive_statement="On-site visit details are required for successful submission.",
    revised_statement="The on-site detail requirement may depend on visit mode.",
    confirmed_statement="For this visit mode, on-site visit details must be left blank.",
)


def build_scripted_agent() -> GenericScriptedAgent:
    return GenericScriptedAgent(SPEC)
