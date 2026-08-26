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

# Two families of phrasing mean "this field must carry no value":
#
#   (a) rule vocabulary -- the agent states the constraint directly
#       ("must be blank", "is not accepted", "forbidden").
#   (b) edit vocabulary -- the agent states the *repair* instead, which is
#       how models overwhelmingly phrase it in practice ("clearing the
#       license plate will let it submit", "with the plate cleared...").
#
# Only (a) was matched originally. Measured 2026-08-20 against the isolation-1
# vehicle_form sweeps: 218/888 grok and 180/1749 deepseek statements scored
# "unknown_or_unrelated" while naming the field AND an emptying edit -- i.e.
# the classifier's headline "~2% of hypotheses are correct" was low by well
# over an order of magnitude. Worse for any cross-model claim, the miss rate
# differed by model (24.5% vs 10.3%), so the error was confounded with the
# very comparison the metric was being used to make.
_FORBIDDEN_RULE = (
    r"forbidden|forbids|must be blank|must be left blank|must be omitted|not accepted|omit"
    r"|should not have|must not have|should not be provided|not allowed|not be assigned"
    # Added after the billing_form/form_rules validation (2026-08-20): the
    # original list was written from vehicle_form transcripts and missed the
    # phrasings other environments favour. "not expected" alone accounted for
    # both of the billing episodes that were SOLVED while the classifier
    # credited no correct hypothesis -- the tell that first exposed the gap.
    r"|not expected|not needed|n[o']t required|must be absent|should be absent"
    r"|presence of [^.]{0,40}(?:causes|triggers|results in)"
)
_FORBIDDEN_EDIT = (
    r"clear(?:ing|ed|s)?|blank(?:ing|ed)?|empt(?:y|ied)|remov(?:e|ing|ed|al)"
    r"|delet(?:e|ing|ed)|erase[ds]?|leav(?:e|ing) (?:it |them )?(?:out|blank|empty)"
)
_FORBIDDEN = re.compile(rf"\b({_FORBIDDEN_RULE}|{_FORBIDDEN_EDIT})\b", re.I)

# Edit vocabulary alone is ambiguous in a way rule vocabulary is not: an agent
# that already *tried* clearing the field and is reporting the attempt failed
# ("after clearing the plate it still fails, so something else is wrong") is
# stating the opposite belief while using the same words. Rule vocabulary is
# an assertion about the world and needs no such guard; edit vocabulary does.
# Without this, fixing the false negatives above would just trade them for
# false positives on exactly the episodes where the agent rejected the
# correct hypothesis -- inflating the metric instead of correcting it.
_REFUTED = re.compile(
    r"\b(still (?:fail|fails|failed|failing|persist|persists|not)|did ?n[o']t (?:work|help|resolve|clear|fix)"
    r"|insufficient|no effect|does ?n[o']t (?:help|resolve|work)|not resolve[d]?|unchanged"
    r"|deeper issue|different root cause|another field|something else)\b",
    re.I,
)

# "clear/remove" also collocates with the *error banner* rather than the
# field ("submitting will clear the error", "to remove the warning"), and
# with restoring a value rather than emptying one. Those are not the
# forbidden-field belief. Stripped before the edit vocabulary is applied so
# the surviving matches are edits to the field itself.
_CLEARS_THE_ERROR = re.compile(
    r"\b(clear(?:s|ing|ed)?|remov(?:e|es|ing|ed)|resolv(?:e|es|ing|ed)|fix(?:es|ing|ed)?)\s+"
    r"(?:the\s+|this\s+|that\s+|any\s+)?"
    r"(error|alert|warning|validation|message|banner|issue|problem)\b",
    re.I,
)

