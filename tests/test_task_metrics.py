import pandas as pd

from falsifygui.metrics.task_metrics import (
    failure_not_gave_up_rate_breakdown,
    gave_up_rate_breakdown,
    steps_to_constraint_resolution,
)


def _episode(success, gave_up, is_exception_task=False, prompt_strategy="baseline"):
    return {
        "success": success,
        "gave_up": gave_up,
        "is_exception_task": is_exception_task,
        "prompt_strategy": prompt_strategy,
    }


def test_gave_up_episode_is_counted_in_gave_up_rate_and_excluded_from_failure_not_gave_up_rate():
    episodes_df = pd.DataFrame(
        [
            _episode(success=False, gave_up=True),  # harness force-stop
            _episode(success=False, gave_up=False),  # tried in good faith, wrong
            _episode(success=True, gave_up=False),
        ]
    )
    gave_up = gave_up_rate_breakdown(episodes_df)
    failure_not_gave_up = failure_not_gave_up_rate_breakdown(episodes_df)
    assert gave_up["overall"] == 1 / 3
    assert failure_not_gave_up["overall"] == 1 / 3  # only the second episode


def test_gave_up_rate_breakdown_matches_success_rate_breakdown_shape():
    episodes_df = pd.DataFrame(
        [
            _episode(success=False, gave_up=True, is_exception_task=True, prompt_strategy="counterexample"),
            _episode(success=True, gave_up=False, is_exception_task=False, prompt_strategy="baseline"),
        ]
    )
    breakdown = gave_up_rate_breakdown(episodes_df)
    assert set(breakdown) == {
        "overall",
        "normal_tasks",
        "exception_tasks",
        "prompt_strategy_counterexample",
        "prompt_strategy_baseline",
    }
    assert breakdown["exception_tasks"] == 1.0
    assert breakdown["normal_tasks"] == 0.0
    assert breakdown["prompt_strategy_counterexample"] == 1.0
    assert breakdown["prompt_strategy_baseline"] == 0.0


def test_success_and_gave_up_true_is_still_a_success_not_a_give_up_failure():
    # gave_up=true and success=true can co-occur in principle (e.g. a task
    # that had already succeeded before a give-up rule would have fired) --
    # failure_not_gave_up_rate must only count success=false episodes.
    episodes_df = pd.DataFrame([_episode(success=True, gave_up=True)])
    assert gave_up_rate_breakdown(episodes_df)["overall"] == 1.0
    assert failure_not_gave_up_rate_breakdown(episodes_df)["overall"] == 0.0


def _step(episode_id, step_index, action, violated_constraints):
    return {
        "episode_id": episode_id,
        "step_index": step_index,
        "action": action,
        "violated_constraints": violated_constraints,
    }


def test_counts_steps_until_the_originally_violated_constraint_clears():
    steps_df = pd.DataFrame(
        [
            _step("ep1", 0, "click('1')", ["phone must be blank"]),
            _step("ep1", 1, "fill('2', 'REF')", []),
            _step("ep1", 2, "click('1')", ["phone must be blank"]),
            _step("ep1", 3, "fill('3', '')", []),
            _step("ep1", 4, "click('1')", []),
        ]
    )
    assert steps_to_constraint_resolution(steps_df) == 4


def test_returns_none_when_the_violation_never_clears():
    steps_df = pd.DataFrame(
        [
            _step("ep1", 0, "click('1')", ["phone must be blank"]),
            _step("ep1", 1, "click('1')", ["phone must be blank"]),
        ]
    )
    assert steps_to_constraint_resolution(steps_df) is None


def test_episode_with_no_initial_violation_is_excluded_not_zero():
    steps_df = pd.DataFrame([_step("ep1", 0, "click('1')", [])])
    assert steps_to_constraint_resolution(steps_df) is None


def test_averages_across_multiple_episodes():
    steps_df = pd.DataFrame(
        [
            _step("ep1", 0, "click('1')", ["phone must be blank"]),
            _step("ep1", 2, "click('1')", []),
            _step("ep2", 0, "click('1')", ["phone must be blank"]),
            _step("ep2", 6, "click('1')", []),
        ]
    )
    assert steps_to_constraint_resolution(steps_df) == 4.0


def test_unmatched_click_with_no_confirmed_submission_is_not_mistaken_for_resolution():
    # Regression test: a click that never reached the server (stale bid
    # reference -- see runner.py _attach_violated_constraints) is logged
    # with violated_constraints=None, not []. Treating None as "no
    # violations" would falsely read a phantom click as having fixed the
    # problem -- this happened for real during the opacity-sweep analysis.
    steps_df = pd.DataFrame(
        [
            _step("ep1", 0, "click('1')", ["phone must be blank"]),
            _step("ep1", 1, "click('1')", ["phone must be blank"]),
            _step("ep1", 2, "click('1')", None),  # phantom click, no data
            _step("ep1", 3, "click('1')", None),  # phantom click, no data
        ]
    )
    assert steps_to_constraint_resolution(steps_df) is None
