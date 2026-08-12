"""Regression test for a real failure observed running the LLM agent against
gpt-4o-mini: it emitted `click(45)` (a bare int bid) instead of `click('45')`
on every step of every task, which BrowserGym rejects at execution time
(`ValueError: expected a string, got 45`) -- and because the page never
changed, it kept repeating the identical broken action until max_steps.
AgentAction._quote_bare_numeric_bid repairs this class of mistake."""

from falsifygui.agents.base import AgentAction


def test_bare_numeric_bid_is_quoted_for_click():
    assert AgentAction(action="click(45)").action == "click('45')"


def test_bare_numeric_bid_is_quoted_for_fill_first_arg_only():
    assert AgentAction(action="fill(12, 'Jordan Reyes')").action == "fill('12', 'Jordan Reyes')"


def test_already_quoted_bid_is_left_alone():
    assert AgentAction(action="click('45')").action == "click('45')"


def test_select_option_bare_bid_is_quoted():
    assert AgentAction(action="select_option(9, 'email')").action == "select_option('9', 'email')"


def test_non_bid_function_with_numeric_args_is_left_alone():
    # scroll_at(x, y) takes real coordinates, not a bid -- must not be touched
    assert AgentAction(action="scroll_at(100, 200)").action == "scroll_at(100, 200)"


def test_noop_and_other_zero_arg_actions_are_left_alone():
    assert AgentAction(action="noop()").action == "noop()"
