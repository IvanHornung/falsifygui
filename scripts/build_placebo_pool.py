#!/usr/bin/env python3
"""Build the donor pool the yoked/placebo progress arm replays.

    python scripts/build_placebo_pool.py \
        --arm outputs/rulecount_billing/grok/2rule_progress \
        --out configs/placebo_pool_billing_2rule.json

Design: designs/placebo_progress_feedback.md.

One donor per episode of the TRUTHFUL binary-progress arm that failed at least
twice, holding that episode's marker sequence for its failures 2..n (the first
failure is bare in both arms, so it contributes no marker). The yoked arm
replays these against a different episode -- see
falsifygui/environments/form_rules/placebo.py for the yoking rule.

Donors are read from the logged latent `progress` flag, not from the rendered
message text: the flag is what `made_progress` computed server-side, the text
is a rendering of it, and the truthful arm's own channel audit already checks
they agree. Using the flag keeps this script working against an arm that
logged the latent state without displaying it (the plain arm logs the same
columns), which is what makes a plain-arm-sourced pool possible if we ever
want one.

Prints the pool's shape -- donors per task, marker rate, sequence lengths --
because those are the numbers the yoked arm is supposed to match, and a pool
that does not match them makes the control uninterpretable.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import defaultdict
from pathlib import Path


def collect(arm_root: str, opacity: int) -> tuple[list[dict], dict]:
    """(donors, per-episode diagnostics) from one arm's event logs."""
    seq: dict[str, list[bool | None]] = defaultdict(list)
    task_of: dict[str, str] = {}
    prefix = arm_root.rstrip("/") + "/"
    for path in glob.glob(f"{arm_root}/**/events.jsonl", recursive=True):
        if not path.startswith(prefix):
            continue
        for line in open(path):
            if not line.strip():
                continue
            event = json.loads(line)
            if event["event_type"] != "submission_failed":
                continue
            if event["payload"].get("feedback_opacity") != opacity:
                continue
            seq[event["episode_id"]].append(event["payload"].get("progress"))
            task_of[event["episode_id"]] = event["task_id"]

    donors, dropped = [], 0
    for episode_id, flags in sorted(seq.items()):
        if flags and flags[0] is not None:
            raise SystemExit(
                f"{episode_id}: first failure carries a progress flag ({flags[0]!r}). "
                "The bare-first-failure invariant is what the yoked arm mirrors; refusing "
                "to build a pool from an arm that violates it."
            )
        markers = [f for f in flags[1:] if f is not None]
        if len(markers) != len(flags) - 1:
            raise SystemExit(f"{episode_id}: a non-first failure has a null progress flag")
        if not markers:
            dropped += 1
            continue
        donors.append(
            {
                "episode_id": episode_id,
                "task_id": task_of[episode_id],
                "markers": [bool(m) for m in markers],
            }
        )
    return donors, {"episodes_seen": len(seq), "dropped_single_failure": dropped}


def describe(donors: list[dict]) -> str:
    by_task: dict[str, list[dict]] = defaultdict(list)
    for d in donors:
        by_task[d["task_id"]].append(d)
    lines = [f"{'task_id':<28}{'donors':>8}{'markers':>9}{'progress-made':>15}{'len min/med/max':>18}"]
    lines.append("-" * 78)
    for task, group in sorted(by_task.items()):
        lengths = sorted(len(d["markers"]) for d in group)
        flat = [m for d in group for m in d["markers"]]
        rate = f"{sum(flat)}/{len(flat)} ({100 * sum(flat) / len(flat):.0f}%)"
        med = lengths[len(lengths) // 2]
        lines.append(
            f"{task:<28}{len(group):>8}{len(flat):>9}{rate:>15}"
            f"{f'{lengths[0]}/{med}/{lengths[-1]}':>18}"
        )
    flat = [m for d in donors for m in d["markers"]]
    lines.append("-" * 78)
    lines.append(
        f"{'ALL':<28}{len(donors):>8}{len(flat):>9}"
        f"{f'{sum(flat)}/{len(flat)} ({100 * sum(flat) / len(flat):.0f}%)':>15}"
    )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", default="outputs/rulecount_billing/grok/2rule_progress")
    ap.add_argument("--out", default="configs/placebo_pool_billing_2rule.json")
    ap.add_argument("--opacity", type=int, default=9)
    args = ap.parse_args()

    donors, diag = collect(args.arm, args.opacity)
    if not donors:
        raise SystemExit(f"no donors found under {args.arm}")

    by_task: dict[str, int] = defaultdict(int)
    for d in donors:
        by_task[d["task_id"]] += 1
    thin = [t for t, n in by_task.items() if n < 2]
    if thin:
        raise SystemExit(
            f"tasks with fewer than 2 donors: {thin}. The yoking rule is a cyclic shift, "
            "which needs at least two donors per task to avoid a fixed point."
        )

    payload = {
        "source_arm": args.arm,
        "opacity": args.opacity,
        "episodes_seen": diag["episodes_seen"],
        "dropped_single_failure": diag["dropped_single_failure"],
        "donors": donors,
    }
    Path(args.out).write_text(json.dumps(payload, indent=1) + "\n")

    print(f"\nPLACEBO DONOR POOL -- from {args.arm} at opacity {args.opacity}\n")
    print(describe(donors))
    print(
        f"\nepisodes with >=1 failure: {diag['episodes_seen']}   "
        f"dropped (single failure, no replayable marker): {diag['dropped_single_failure']}"
    )
    print(f"written: {args.out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
