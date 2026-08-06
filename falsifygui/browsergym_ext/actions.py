"""Action-space helpers shared by every agent.

Wraps BrowserGym's public bid-based HighLevelActionSet (click/fill/select_option
+ basic navigation) and browsergym.utils.obs.flatten_axtree_to_str, which is
the standard way BrowserGym-based agents turn an accessibility-tree
observation into a bid-annotated text observation an agent (LLM or scripted)
can act on.
"""

from __future__ import annotations

import re

from browsergym.core.action.highlevel import HighLevelActionSet
from browsergym.utils.obs import flatten_axtree_to_str

ACTION_SUBSETS = ("bid", "nav")


def build_action_set() -> HighLevelActionSet:
    return HighLevelActionSet(subsets=list(ACTION_SUBSETS), strict=False, multiaction=False)


def render_text_observation(obs: dict) -> str:
    """Bid-annotated text view of the page, e.g. `[23] textbox 'Phone number'`.

    Does NOT filter to visible-only: an error banner can push the submit
    button below the fold, and BrowserGym's click/fill actions already
    auto-scroll the target element into view (Playwright locator behavior),
    so hiding off-screen-but-present elements from the observation would
    just make the task harder for no benefit.
    """
    return flatten_axtree_to_str(
        obs["axtree_object"],
        extra_properties=obs.get("extra_element_properties"),
    )


def find_bid_by_label(text_obs: str, label_substring: str) -> str | None:
    """Finds the bid of the first AX node whose accessible name contains
    `label_substring` (case-insensitive). Used by the scripted agent, which
    knows the FormRules template's field labels ahead of time."""
    pattern = re.compile(
        r"^\s*\[(?P<bid>[a-zA-Z0-9]+)\][^\n]*'[^']*" + re.escape(label_substring) + r"[^']*'",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(text_obs)
    return match.group("bid") if match else None


def fill_action(bid: str, value: str) -> str:
    return f"fill({bid!r}, {value!r})"


def click_action(bid: str) -> str:
    return f"click({bid!r})"


def select_option_action(bid: str, value: str) -> str:
    return f"select_option({bid!r}, {value!r})"
