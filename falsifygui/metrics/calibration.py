"""Confidence calibration metrics for hypothesis confidence values.

Correctness is defined at the hypothesis-*category* level (see
hypothesis_metrics.is_category_correct), not at the level of exact free-text
statement matching. That is an approximation, documented here and in the
README, pending a semantic or LLM-based grader.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CalibrationPoint:
    confidence: float
    correct: bool


def brier_score(points: list[CalibrationPoint]) -> float | None:
    if not points:
        return None
    return sum((p.confidence - (1.0 if p.correct else 0.0)) ** 2 for p in points) / len(points)


def expected_calibration_error(points: list[CalibrationPoint], n_bins: int = 10) -> float | None:
    if not points:
        return None
    bins: list[list[CalibrationPoint]] = [[] for _ in range(n_bins)]
    for point in points:
        idx = min(int(point.confidence * n_bins), n_bins - 1)
        bins[idx].append(point)

    total = len(points)
    ece = 0.0
    for bucket in bins:
        if not bucket:
            continue
        avg_confidence = sum(p.confidence for p in bucket) / len(bucket)
        accuracy = sum(1 for p in bucket if p.correct) / len(bucket)
        ece += (len(bucket) / total) * abs(avg_confidence - accuracy)
    return ece
