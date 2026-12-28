"""Metric helpers: nearest-rank percentiles and family-level paired bootstrap."""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from typing import Any


def nearest_rank(values: Iterable[int | float], percentile: float) -> float | None:
    ordered = sorted(values)
    if not ordered:
        return None
    if not 0 < percentile <= 100:
        raise ValueError("percentile must be in (0, 100]")
    rank = max(1, math.ceil(percentile / 100.0 * len(ordered)))
    value = ordered[rank - 1]
    return int(value) if isinstance(value, int) else float(value)


def latency_summary(values: Iterable[int]) -> dict[str, float | int | None]:
    samples = list(values)
    return {
        "count": len(samples),
        "p50": nearest_rank(samples, 50),
        "p95": nearest_rank(samples, 95),
        "max": max(samples) if samples else None,
    }


def bootstrap_family_delta(
    cases: list[dict[str, Any]],
    *,
    resamples: int = 10_000,
    seed: int = 20_261_228,
) -> dict[str, Any]:
    """95% paired bootstrap interval for delta useful rate over template families.

    ``cases`` entries need ``family``, ``base_useful`` and ``candidate_useful``.
    Families are resampled with replacement, preserving the pairing between
    baseline and candidate outcomes. The statistic is ``sum(delta)/sum(n)``.
    """

    families: dict[str, list[tuple[int, int, int]]] = {}
    for row in cases:
        family = str(row["family"])
        families.setdefault(family, []).append(
            (int(bool(row["base_useful"])), int(bool(row["candidate_useful"])), 1)
        )
    if not families:
        return {"resamples": resamples, "seed": seed, "families": 0, "ci95": [None, None], "observed": None}

    grouped = [
        (sum(item[0] for item in rows), sum(item[1] for item in rows), sum(item[2] for item in rows))
        for _, rows in sorted(families.items())
    ]
    base_total = sum(item[0] for item in grouped)
    candidate_total = sum(item[1] for item in grouped)
    total = sum(item[2] for item in grouped)
    observed = (candidate_total - base_total) / total

    rng = random.Random(seed)
    samples: list[float] = []
    count = len(grouped)
    for _ in range(resamples):
        base = 0
        candidate = 0
        denominator = 0
        for _ in range(count):
            b, c, n = grouped[rng.randrange(count)]
            base += b
            candidate += c
            denominator += n
        samples.append((candidate - base) / denominator)
    samples.sort()
    lower = samples[max(0, math.floor(0.025 * len(samples)))]
    upper = samples[min(len(samples) - 1, math.ceil(0.975 * len(samples)) - 1)]
    return {
        "resamples": resamples,
        "seed": seed,
        "families": count,
        "observed": round(observed, 6),
        "ci95": [round(lower, 6), round(upper, 6)],
        "unit": "delta_useful_rate",
    }


def ratio(numerator: float, denominator: float) -> float | None:
    return None if denominator == 0 else numerator / denominator
