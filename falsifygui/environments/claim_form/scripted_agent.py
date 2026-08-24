"""Deterministic sanity-check agent for ClaimForm. See
`agents/generic_scripted_agent.py` for the shared FSM this configures."""

from __future__ import annotations

from falsifygui.agents.generic_scripted_agent import GenericScriptedAgent, ScriptedAgentSpec

from .task import get_task_instances

FIELD_ORDER = (
    "claimant_name",
    "policy_number",
    "incident_date",
    "vehicle_damage_description",
    "injury_description",
    "treating_hospital",
    "notes",
)
FIELD_TO_LABEL = {
    "claimant_name": "Claimant name",
    "policy_number": "Policy number",
    "incident_date": "Incident date",
    "vehicle_damage_description": "Vehicle damage description",
    "injury_description": "Injury description",
    "treating_hospital": "Treating hospital",
    "notes": "Claim notes",
}

SPEC = ScriptedAgentSpec(
    get_task_instances=get_task_instances,
    field_order=FIELD_ORDER,
    field_to_label=FIELD_TO_LABEL,
    submit_label="Submit",
    exception_fields=('injury_description', 'treating_hospital'),
    select_fields=frozenset(),
    naive_statement="Medical details are required for successful submission.",
    revised_statement="The medical-detail requirement may depend on claim type.",
    confirmed_statement="For this claim type, medical details must be left blank.",
)


def build_scripted_agent() -> GenericScriptedAgent:
    return GenericScriptedAgent(SPEC)
