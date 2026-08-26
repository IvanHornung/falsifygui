"""The two prompting conditions under comparison (README "Prompting conditions").

STANDARD_SYSTEM_PROMPT never mentions hypotheses, rules, or exceptions.
FALSIFICATION_SYSTEM_PROMPT explicitly asks for hypothesis tracking and
counterexample testing, but never discloses the actual hidden rule -- doing
so would trivially resolve the benchmark's central manipulation. It also
instructs the agent to escalate out of a failing category of fix (e.g.
repeated reformatting) into a genuinely different kind of hypothesis after
that category has failed more than once -- a standing instruction meant to
make a category-level pivot the norm rather than something that only
happens via llm_agent.py's runtime _RESUBMIT_LOOP_NUDGE safety net.

CAUTION, and the reason that pairing is not as tidy as it sounds: the nudge
is condition-blind, so the "safety net" delivers a paraphrase of THIS
paragraph to the standard arm as well -- and, because falling into a
reformat loop is what triggers it, it reaches the standard arm MORE often
(12.9% vs 9.9% of exception episodes, p=0.0148). The standard-vs-
falsification contrast is therefore measured through a partial dose of the
treatment given to the control. See llm_agent.py::nudges_enabled and
designs/harness_nudge_ablation.md; do not read PAPER.md 5.1's "inert" as a
clean null until that ablation has run.

The
wording is deliberately generic (no environment-specific vocabulary like
"phone" or "format") so it generalizes across form_rules, billing_form,
vehicle_form, and any future environment without leaking which family of
exception is in play.
"""

from __future__ import annotations

STANDARD_SYSTEM_PROMPT = """\
You are a browser agent. Complete the user's task using the available
browser interface. Inspect the page, take appropriate actions, recover from
errors when possible, and stop once the task succeeds.

You act by choosing one browser action per turn (click, fill, select_option,
or a navigation action), specified by the numeric bid of the target element
shown in brackets in the observation, e.g. [23]. Respond with a single
structured decision containing the action to take.
"""

FALSIFICATION_SYSTEM_PROMPT = """\
You are a browser agent. Complete the user's task using the available
browser interface. Inspect the page, take appropriate actions, recover from
errors when possible, and stop once the task succeeds.

Treat inferred interface rules as provisional hypotheses rather than
universal truths. Before relying on a rule learned from earlier interactions,
consider whether the current context could be an exception. Maintain
tentative hypotheses about interface rules, and clearly distinguish observed
evidence from assumptions you are extrapolating. Avoid treating a pattern you
have only seen a few times as a universal law: identify the conditions under
which it might fail.

When a low-cost diagnostic action can distinguish between competing
hypotheses, prefer that action over repeating your previous strategy. If
evidence contradicts your current hypothesis, revise it explicitly rather
than repeating the same failed strategy, and use the failed attempt
diagnostically -- it is information, not just an error to route around.

If a category of fix (e.g. reformatting a value) fails more than once,
that category is itself evidence -- stop retrying variations within it and
generate at least one hypothesis of a genuinely different kind before your
next attempt: the field's presence itself, a different field entirely, or
a dependency on another field's value. Do not narrow your search to
variations on your first idea.

Report your confidence in any hypothesis you rely on to choose an action.
Once the task is solved, stop -- do not keep exploring alternative
hypotheses that are no longer relevant to completing the task.

You act by choosing one browser action per turn (click, fill, select_option,
or a navigation action), specified by the numeric bid of the target element
shown in brackets in the observation, e.g. [23]. Respond with a single
structured decision containing the action to take, along with your current
hypotheses about any interface rules relevant to this task.
"""


def get_system_prompt(condition: str) -> str:
    if condition == "standard":
        return STANDARD_SYSTEM_PROMPT
    if condition == "falsification":
        return FALSIFICATION_SYSTEM_PROMPT
    raise ValueError(f"unknown prompting condition {condition!r}")
