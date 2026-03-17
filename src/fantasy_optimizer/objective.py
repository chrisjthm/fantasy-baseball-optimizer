from __future__ import annotations

import math
from dataclasses import dataclass

from fantasy_optimizer.models import HITTER_CATEGORIES, ObjectiveConfig, PlayerProjection


@dataclass(frozen=True)
class CategoryContext:
    mean: dict[str, float]
    std_dev: dict[str, float]


def build_category_context(player_pool: list[PlayerProjection]) -> CategoryContext:
    mean: dict[str, float] = {}
    std_dev: dict[str, float] = {}

    for category in HITTER_CATEGORIES:
        if category == "AVG":
            samples = [(player.hits / player.ab) for player in player_pool if player.ab > 0]
        else:
            samples = [player.stats[category] for player in player_pool]
        if not samples:
            mean[category] = 0.0
            std_dev[category] = 1.0
            continue
        category_mean = sum(samples) / len(samples)
        variance = sum((sample - category_mean) ** 2 for sample in samples) / len(samples)
        mean[category] = category_mean
        std_dev[category] = math.sqrt(variance) or 1.0

    return CategoryContext(mean=mean, std_dev=std_dev)


def score_lineup_change(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
) -> tuple[float, dict[str, float]]:
    deltas = {category: candidate_totals[category] - baseline_totals[category] for category in HITTER_CATEGORIES}
    mode = objective.mode
    if mode == "need_based":
        score = _score_need_based(baseline_totals, candidate_totals, objective, context)
    elif mode == "balance":
        score = _score_balance(baseline_totals, candidate_totals, objective, context)
    elif mode == "target_shape":
        score = _score_target_shape(candidate_totals, objective, context)
    else:
        score = _score_raw_gain(baseline_totals, candidate_totals, objective, context)
    return score, deltas


def make_lineup_score_fn(
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
):
    def score_fn(candidate_totals: dict[str, float]) -> float:
        return score_lineup_change(baseline_totals, candidate_totals, objective, context)[0]

    return score_fn


def _score_raw_gain(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
) -> float:
    score = 0.0
    for category in HITTER_CATEGORIES:
        normalized_delta = _normalized_delta(category, baseline_totals[category], candidate_totals[category], context)
        score += normalized_delta * objective.weights.get(category, 1.0)
    return score


def _score_need_based(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
) -> float:
    score = 0.0
    for category in HITTER_CATEGORIES:
        weakness_factor = 1.0 + max(0.0, -_z_score(category, baseline_totals[category], context))
        normalized_delta = _normalized_delta(category, baseline_totals[category], candidate_totals[category], context)
        score += normalized_delta * objective.weights.get(category, 1.0) * weakness_factor
    return score


def _score_balance(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
) -> float:
    raw_score = _score_need_based(baseline_totals, candidate_totals, objective, context)
    resulting_z_scores = [_z_score(category, candidate_totals[category], context) for category in HITTER_CATEGORIES]
    positive_spread = max(resulting_z_scores) - min(resulting_z_scores)
    return raw_score - (positive_spread * 0.1)


def _score_target_shape(candidate_totals: dict[str, float], objective: ObjectiveConfig, context: CategoryContext) -> float:
    score = 0.0
    for category in HITTER_CATEGORIES:
        target = objective.targets.get(category)
        if target is None:
            continue
        denominator = context.std_dev[category] if category != "AVG" else max(context.std_dev[category], 0.001)
        distance = abs(candidate_totals[category] - target) / denominator
        score += objective.weights.get(category, 1.0) * -distance
    return score


def _normalized_delta(category: str, baseline: float, candidate: float, context: CategoryContext) -> float:
    denominator = context.std_dev[category] if category != "AVG" else max(context.std_dev[category], 0.001)
    return (candidate - baseline) / denominator


def _z_score(category: str, actual: float, context: CategoryContext) -> float:
    denominator = context.std_dev[category] if category != "AVG" else max(context.std_dev[category], 0.001)
    return (actual - context.mean[category]) / denominator
