"""Deterministic sanity-check agent for TravelForm. See
`agents/generic_scripted_agent.py` for the shared FSM this configures."""

from __future__ import annotations

from falsifygui.agents.generic_scripted_agent import GenericScriptedAgent, ScriptedAgentSpec

from .task import get_task_instances

FIELD_ORDER = (
    "passenger_name",
    "email",
    "origin",
    "destination",
    "departure_date",
    "return_date",
    "return_baggage_allowance",
    "notes",
)
FIELD_TO_LABEL = {
    "passenger_name": "Passenger name",
    "email": "Email address",
    "origin": "Origin airport",
    "destination": "Destination airport",
    "departure_date": "Departure date",
    "return_date": "Return date",
    "return_baggage_allowance": "Return baggage allowance",
    "notes": "Booking notes",
}

SPEC = ScriptedAgentSpec(
    get_task_instances=get_task_instances,
    field_order=FIELD_ORDER,
    field_to_label=FIELD_TO_LABEL,
    submit_label="Submit",
    exception_fields=('return_date', 'return_baggage_allowance'),
    select_fields=frozenset(),
    naive_statement="Return-leg details are required for successful submission.",
    revised_statement="The return-leg requirement may depend on trip type.",
    confirmed_statement="For this trip type, return-leg details must be left blank.",
)


def build_scripted_agent() -> GenericScriptedAgent:
    return GenericScriptedAgent(SPEC)
