from __future__ import annotations

from fantasy_optimizer.models import HITTER_CATEGORIES


def score_lineup_change(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    weights: dict[str, float],
) -> tuple[float, dict[str, float]]:
    deltas = {category: candidate_totals[category] - baseline_totals[category] for category in HITTER_CATEGORIES}
    score = 0.0
    for category in HITTER_CATEGORIES:
        denominator = max(abs(baseline_totals[category]), 1.0)
        normalized_delta = deltas[category] / denominator
        score += normalized_delta * weights.get(category, 1.0)
    return score, deltas
