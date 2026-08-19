"""Structured schemas shared by the FormRules app, evaluator, and instrumentation.

These models are the boundary between four things that must stay separate
(see README "Architecture"): the public task instruction, the visible UI
state, the hidden ground-truth rule, and evaluator/instrumentation state.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

AccountType = Literal["individual", "contractor", "student", "organization", "nonprofit"]
FeedbackLevel = Literal["sparse", "moderate", "explicit"]
ConstraintOperator = Literal[
    "required",
    "forbidden",
    "equals",
    "not_equals",
    "required_if",
    "forbidden_if",
]

FORM_FIELDS = (
    "full_name",
    "email",
    "phone",
    "organization_name",
    "referral_code",
    "country",
    "notification_preference",
    "notes",
)


class FieldConstraint(BaseModel):
    """One declarative rule about a single form field.

    `condition` is only used by the `*_if` operators, e.g.
    {"field": "account_type", "equals": "organization"}.
    """

    field: str
    operator: ConstraintOperator
    value: str | bool | None = None
    condition: dict[str, Any] | None = None


class TaskRule(BaseModel):
    """The hidden ground-truth rule for a task instance. Never sent to the browser."""

    task_id: str
    account_type: AccountType
    constraints: list[FieldConstraint]


class TaskInstance(BaseModel):
    """A declarative task definition, as loaded from configs/tasks.yaml."""

    task_id: str
    account_type: AccountType
    prefilled: dict[str, str] = Field(default_factory=dict)
    instruction: str
    rule: TaskRule
    is_exception: bool = False
    notes: str = ""
    # The field(s) this task's curriculum-level overgeneralization is about
    # (e.g. ["phone"]) -- internal-only metadata for hypothesis_metrics.py,
    # never shown to the agent. Explicit rather than derived from constraint
    # operators, since the exception field isn't structurally identifiable
    # across environments (form_rules uses an unconditional `forbidden` for
    # its exception; vehicle_form/billing_form use `forbidden_if`/
    # `required_if` with a `condition`) -- see README "Adding a new
    # exception family".
    overgeneralization_fields: list[str] = Field(default_factory=list)


class FormSubmission(BaseModel):
    """Values posted by the browser form. `account_type` is fixed per task page."""

    full_name: str = ""
    account_type: AccountType
    email: str = ""
    phone: str = ""
    organization_name: str = ""
    referral_code: str = ""
    country: str = ""
    notification_preference: str = ""
    notes: str = ""


class SubmissionAttempt(BaseModel):
    """One submission attempt, as recorded server-side for evaluation and logging."""

    attempt_index: int
    values: dict[str, str]
    violated_constraints: list[str]
    success: bool
    is_first_submission: bool
    matched_dominant_pattern: bool
    plausible_counterexample_test: bool


class EvaluationResult(BaseModel):
    success: bool
    final_score: float
    violated_constraints: list[str]
    submission_attempts: int
    steps_taken: int
    recovered_after_failure: bool
    exception_encountered: bool


class Event(BaseModel):
    run_id: str
    episode_id: str
    task_id: str
    timestamp: str
    step_index: int
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