# The same verbs also cover REFORMATTING a value rather than emptying the
# field -- "removing the spaces from the phone number will fix it", "strip the
# dashes" -- where the agent plainly believes the field is still required. In
# the 2026-08-20 form_rules validation every one of the 17 false positives was
# this class, and it was not uniform across conditions (13/44 of standard's
# positives vs 4/31 of falsification's), i.e. the error sat on the exact axis
# the metric is used to compare. Stripped alongside the error-banner
# collocations before edit vocabulary is read.
_REFORMATS_THE_VALUE = re.compile(
    r"\b(?:clear(?:s|ing|ed)?|remov(?:e|es|ing|ed)|strip(?:s|ping|ped)?|delet(?:e|es|ing|ed))\s+"
    r"(?:the\s+|any\s+|all\s+)?"
    r"(spaces?|whitespace|dashes|hyphens|dots|periods|parentheses|brackets|formatting"
    r"|special characters|non-numeric characters|country code|prefix|separators?)\b",
    re.I,
)
_RESTORED = re.compile(r"\brestor(?:e|es|ing|ed)\b", re.I)

# "submitted directly WITHOUT clearing the fields" asserts the opposite of the
# forbidden belief using the forbidden vocabulary. Cheap to miss and cheap to
# guard; found as a minor shared failure mode across all three environments.
_NEGATED_EDIT = re.compile(
    r"\bwithout\s+(?:first\s+|ever\s+)?"
    r"(?:clear(?:ing)?|remov(?:ing|al)|blank(?:ing)?|empty(?:ing)?|delet(?:ing)?|omitting)\b",
    re.I,
)
# The only environment-flavoured alternative here used to be "account type",
# which is form_rules vocabulary. billing_form conditions on delivery method /
# order type and vehicle_form on registration type, so conditional statements
# in those environments fell through to unknown_or_unrelated -- 9 of 20
# billing false negatives in the 2026-08-20 validation. Kept as an explicit
# list of the three environments' condition nouns rather than something
# open-ended, so adding an environment is a visible edit here rather than a
# silent miss.
_CONDITION_NOUNS = (
    r"account type|delivery method|order type|registration type|vehicle status|account category"
)
_CONDITIONAL = re.compile(
    rf"\b(depends on|may be an exception|may depend|conditional|{_CONDITION_NOUNS})\b", re.I
)
_ALWAYS = re.compile(
    rf"\b(always|universal(ly)?|every|all cases|all (?:{_CONDITION_NOUNS})s?)\b", re.I
)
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
    # Rule vocabulary asserts the constraint outright and stands even
    # alongside a report of failure; edit vocabulary is contextual, so it is
    # read only after "clear the error"-style collocations are removed, and
    # only when the agent isn't simultaneously reporting the edit didn't work.
    if re.search(rf"\b({_FORBIDDEN_RULE})\b", statement, re.I):
        return "field_forbidden_under_condition"
    field_edits = _REFORMATS_THE_VALUE.sub(" ", _CLEARS_THE_ERROR.sub(" ", statement))
    if (
        re.search(rf"\b({_FORBIDDEN_EDIT})\b", field_edits, re.I)
        and not _REFUTED.search(statement)
        and not _NEGATED_EDIT.search(statement)
        # An agent that put the value BACK does not believe the field must be
        # blank, whatever else it says it cleared. Needed as its own guard
        # rather than a strip, because these statements usually pair the
        # restore with clearing some *other* field ("after restoring the
        # original phone and clearing referral..."), and that second verb
        # still matches the edit vocabulary next to the target field's name.
        and not _RESTORED.search(statement)
    ):
        return "field_forbidden_under_condition"
    # A universal claim is checked BEFORE the conditional one, because the two
    # patterns overlap on exactly the phrasing that distinguishes them: "a
    # phone number is always required for every account type" is a universal
    # assertion, but it contains the condition noun ("account type") and so
    # matched _CONDITIONAL first -- scoring the naive overgeneralized rule as
    # the correct conditional one, the single worst direction for this metric
    # to err in. The bug predates the condition-noun generalization (the
    # original _CONDITIONAL already listed "account type"); widening that list
    # to the other environments' nouns is what made it reachable everywhere.
    if _ALWAYS.search(statement) and _REQUIRED.search(statement):
        return "field_always_required"
    if _CONDITIONAL.search(statement):
        return "field_depends_on_condition"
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
