from __future__ import annotations

import csv
import math
from pathlib import Path

from fantasy_optimizer.models import COUNTING_CATEGORIES, HITTER_CATEGORIES, PlayerProjection, Recommendation


def format_totals_table(totals: dict[str, float]) -> str:
    lines = ["Projected totals:"]
    for category in HITTER_CATEGORIES:
        lines.append(f"  {category:>3}: {_format_value(category, totals[category])}")
    return "\n".join(lines)


def format_strengths_and_weaknesses(
    totals: dict[str, float],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: int,
) -> str:
    category_scores = _category_strength_scores(totals, weights, player_pool, lineup_size)
    ranked = sorted(category_scores.items(), key=lambda item: item[1])
    weakest = ", ".join(f"{category} ({score:+.2f})" for category, score in ranked[:3])
    strongest = ", ".join(f"{category} ({score:+.2f})" for category, score in ranked[-3:])
    return (
        "Weakest categories vs projected player pool baseline: "
        f"{weakest}\n"
        "Strongest categories vs projected player pool baseline: "
        f"{strongest}"
    )


def format_player_table(rows: list[dict[str, float | str]]) -> str:
    header = f"{'Slot':<5} {'Player':<24} {'R':>5} {'2B':>5} {'3B':>5} {'HR':>5} {'RBI':>5} {'SB':>5} {'BB':>5} {'AVG':>7}"
    lines = [header, "-" * len(header)]
    for row in rows:
        lines.append(
            f"{row['slot']:<5} {str(row['player'])[:24]:<24} "
            f"{int(row['R']):>5} {int(row['2B']):>5} {int(row['3B']):>5} {int(row['HR']):>5} "
            f"{int(row['RBI']):>5} {int(row['SB']):>5} {int(row['BB']):>5} {row['AVG']:>7.3f}"
        )
    return "\n".join(lines)


def format_recommendations(recommendations: list[Recommendation], limit: int) -> str:
    if not recommendations:
        return "No beneficial legal one-player replacements found in the current candidate pool."
    header = (
        f"{'Rank':<5} {'Add':<24} {'Drop':<24} {'Slot':<5} {'Score':>8} "
        f"{'R':>6} {'2B':>6} {'3B':>6} {'HR':>6} {'RBI':>6} {'SB':>6} {'BB':>6} {'AVG':>8}"
    )
    lines = [header, "-" * len(header)]
    for index, recommendation in enumerate(recommendations[:limit], start=1):
        lines.append(
            f"{index:<5} {recommendation.add.name[:24]:<24} {recommendation.drop.name[:24]:<24} "
            f"{recommendation.slot:<5} {recommendation.score:>8.4f} "
            f"{recommendation.deltas['R']:>6.1f} {recommendation.deltas['2B']:>6.1f} "
            f"{recommendation.deltas['3B']:>6.1f} "
            f"{recommendation.deltas['HR']:>6.1f} {recommendation.deltas['RBI']:>6.1f} "
            f"{recommendation.deltas['SB']:>6.1f} {recommendation.deltas['BB']:>6.1f} "
            f"{recommendation.deltas['AVG']:>8.3f}"
        )
    return "\n".join(lines)


def export_recommendations_csv(path: str | Path, recommendations: list[Recommendation]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["add", "drop", "slot", "score", *HITTER_CATEGORIES])
        for recommendation in recommendations:
            writer.writerow(
                [
                    recommendation.add.name,
                    recommendation.drop.name,
                    recommendation.slot,
                    f"{recommendation.score:.6f}",
                    *(_format_value(category, recommendation.deltas[category]) for category in HITTER_CATEGORIES),
                ]
            )


def _format_value(category: str, value: float) -> str:
    if category == "AVG":
        return f"{value:.3f}"
    return f"{value:.1f}"


def _category_strength_scores(
    totals: dict[str, float],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: int,
) -> dict[str, float]:
    if not player_pool or lineup_size <= 0:
        return {category: 0.0 for category in HITTER_CATEGORIES}

    scores: dict[str, float] = {}
    for category in COUNTING_CATEGORIES:
        values = [player.stats[category] for player in player_pool]
        scores[category] = _weighted_z_score(
            actual=totals[category],
            samples=values,
            lineup_size=lineup_size,
            weight=weights.get(category, 1.0),
        )

    avg_values = [(player.hits / player.ab) for player in player_pool if player.ab > 0]
    scores["AVG"] = _weighted_z_score(
        actual=totals["AVG"],
        samples=avg_values,
        lineup_size=lineup_size,
        weight=weights.get("AVG", 1.0),
    )
    return scores


def _weighted_z_score(actual: float, samples: list[float], lineup_size: int, weight: float) -> float:
    if not samples:
        return 0.0
    mean = sum(samples) / len(samples)
    variance = sum((sample - mean) ** 2 for sample in samples) / len(samples)
    std_dev = math.sqrt(variance)
    if std_dev == 0:
        return 0.0

    if actual > 1:
        expected_mean = mean * lineup_size
        expected_std = std_dev * math.sqrt(lineup_size)
    else:
        expected_mean = mean
        expected_std = std_dev / math.sqrt(lineup_size)

    if expected_std == 0:
        return 0.0
    return ((actual - expected_mean) / expected_std) * weight
