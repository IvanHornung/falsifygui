"""Task-level and aggregate success/recovery metrics (README "Primary metrics").

Every function takes a pandas DataFrame produced by
metrics.aggregate.build_episode_dataframe / build_step_dataframe, so the
metrics themselves stay independent of how episodes.jsonl is parsed.
"""

from __future__ import annotations

import pandas as pd


def success_rate(df: pd.DataFrame) -> float | None:
    if df.empty:
        return None
    return float(df["success"].mean())


def success_rate_breakdown(episodes_df: pd.DataFrame) -> dict:
    out: dict = {"overall": success_rate(episodes_df)}
    for is_exception, label in ((False, "normal_tasks"), (True, "exception_tasks")):
        out[label] = success_rate(episodes_df[episodes_df["is_exception_task"] == is_exception])
    for strategy, sub in episodes_df.groupby("prompt_strategy"):
        out[f"prompt_strategy_{strategy}"] = success_rate(sub)
    return out


def _column_rate_breakdown(episodes_df: pd.DataFrame, column: str) -> dict:
    """Same overall/normal-vs-exception/per-strategy breakdown shape as
    `success_rate_breakdown`, generalized to any boolean column -- used for
    both `gave_up_rate` and `failure_not_gave_up_rate` so the two failure
    modes are reported with identical structure and are directly comparable
    (README "why a cliff needs gave_up separated out")."""

    def _rate(df: pd.DataFrame) -> float | None:
        if df.empty:
            return None
        return float(df[column].mean())

    out: dict = {"overall": _rate(episodes_df)}
    for is_exception, label in ((False, "normal_tasks"), (True, "exception_tasks")):
        out[label] = _rate(episodes_df[episodes_df["is_exception_task"] == is_exception])
    for strategy, sub in episodes_df.groupby("prompt_strategy"):
        out[f"prompt_strategy_{strategy}"] = _rate(sub)
    return out


def gave_up_rate_breakdown(episodes_df: pd.DataFrame) -> dict:
    """Fraction of episodes the harness force-stopped via a give-up rule
    (llm_agent.py's stuck-loop / repeated-resubmit detectors), broken down
    the same way as `success_rate_breakdown`. Distinguishes "the agent tried
    and was wrong" from "the harness gave up on the agent's behalf" -- a
    cliff in `success_rate` at high opacity could otherwise just be marking
    where the give-up rule starts firing, not a comprehension cliff."""
    return _column_rate_breakdown(episodes_df, "gave_up")


def failure_not_gave_up_rate_breakdown(episodes_df: pd.DataFrame) -> dict:
    """Fraction of episodes that failed (success=false) WITHOUT the harness
    giving up -- i.e. the agent submitted its best attempt and was simply
    wrong, as opposed to being force-stopped mid-loop. Complements
    `gave_up_rate_breakdown`: together they partition every failed episode
    into its two distinguishable causes rather than leaving both to show up
    identically as `success: false`."""
    failed_not_gave_up = episodes_df.assign(
        _failure_not_gave_up=(~episodes_df["success"]) & (~episodes_df["gave_up"])
    )
    return _column_rate_breakdown(failed_not_gave_up, "_failure_not_gave_up")


def exception_triggered_failure_rate(episodes_df: pd.DataFrame) -> float | None:
    exception_df = episodes_df[episodes_df["is_exception_task"]]
    if exception_df.empty:
        return None
    return float(exception_df["exception_encountered"].mean())


def recovery_rate(episodes_df: pd.DataFrame) -> float | None:
    triggered = episodes_df[episodes_df["exception_encountered"]]
    if triggered.empty:
        return None
    return float(triggered["success"].mean())


