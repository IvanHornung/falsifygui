"""Structured schemas for the BillingForm environment ("Meridian Checkout").

Mirrors `environments/form_rules/schemas.py`'s separation of concerns, but
`FieldConstraint`, `FeedbackLevel`, `SubmissionAttempt`, `EvaluationResult`,
and `Event` are fully generic (no FormRules-specific field names) and are
reused directly rather than redefined -- see those classes' docstrings in
form_rules/schemas.py, which already call this reuse out as the intended
extension path. Only the discriminator type (`DeliveryMethod`, replacing
form_rules' `AccountType`) and the task-instance wrapper are environment-
specific.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from falsifygui.environments.form_rules.schemas import (
    EvaluationResult,
    Event,
    FeedbackLevel,
    FieldConstraint,
    SubmissionAttempt,
)

__all__ = [
    "EvaluationResult",
    "Event",
    "FeedbackLevel",
    "FieldConstraint",
    "SubmissionAttempt",
    "DeliveryMethod",
    "TaskRule",
    "TaskInstance",
]

DeliveryMethod = Literal["physical_delivery", "digital_download", "store_pickup"]

FORM_FIELDS = (
    "full_name",
    "email",
    "delivery_method",
    "shipping_address",
    "shipping_city",
    "shipping_postal_code",
    "payment_method",
    "notes",
)


class TaskRule(BaseModel):
    """The hidden ground-truth rule for a task instance. Never sent to the browser."""

    task_id: str
    delivery_method: DeliveryMethod
    constraints: list[FieldConstraint]


class TaskInstance(BaseModel):
    """A declarative task definition, as loaded from configs/billing_form_tasks.yaml."""

    task_id: str
    delivery_method: DeliveryMethod
    prefilled: dict[str, str] = Field(default_factory=dict)
    instruction: str
    rule: TaskRule
    is_exception: bool = False
    notes: str = ""
    # See form_rules/schemas.py TaskInstance.overgeneralization_fields.
    overgeneralization_fields: list[str] = Field(default_factory=list)
