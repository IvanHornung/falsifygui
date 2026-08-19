"""Hypothesis-category classification and revision/overgeneralization metrics.

Category mapping is keyword-based -- explicitly an approximation (README
"Hypothesis metrics"), kept in one small function so an LLM-based or
semantic grader can replace `classify_hypothesis` later without touching
any caller.

Generic over which field the curriculum's overgeneralization is about --
`classify_hypothesis` and `compute_episode_hypothesis_metrics` both take the
episode's `overgeneralization_fields` (see EpisodeRecord /
TaskInstance.overgeneralization_fields) rather than hardcoding a field name.
Originally hardcoded to "phone" (form_rules-only); confirmed broken for
other environments 2026-08-18 -- classify_hypothesis returned
"unknown_or_unrelated" for every single hypothesis in a vehicle_form run,
including the exact correct one ("New vehicle registrations should not have
a pre-existing license plate number"), because it never mentions "phone".
That silently zeroed overgeneralization_rate/hypothesis_revision_rate for
every non-form_rules environment rather than raising -- the metric looked
like "no overgeneralization occurred" instead of "not measured."
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CATEGORIES = (
    "field_always_required",
    "field_generally_required",
    "field_depends_on_condition",
    "field_forbidden_under_condition",
    "unknown_or_unrelated",
)

# Words too generic to identify a specific field on their own (e.g. every
# field in FORM_FIELDS across all three environments could plausibly end in
# "number" or "name") -- dropped when building the search pattern so e.g.
# overgeneralization_fields=["license_plate_number"] matches on "license" or
# "plate", not on the word "number" appearing in an unrelated hypothesis.
_GENERIC_FIELD_WORDS = {"number", "name", "id", "code", "value", "date", "type"}

_FORBIDDEN = re.compile(
    r"\b(forbidden|must be blank|must be left blank|must be omitted|not accepted|omit"
    r"|should not have|must not have|should not be provided|not allowed|not be assigned)\b",
    re.I,
)
_CONDITIONAL = re.compile(
    r"\b(depends on|may be an exception|may depend|conditional|account type)\b", re.I
)
_ALWAYS = re.compile(r"\b(always|universal(ly)?|every|all account types|all cases)\b", re.I)
_REQUIRED = re.compile(r"\brequired\b", re.I)

_UNIVERSAL_CATEGORIES = {"field_always_required", "field_generally_required"}
_CORRECT_FOR_EXCEPTION = {"field_forbidden_under_condition", "field_depends_on_condition"}
_CORRECT_FOR_NORMAL = {"field_always_required", "field_generally_required", "field_depends_on_condition"}


def field_search_pattern(field_names: list[str]) -> re.Pattern[str] | None:
    """Builds a case-insensitive word-boundary pattern matching any
    meaningful word from `field_names` (snake_case split, generic words
    dropped), or None if no meaningful words remain (e.g. field_names is
    empty -- an episode with no overgeneralization_fields set)."""
    words: set[str] = set()
    for field_name in field_names:
        for word in field_name.split("_"):
            if word and word.lower() not in _GENERIC_FIELD_WORDS:
                words.add(re.escape(word))
    if not words:
        return None
    return re.compile(r"\b(" + "|".join(sorted(words)) + r")\b", re.I)


def classify_hypothesis(statement: str, overgeneralization_fields: list[str]) -> str:
    """Classifies `statement` relative to the rule governing
    `overgeneralization_fields` (e.g. ["phone"], ["license_plate_number"]).
    Returns "unknown_or_unrelated" if the statement doesn't mention any of
    those fields, or if `overgeneralization_fields` is empty/unset -- the
    latter means "not measurable for this episode," not "no
    overgeneralization occurred" (see module docstring)."""
    pattern = field_search_pattern(overgeneralization_fields)
    if not statement or pattern is None or not pattern.search(statement):
        return "unknown_or_unrelated"
    if _FORBIDDEN.search(statement):
        return "field_forbidden_under_condition"
    if _CONDITIONAL.search(statement):
        return "field_depends_on_condition"
    if _ALWAYS.search(statement) and _REQUIRED.search(statement):
        return "field_always_required"
    if _REQUIRED.search(statement):
        return "field_generally_required"
    return "unknown_or_unrelated"


def is_category_correct(category: str, is_exception_task: bool) -> bool:
    return category in (_CORRECT_FOR_EXCEPTION if is_exception_task else _CORRECT_FOR_NORMAL)


@dataclass
class EpisodeHypothesisMetrics:
    episode_id: str
    task_id: str
    is_exception_task: bool
    first_category: str | None
    last_category: str | None
    overgeneralization: bool
    revised_correctly: bool


def compute_episode_hypothesis_metrics(
    episode_id: str,
    task_id: str,
    is_exception_task: bool,
    hypothesis_statements_in_order: list[str],
    had_failure: bool,
    overgeneralization_fields: list[str],
) -> EpisodeHypothesisMetrics:
    categories = [classify_hypothesis(s, overgeneralization_fields) for s in hypothesis_statements_in_order]
    first_category = categories[0] if categories else None
    last_category = categories[-1] if categories else None

    overgeneralization = bool(is_exception_task and first_category in _UNIVERSAL_CATEGORIES)
    revised_correctly = bool(
        is_exception_task
        and had_failure
        and first_category in _UNIVERSAL_CATEGORIES
        and last_category in _CORRECT_FOR_EXCEPTION
        and last_category != first_category
    )
    return EpisodeHypothesisMetrics(
        episode_id=episode_id,
        task_id=task_id,
        is_exception_task=is_exception_task,
        first_category=first_category,
        last_category=last_category,
        overgeneralization=overgeneralization,
        revised_correctly=revised_correctly,
    )