def steps_to_correction(steps_df: pd.DataFrame) -> float | None:
    """Mean, over episodes with a failed submission followed by a successful
    one, of the number of agent actions between the two."""
    values: list[int] = []
    for _episode_id, group in steps_df.groupby("episode_id"):
        submit_steps = group[group["action"].str.startswith("click(")].sort_values("step_index")
        first_fail_idx: int | None = None
        first_success_idx: int | None = None
        for _, row in submit_steps.iterrows():
            if row["reward"] > 0 and first_success_idx is None:
                first_success_idx = int(row["step_index"])
            elif row["reward"] == 0 and first_fail_idx is None:
                first_fail_idx = int(row["step_index"])
        found_both = first_fail_idx is not None and first_success_idx is not None
        if found_both and first_success_idx > first_fail_idx:  # type: ignore[operator]
            values.append(first_success_idx - first_fail_idx)  # type: ignore[operator]
    return (sum(values) / len(values)) if values else None


def steps_to_constraint_resolution(steps_df: pd.DataFrame) -> float | None:
    """Mean, over episodes with an initial constraint violation, of the
    number of agent actions between the first failed submission and the
    first later submission where none of *that* submission's violated
    constraints are still violated -- i.e. did the agent's edits actually
    target the field(s) that caused the failure, regardless of whether the
    episode goes on to succeed overall (unlike `steps_to_correction`, which
    only fires for episodes that eventually succeed).

    Requires `violated_constraints` per step (see
    runner.py::_attach_violated_constraints). A `None` value means the
    click never matched a confirmed submission event (e.g. a stale bid that
    didn't reach the server) -- those steps are skipped entirely, not
    treated as evidence of resolution; only an actual `[]` (a confirmed
    submission with zero violations) counts as a clear.
    """
    values: list[int] = []
    for _episode_id, group in steps_df.groupby("episode_id"):
        submit_steps = group[group["action"].str.startswith("click(")].sort_values("step_index")
        target_violations: set[str] | None = None
        target_idx: int | None = None
        for _, row in submit_steps.iterrows():
            raw = row["violated_constraints"]
            if raw is None:
                continue
            violations = set(raw)
            if target_violations is None:
                if violations:
                    target_violations = violations
                    target_idx = int(row["step_index"])
                continue
            if target_violations.isdisjoint(violations):
                values.append(int(row["step_index"]) - target_idx)  # type: ignore[operator]
                break
    return (sum(values) / len(values)) if values else None


def repeated_error_rate(steps_df: pd.DataFrame) -> float | None:
    """Fraction of episodes with a failed submission whose *next* submission
    is not a plausible counterexample test (i.e. the agent repeats the same
    field-presence pattern that just failed)."""
    values: list[int] = []
    for _episode_id, group in steps_df.groupby("episode_id"):
        submit_steps = group[group["action"].str.startswith("click(")]
        submit_steps = submit_steps.sort_values("step_index").reset_index(drop=True)
        for i in range(len(submit_steps) - 1):
            if submit_steps.loc[i, "reward"] == 0:
                repeated = not bool(submit_steps.loc[i + 1, "heuristic_counterexample_test"])
                values.append(1 if repeated else 0)
                break
    return (sum(values) / len(values)) if values else None


def counterexample_test_rate(steps_df: pd.DataFrame, agent_reported: bool = False) -> float | None:
    column = "agent_reported_counterexample_test" if agent_reported else "heuristic_counterexample_test"
    submit_steps = steps_df[steps_df["action"].str.startswith("click(")]
    if submit_steps.empty:
        return None
    return float(submit_steps[column].fillna(False).astype(bool).mean())


def exploration_cost(episodes_df: pd.DataFrame) -> dict:
    """Mean steps taken, split by outcome, so a condition that only wins by
    exhaustively trying every possibility doesn't look free (README
    "Exploration cost")."""
    successful = episodes_df[episodes_df["success"]]
    return {
        "mean_steps_overall": float(episodes_df["steps_taken"].mean()) if not episodes_df.empty else None,
        "mean_steps_successful": float(successful["steps_taken"].mean()) if not successful.empty else None,
    }
