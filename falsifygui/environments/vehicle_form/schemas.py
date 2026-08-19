"""Structured schemas for the VehicleForm environment ("Meridian DMV").

See `environments/billing_form/schemas.py` for the same reuse rationale:
`FieldConstraint`, `FeedbackLevel`, `SubmissionAttempt`, `EvaluationResult`,
and `Event` are fully generic and reused directly from
`environments/form_rules/schemas.py`. Only the discriminator type
(`VehicleStatus`) and the task-instance wrapper are environment-specific.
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
    "VehicleStatus",
    "TaskRule",
    "TaskInstance",
]

VehicleStatus = Literal["renewal", "transfer_ownership", "new_vehicle", "imported_vehicle"]

FORM_FIELDS = (
    "full_name",
    "email",
    "vehicle_status",
    "vin",
    "license_plate_number",
    "vehicle_make_model",
    "notes",
)


class TaskRule(BaseModel):
    """The hidden ground-truth rule for a task instance. Never sent to the browser."""

    task_id: str
    vehicle_status: VehicleStatus
    constraints: list[FieldConstraint]


class TaskInstance(BaseModel):
    """A declarative task definition, as loaded from configs/vehicle_form_tasks.yaml."""

    task_id: str
    vehicle_status: VehicleStatus
    prefilled: dict[str, str] = Field(default_factory=dict)
    instruction: str
    rule: TaskRule
    is_exception: bool = False
    notes: str = ""
    # See form_rules/schemas.py TaskInstance.overgeneralization_fields.
    overgeneralization_fields: list[str] = Field(default_factory=list)
