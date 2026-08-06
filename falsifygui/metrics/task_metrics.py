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
    for condition, sub in episodes_df.groupby("condition"):
        out[f"condition_{condition}"] = success_rate(sub)
    return out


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
