"""Deterministic sanity-check agent for BillingForm. See
`agents/generic_scripted_agent.py` for the shared FSM this configures."""

from __future__ import annotations

from falsifygui.agents.generic_scripted_agent import GenericScriptedAgent, ScriptedAgentSpec

from .task import get_task_instances

FIELD_ORDER = (
    "full_name",
    "email",
    "shipping_address",
    "shipping_city",
    "shipping_postal_code",
    "payment_method",
    "notes",
)
FIELD_TO_LABEL = {
    "full_name": "Full name",
    "email": "Email address",
    "shipping_address": "Shipping address",
    "shipping_city": "Shipping city",
    "shipping_postal_code": "Shipping postal code",
    "payment_method": "Payment method",
    "notes": "Order notes",
}

SPEC = ScriptedAgentSpec(
    get_task_instances=get_task_instances,
    field_order=FIELD_ORDER,
    field_to_label=FIELD_TO_LABEL,
    submit_label="Place order",
    exception_fields=("shipping_address", "shipping_city", "shipping_postal_code"),
    select_fields=frozenset({"payment_method"}),
    naive_statement="Shipping information is required for successful submission.",
    revised_statement="The shipping-information requirement may depend on delivery method.",
    confirmed_statement="For this delivery method, shipping information must be left blank.",
)


def build_scripted_agent() -> GenericScriptedAgent:
    return GenericScriptedAgent(SPEC)
