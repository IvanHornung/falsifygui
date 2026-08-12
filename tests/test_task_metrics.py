import pandas as pd

from falsifygui.metrics.task_metrics import steps_to_constraint_resolution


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
