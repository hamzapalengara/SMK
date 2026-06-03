"""Scoring helpers shared by strategy implementations."""

from typing import Iterable


def clamp_score(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def weighted_score(values: Iterable[tuple[float, float]]) -> float:
    total_weight = 0.0
    total = 0.0
    for score, weight in values:
        total += score * weight
        total_weight += weight
    if total_weight == 0:
        return 0.0
    return clamp_score(total / total_weight)
