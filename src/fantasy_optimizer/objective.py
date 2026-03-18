from __future__ import annotations

import math
from dataclasses import dataclass

from fantasy_optimizer.models import HITTER_CATEGORIES, ObjectiveConfig, PITCHER_CATEGORIES, PITCHER_NEGATIVE_CATEGORIES, PitcherProjection, PlayerProjection


@dataclass(frozen=True)
class CategoryContext:
    mean: dict[str, float]
    std_dev: dict[str, float]


def build_category_context(player_pool: list[PlayerProjection]) -> CategoryContext:
    return build_hitter_category_context(player_pool)


def build_hitter_category_context(player_pool: list[PlayerProjection]) -> CategoryContext:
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


def build_pitcher_category_context(player_pool: list[PitcherProjection]) -> CategoryContext:
    mean: dict[str, float] = {}
    std_dev: dict[str, float] = {}

    for category in PITCHER_CATEGORIES:
        if category == "ERA":
            samples = [(9.0 * player.earned_runs / player.ip) for player in player_pool if player.ip > 0]
        elif category == "WHIP":
            samples = [(player.baserunners / player.ip) for player in player_pool if player.ip > 0]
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
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
) -> tuple[float, dict[str, float]]:
    deltas = {category: candidate_totals[category] - baseline_totals[category] for category in categories}
    mode = objective.mode
    if mode == "need_based":
        score = _score_need_based(baseline_totals, candidate_totals, objective, context, categories, lower_is_better)
    elif mode == "balance":
        score = _score_balance(baseline_totals, candidate_totals, objective, context, categories, lower_is_better)
    elif mode == "target_shape":
        score = _score_target_shape(candidate_totals, objective, context, categories)
    else:
        score = _score_raw_gain(baseline_totals, candidate_totals, objective, context, categories, lower_is_better)
    return score, deltas


def make_lineup_score_fn(
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
):
    def score_fn(candidate_totals: dict[str, float]) -> float:
        return score_lineup_change(
            baseline_totals,
            candidate_totals,
            objective,
            context,
            categories=categories,
            lower_is_better=lower_is_better,
        )[0]

    return score_fn


def _score_raw_gain(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
) -> float:
    score = 0.0
    for category in categories:
        normalized_delta = _normalized_delta(
            category,
            baseline_totals[category],
            candidate_totals[category],
            context,
            lower_is_better=lower_is_better,
        )
        score += normalized_delta * objective.weights.get(category, 1.0)
    return score


def _score_need_based(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
) -> float:
    score = 0.0
    for category in categories:
        weakness_factor = 1.0 + max(0.0, -_z_score(category, baseline_totals[category], context, lower_is_better=lower_is_better))
        normalized_delta = _normalized_delta(
            category,
            baseline_totals[category],
            candidate_totals[category],
            context,
            lower_is_better=lower_is_better,
        )
        score += normalized_delta * objective.weights.get(category, 1.0) * weakness_factor
    return score


def _score_balance(
    baseline_totals: dict[str, float],
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
) -> float:
    raw_score = _score_need_based(baseline_totals, candidate_totals, objective, context, categories, lower_is_better)
    resulting_z_scores = [
        _z_score(category, candidate_totals[category], context, lower_is_better=lower_is_better)
        for category in categories
    ]
    positive_spread = max(resulting_z_scores) - min(resulting_z_scores)
    return raw_score - (positive_spread * 0.1)


def _score_target_shape(
    candidate_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    categories: tuple[str, ...],
) -> float:
    score = 0.0
    for category in categories:
        target = objective.targets.get(category)
        if target is None:
            continue
        denominator = _category_denominator(category, context)
        distance = abs(candidate_totals[category] - target) / denominator
        score += objective.weights.get(category, 1.0) * -distance
    return score


def _normalized_delta(
    category: str,
    baseline: float,
    candidate: float,
    context: CategoryContext,
    *,
    lower_is_better: tuple[str, ...],
) -> float:
    denominator = _category_denominator(category, context)
    direction = -1.0 if category in lower_is_better else 1.0
    return ((candidate - baseline) / denominator) * direction


def _z_score(
    category: str,
    actual: float,
    context: CategoryContext,
    *,
    lower_is_better: tuple[str, ...],
) -> float:
    denominator = _category_denominator(category, context)
    direction = -1.0 if category in lower_is_better else 1.0
    return ((actual - context.mean[category]) / denominator) * direction


def _category_denominator(category: str, context: CategoryContext) -> float:
    if category in {"AVG", "ERA", "WHIP"}:
        return max(context.std_dev[category], 0.001)
    return context.std_dev[category]


PITCHER_DEFAULT_LOWER_IS_BETTER = PITCHER_NEGATIVE_CATEGORIES


def lineup_category_z_scores(
    totals: dict[str, float],
    context: CategoryContext,
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
) -> dict[str, float]:
    return {
        category: _z_score(category, totals[category], context, lower_is_better=lower_is_better)
        for category in categories
    }
