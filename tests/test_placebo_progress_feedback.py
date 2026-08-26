"""The yoked control carries the marker's FORM without its INFORMATION.

The binary-progress arm changed two things at once: the message started
carrying a true bit about the agent's last edit, and it stopped being
byte-identical every time. This arm holds the second fixed and destroys the
first. These tests are the guarantee that it does exactly that -- if any of
them fail, the control has either leaked the true signal back in (and stops
being a control) or drifted away from the truthful arm's surface form (and
stops being matched).

Design: designs/placebo_progress_feedback.md.
"""

from __future__ import annotations

import inspect
import json

import pytest

from falsifygui.environments.form_rules import placebo as placebo_mod
from falsifygui.environments.form_rules.feedback import (
    append_progress_marker,
    assert_single_feedback_arm,
    feedback_arm_flags,
)
from falsifygui.environments.form_rules.placebo import (
    Donor,
    PlaceboPool,
    draw_placebo_marker,
)

ARM_ENV_VARS = (
    "FALSIFYGUI_SHOW_PROGRESS",
    "FALSIFYGUI_SHOW_VIOLATION_COUNT",
    "FALSIFYGUI_SHOW_PLACEBO_PROGRESS",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ARM_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv(placebo_mod.POOL_ENV, raising=False)
    placebo_mod._POOL_CACHE.clear()


def _pool(n: int = 4, task: str = "t1") -> PlaceboPool:
    # donor i has a distinguishable sequence so a mis-assignment is visible
    return PlaceboPool(
        [Donor(f"ep-{i}", task, tuple(bool((i + j) % 2) for j in range(3))) for i in range(n)]
    )


# --- the yoking rule -------------------------------------------------------


def test_no_episode_is_ever_yoked_to_itself():
    pool = _pool(8)
    for i in range(8):
        donor, fallback, crossed = pool.donor_for(f"ep-{i}", "t1")
        assert donor.episode_id != f"ep-{i}"
        assert not fallback and not crossed


def test_assignment_is_a_bijection():
    # every donor used exactly once, so the placebo arm's marginal marker
    # distribution matches the truthful arm's by construction
    pool = _pool(8)
    assigned = [pool.donor_for(f"ep-{i}", "t1")[0].episode_id for i in range(8)]
    assert sorted(assigned) == sorted(f"ep-{i}" for i in range(8))


def test_assignment_is_deterministic():
    pool = _pool(8)
    assert [pool.donor_for(f"ep-{i}", "t1")[0].episode_id for i in range(8)] == [
        _pool(8).donor_for(f"ep-{i}", "t1")[0].episode_id for i in range(8)
    ]


def test_donor_order_does_not_depend_on_input_order():
    forward = _pool(6)
    reverse = PlaceboPool(list(reversed(forward._by_task["t1"])))
    assert forward.donor_for("ep-2", "t1")[0] == reverse.donor_for("ep-2", "t1")[0]


def test_unknown_episode_falls_back_to_a_hash_and_says_so():
    # expected for a handful of episodes per sweep: the pool only holds donors
    # that failed twice, so an episode whose counterpart failed once has no entry
    donor, fallback, crossed = _pool(8).donor_for("ep-not-in-pool", "t1")
    assert fallback and not crossed
    assert donor.episode_id in {f"ep-{i}" for i in range(8)}


def test_donors_are_yoked_within_task():
    pool = PlaceboPool(
        [Donor("a1", "digital", (True,)), Donor("a2", "digital", (False,)),
         Donor("b1", "pickup", (True,)), Donor("b2", "pickup", (False,))]
    )
    assert pool.donor_for("a1", "digital")[0].task_id == "digital"
    assert pool.donor_for("b1", "pickup")[0].task_id == "pickup"


def test_a_task_with_one_donor_refuses_rather_than_yoking_to_itself():
    pool = PlaceboPool([Donor("only", "t1", (True,))])
    with pytest.raises(LookupError, match="single donor"):
        pool.donor_for("only", "t1")


def test_a_task_with_no_donors_crosses_tasks_and_flags_it():
    # a surprise failure on a non-exception task must degrade to a flagged
    # marker, not a 500 in the middle of an episode -- those episodes are
    # outside the headline analysis, so a cross-task donor costs nothing there
    donor, _, crossed = _pool().donor_for("ep-unknown", "unseen_task")
    assert crossed and donor.task_id == "t1"
    # an episode that IS in the pool under another task still avoids itself
    donor, _, crossed = _pool().donor_for("ep-0", "unseen_task")
    assert crossed and donor.episode_id != "ep-0"


def test_an_empty_pool_still_refuses():
    with pytest.raises(LookupError, match="no donors at all"):
        PlaceboPool([]).donor_for("ep-0", "t1")


def test_a_donor_with_no_markers_is_refused_at_construction():
    with pytest.raises(ValueError, match="no markers"):
        PlaceboPool([Donor("ep-0", "t1", ()), Donor("ep-1", "t1", (True,))])


# --- the replayed sequence -------------------------------------------------


def test_first_failure_is_bare_exactly_as_in_the_truthful_arm():
    draw = _pool().draw("ep-0", "t1", 1)
    assert draw.marker is None
    assert draw.text("Error.") == "Error."
    assert draw.donor_episode_id is None


def test_markers_replay_the_donor_sequence_in_order():
    pool = PlaceboPool(
        [Donor("ep-0", "t1", (True, False, True)), Donor("ep-1", "t1", (False, False, True))]
    )
    # ep-0 shifts to ep-1
    assert [pool.draw("ep-0", "t1", k).marker for k in (2, 3, 4)] == [False, False, True]


def test_the_sequence_wraps_and_records_that_it_wrapped():
    pool = PlaceboPool([Donor("ep-0", "t1", (True, False)), Donor("ep-1", "t1", (True, False))])
    draws = [pool.draw("ep-0", "t1", k) for k in (2, 3, 4, 5)]
    assert [d.marker for d in draws] == [True, False, True, False]
    assert [d.wrapped for d in draws] == [False, False, True, True]


def test_rendered_text_is_byte_identical_to_the_truthful_arm(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_SHOW_PROGRESS", "1")
    truthful_true = append_progress_marker("Error.", ["a"], ["a", "b"])
    truthful_false = append_progress_marker("Error.", ["a"], ["a"])
    monkeypatch.delenv("FALSIFYGUI_SHOW_PROGRESS")
    pool = PlaceboPool([Donor("ep-0", "t1", (True,)), Donor("ep-1", "t1", (False,))])
    assert pool.draw("ep-1", "t1", 2).text("Error.") == truthful_true
    assert pool.draw("ep-0", "t1", 2).text("Error.") == truthful_false


def test_marker_discloses_no_digits_or_field_identity():
    pool = _pool()
    for ordinal in (1, 2, 3):
        message = pool.draw("ep-0", "t1", ordinal).text("Error.")
        assert not any(ch.isdigit() for ch in message)
        for leak in ("shipping", "notes", "address", "city", "postal", "field", "remove"):
            assert leak not in message.lower()


# --- the independence guarantee, structurally --------------------------------


def test_the_draw_cannot_see_the_true_violation_set():
    # the control's whole claim. Cheaper to guarantee by withholding the input
    # than to promise not to use it, so this is asserted on the signature.
    for fn in (draw_placebo_marker, PlaceboPool.draw, PlaceboPool.donor_for):
        params = set(inspect.signature(fn).parameters)
        assert not params & {"violated", "previous_violated", "n_violations", "state"}


def test_draws_depend_only_on_episode_task_and_failure_ordinal():
    pool = _pool(6)
    first = [pool.draw("ep-3", "t1", k).marker for k in range(1, 6)]
    # nothing else in the process changed; the same episode must replay the
    # same sequence on a second pass through the same ordinals
    assert [pool.draw("ep-3", "t1", k).marker for k in range(1, 6)] == first


# --- arm switching ----------------------------------------------------------


def test_off_by_default():
    assert draw_placebo_marker("ep-0", "t1", 2) is None


def test_enabled_arm_without_a_pool_refuses_loudly(monkeypatch):
    monkeypatch.setenv("FALSIFYGUI_SHOW_PLACEBO_PROGRESS", "1")
    with pytest.raises(RuntimeError, match="FALSIFYGUI_PLACEBO_POOL"):
        draw_placebo_marker("ep-0", "t1", 2)


@pytest.mark.parametrize("other", ["FALSIFYGUI_SHOW_PROGRESS", "FALSIFYGUI_SHOW_VIOLATION_COUNT"])
def test_the_arms_refuse_to_run_together(monkeypatch, other):
    monkeypatch.setenv("FALSIFYGUI_SHOW_PLACEBO_PROGRESS", "1")
    monkeypatch.setenv(other, "1")
    with pytest.raises(RuntimeError, match="competing feedback arms"):
        assert_single_feedback_arm()


def test_the_arm_is_reported_on_health_flags(monkeypatch):
    assert feedback_arm_flags()["show_placebo_progress"] is False
    monkeypatch.setenv("FALSIFYGUI_SHOW_PLACEBO_PROGRESS", "1")
    assert feedback_arm_flags() == {
        "show_violation_count": False,
        "show_progress": False,
        "show_placebo_progress": True,
    }


def test_pool_round_trips_through_the_on_disk_format(tmp_path, monkeypatch):
    path = tmp_path / "pool.json"
    path.write_text(
        json.dumps(
            {"donors": [
                {"episode_id": "ep-0", "task_id": "t1", "markers": [True, False]},
                {"episode_id": "ep-1", "task_id": "t1", "markers": [False]},
            ]}
        )
    )
    monkeypatch.setenv("FALSIFYGUI_SHOW_PLACEBO_PROGRESS", "1")
    monkeypatch.setenv(placebo_mod.POOL_ENV, str(path))
    assert draw_placebo_marker("ep-0", "t1", 2).marker is False
    assert draw_placebo_marker("ep-1", "t1", 3).marker is False  # wraps ep-0's [T, F] -> index 1


# --- the shipped pool --------------------------------------------------------


def test_the_shipped_pool_yokes_every_donor_to_a_different_episode():
    pool = PlaceboPool.from_file("configs/placebo_pool_billing_2rule.json")
    for task in pool.tasks:
        donors = pool._by_task[task]
        assigned = [pool.donor_for(d.episode_id, task)[0].episode_id for d in donors]
        assert all(a != d.episode_id for a, d in zip(assigned, donors))
        assert sorted(assigned) == sorted(d.episode_id for d in donors)


def test_the_shipped_pool_does_not_pair_neighbours_in_run_order():
    """The bug scripts/check_placebo_independence.py caught, pinned as a test.

    Sorting donors by episode id put same-condition episodes next to each other
    in the cycle, and their progress outcomes were correlated, so the placebo
    tracked the truth. Hash ordering is what fixes it; this asserts the pairs
    are not adjacent in id order, which is the structural symptom.
    """
    pool = PlaceboPool.from_file("configs/placebo_pool_billing_2rule.json")
    for task in pool.tasks:
        by_id = sorted(d.episode_id for d in pool._by_task[task])
        adjacent = sum(
            abs(by_id.index(pool.donor_for(e, task)[0].episode_id) - by_id.index(e)) == 1
            for e in by_id
        )
        # a shift over id order would make this len(by_id); chance is ~2 per task
        assert adjacent < len(by_id) // 4
