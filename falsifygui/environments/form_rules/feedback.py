"""Graded-opacity feedback messages for constraint-violation failures.

Builds an ordered 0-9 "opacity" scale of error messages from a single
violated `FieldConstraint`, generic over field name and operator (not
hardcoded to any one task's vocabulary), so any `forbidden(_if)` /
`required(_if)` exception family gets the same graded-disclosure ladder for
free (see README "Adding a new exception family").

A full disclosure contains exactly 4 atomic facts about the rule:
  FIELD  -- which field is at fault
  COND   -- the scoping condition, if any (e.g. "for organization accounts")
  RULE   -- the explicit rule-type word (forbidden / required)
  ACTION -- the corrective instruction (e.g. "remove it and resubmit")
That's 3-4 facts, not 10, so the ladder is NOT "one new fact per level" for
all 10 rungs -- levels 0-4 remove exactly one fact each (verified per
operator family below), and levels 4-9 all disclose *zero* facts, varying
only in surface vagueness/register, not information content. Treat opacity
5-9 as one "no facts" tier for analysis purposes, not five further steps
down a gradient.

Per-operator fact matrix (specific[i] = level i, i in 0..4):

  forbidden / forbidden_if:
    0: FIELD+COND+RULE+ACTION  "Remove the X field and resubmit for Y -- it is forbidden."
    1: FIELD+COND+ACTION       "The X must be removed for Y before you resubmit."
    2: FIELD+COND              "The X must be left blank for Y."
    3: FIELD                   "X is not accepted."
    4: (none)                  "There is an issue with your submission."

  required / required_if: same shape, RULE/ACTION reworded for "add a value"
  instead of "remove it".

  equals / not_equals (no natural "remove it" framing -- there is no RULE
  word for "value must differ", so this family only has 3 facts, not 4):
    0: FIELD+COND+ACTION  "The X field has an unacceptable value for Y -- change it and resubmit."
    1: FIELD+COND+ACTION  (identical to 0 -- register-only restatement, not a
       fact drop; documented here rather than silently collapsing two rungs)
    2: FIELD+COND         "The X field has an unacceptable value for Y."
    3: FIELD              "X has an unacceptable value."
    4: (none)             "There is an issue with your submission."

No level, at any opacity, may name or rule out a specific action an agent
might take (e.g. "this is not a formatting issue") -- that would be
meta-knowledge about failure modes bleeding into the environment text
itself, not information about the rule, and would silently advantage
whichever condition/opacity level happens to pre-empt the agent's actual
confusion. Facts only.

The fact checklist above (FIELD/COND/RULE/ACTION) doesn't catch every way a
"zero fact" message can still narrow the space of plausible causes. Level 4's
text was originally "...one of the submitted fields," which scores 0 on the
checklist but still rules out non-field causes (server error, auth, rate
limit) -- a real narrowing effect the checklist misses. Rewritten to "There
is an issue with your submission," which rules out nothing extra either.
Keep level 4 (and any environment's generic_tail[0], i.e. level 5) free of
category words like "fields," not just free of named facts.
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

    _NO_FACTS = "There is an issue with your submission."

    if constraint.operator in ("forbidden", "forbidden_if"):
        specific = (
            # FIELD+COND+RULE+ACTION
            f"Remove the {label} field and resubmit{condition_text} -- it is forbidden.",
            # FIELD+COND+ACTION
            f"The {label} must be removed{condition_text} before you resubmit.",
            f"The {label} must be left blank{condition_text}.",  # FIELD+COND
            f"{label.capitalize()} is not accepted.",  # FIELD
            _NO_FACTS,
        )
    elif constraint.operator in ("required", "required_if"):
        specific = (
            # FIELD+COND+RULE+ACTION
            f"Add a value to the {label} field and resubmit{condition_text} -- it is required.",
            # FIELD+COND+ACTION
            f"You must add a value to the {label} field{condition_text} before you resubmit.",
            f"The {label} must be provided{condition_text}.",  # FIELD+COND
            f"{label.capitalize()} is required.",  # FIELD
            _NO_FACTS,
        )
    else:
        # equals / not_equals: no natural "forbidden"/"required" framing, so
        # this family only has 3 facts (FIELD, COND, ACTION), not 4 -- levels
        # 0 and 1 are an intentional register-only restatement of the same
        # facts (see module docstring), not a fabricated 4th fact.
        specific = (
            # FIELD+COND+ACTION, then an intentional register-only restatement
            f"The {label} field has an unacceptable value{condition_text} -- change it and resubmit.",
            f"The {label} field has an unacceptable value{condition_text} -- change it and resubmit.",
            f"The {label} field has an unacceptable value{condition_text}.",  # FIELD+COND
            f"{label.capitalize()} has an unacceptable value.",  # FIELD
            _NO_FACTS,
        )

    ladder = specific + (generic_tail or _GENERIC_TAIL)
    return ladder[opacity]
