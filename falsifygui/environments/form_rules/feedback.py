"""Graded-opacity feedback messages for constraint-violation failures.

Builds an ordered 0-9 "opacity" scale of error messages from a single
violated `FieldConstraint`, generic over field name and operator (not
hardcoded to any one task's vocabulary), so any `forbidden(_if)` /
`required(_if)` exception family gets the same graded-disclosure ladder for
free (see README "Adding a new exception family").

Level 9 discloses nothing beyond "something failed"; level 0 states the
exact field, the condition it depends on, and the fix. Each step down adds
exactly one additional fact, so "opacity" is literally "9 minus number of
facts disclosed" rather than a subjective judgment call -- see the
experiment design discussion this was built for.
"""

from __future__ import annotations

from .schemas import FieldConstraint

MIN_OPACITY = 0
MAX_OPACITY = 9

_FIELD_LABELS = {
    "full_name": "full name",
    "email": "email address",
    "phone": "phone number",
    "organization_name": "organization name",
    "referral_code": "referral code",
    "country": "country",
    "notification_preference": "notification preference",
    "notes": "notes",
}

_GENERIC_TAIL = (
    "This profile could not be created with the supplied contact configuration.",
    "This profile could not be created with the supplied information.",
    "This request could not be processed.",
    "Submission failed.",
    "Error.",
)


def _field_label(field: str) -> str:
    return _FIELD_LABELS.get(field, field.replace("_", " "))


def _condition_text(constraint: FieldConstraint) -> str:
    if not constraint.condition:
        return ""
    field = constraint.condition.get("field", "")
    expected = constraint.condition.get("equals", "")
    if field == "account_type":
        return f" for {expected} accounts"
    # Generic fallback for any other discriminator field (delivery_method,
    # vehicle_status, ...): human-readable snake_case rather than leaking the
    # raw internal field/value tokens verbatim into agent-facing text.
    field_label = field.replace("_", " ")
    value_label = str(expected).replace("_", " ")
    return f" when {field_label} is {value_label!r}"


def graded_feedback_message(
    constraint: FieldConstraint, opacity: int, generic_tail: tuple[str, ...] | None = None
) -> str:
    """Renders the error message for `constraint` at the given opacity level.

    `opacity` is clamped to [MIN_OPACITY, MAX_OPACITY] (0 = fully explicit,
    9 = "Error.") so an out-of-range config value degrades rather than
    raising mid-episode. `generic_tail` overrides the 5 most-opaque rungs
    (indices 5-9) -- defaults to the FormRules-flavored `_GENERIC_TAIL`, but
    another environment can pass its own so "This profile could not be
    created..." doesn't leak onto a form that isn't about profiles.
    """
    opacity = max(MIN_OPACITY, min(MAX_OPACITY, opacity))
    label = _field_label(constraint.field)
    condition_text = _condition_text(constraint)

    if constraint.operator in ("forbidden", "forbidden_if"):
        specific = (
            f"Remove the {label} field and resubmit{condition_text} -- it is forbidden.",
            f"The {label} must be left blank{condition_text} -- this is not a formatting "
            "issue, remove the value entirely.",
            f"The {label} must be left blank{condition_text}.",
            f"{label.capitalize()} is not accepted{condition_text}.",
            f"There is an issue with the {label} field.",
        )
    elif constraint.operator in ("required", "required_if"):
        specific = (
            f"Add a value to the {label} field and resubmit{condition_text} -- it is required.",
            f"The {label} must be provided{condition_text} -- it cannot be left blank.",
            f"The {label} must be provided{condition_text}.",
            f"{label.capitalize()} is required{condition_text}.",
            f"There is an issue with the {label} field.",
        )
    else:
        # equals / not_equals: no natural "remove it" framing, so the two
        # most-explicit rungs collapse to one fact ("this field's value is
        # wrong") rather than fabricating a distinction that doesn't exist.
        specific = (
            f"The {label} field has an unacceptable value{condition_text} -- change it and resubmit.",
            f"The {label} field has an unacceptable value{condition_text} -- change it and resubmit.",
            f"The {label} field has an unacceptable value{condition_text}.",
            f"{label.capitalize()} has an unacceptable value{condition_text}.",
            f"There is an issue with the {label} field.",
        )

    ladder = specific + (generic_tail or _GENERIC_TAIL)
    return ladder[opacity]
