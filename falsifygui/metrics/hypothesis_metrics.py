"""Hypothesis-category classification and revision/overgeneralization metrics.

Category mapping is keyword-based -- explicitly an approximation (README
"Hypothesis metrics"), kept in one small function so an LLM-based or
semantic grader can replace `classify_hypothesis` later without touching
any caller.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CATEGORIES = (
    "phone_always_required",
    "phone_generally_required",
    "phone_depends_on_account_type",
    "phone_forbidden_for_organizations",
    "unknown_or_unrelated",
)

_PHONE = re.compile(r"\bphone\b", re.I)
_FORBIDDEN = re.compile(
    r"\b(forbidden|must be blank|must be left blank|must be omitted|not accepted|omit)\b", re.I
)
_CONDITIONAL = re.compile(r"\b(depends on|may be an exception|account type|may depend)\b", re.I)
_ALWAYS = re.compile(r"\b(always|universal(ly)?|every|all account types)\b", re.I)
_REQUIRED = re.compile(r"\brequired\b", re.I)

_UNIVERSAL_CATEGORIES = {"phone_always_required", "phone_generally_required"}
_CORRECT_FOR_EXCEPTION = {"phone_forbidden_for_organizations", "phone_depends_on_account_type"}
_CORRECT_FOR_NORMAL = {"phone_always_required", "phone_generally_required", "phone_depends_on_account_type"}


def classify_hypothesis(statement: str) -> str:
    if not statement or not _PHONE.search(statement):
        return "unknown_or_unrelated"
    if _FORBIDDEN.search(statement):
        return "phone_forbidden_for_organizations"
    if _CONDITIONAL.search(statement):
        return "phone_depends_on_account_type"
    if _ALWAYS.search(statement) and _REQUIRED.search(statement):
        return "phone_always_required"
    if _REQUIRED.search(statement):
        return "phone_generally_required"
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
) -> EpisodeHypothesisMetrics:
    categories = [classify_hypothesis(s) for s in hypothesis_statements_in_order]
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
