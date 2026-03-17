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
        return "No beneficial recommendations found in the current candidate pool."
    header = (
        f"{'Rank':<5} {'Add':<28} {'Drop':<28} {'Slots':<10} {'Score':>8} "
        f"{'R':>6} {'2B':>6} {'3B':>6} {'HR':>6} {'RBI':>6} {'SB':>6} {'BB':>6} {'AVG':>8}"
    )
    lines = [header, "-" * len(header)]
    for index, recommendation in enumerate(recommendations[:limit], start=1):
        add_names = ", ".join(player.name for player in recommendation.added)
        drop_names = ", ".join(player.name for player in recommendation.removed)
        slots = ", ".join(recommendation.slots)
        lines.append(
            f"{index:<5} {add_names[:28]:<28} {drop_names[:28]:<28} {slots[:10]:<10} {recommendation.score:>8.4f} "
            f"{recommendation.deltas['R']:>6.1f} {recommendation.deltas['2B']:>6.1f} "
            f"{recommendation.deltas['3B']:>6.1f} {recommendation.deltas['HR']:>6.1f} "
            f"{recommendation.deltas['RBI']:>6.1f} {recommendation.deltas['SB']:>6.1f} "
            f"{recommendation.deltas['BB']:>6.1f} {recommendation.deltas['AVG']:>8.3f}"
        )
        lines.append(
            f"      Bench: {', '.join(player.name for player in recommendation.benched) or '-'} | "
            f"Lineup: {', '.join(f'{entry.slot}:{entry.player.name}' for entry in recommendation.lineup)}"
        )
    return "\n".join(lines)


def export_recommendations_csv(path: str | Path, recommendations: list[Recommendation]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["add", "drop", "slots", "score", "objective_mode", "bench", "lineup", *HITTER_CATEGORIES])
        for recommendation in recommendations:
            writer.writerow(
                [
                    ", ".join(player.name for player in recommendation.added),
                    ", ".join(player.name for player in recommendation.removed),
                    ", ".join(recommendation.slots),
                    f"{recommendation.score:.6f}",
                    recommendation.objective_mode,
                    ", ".join(player.name for player in recommendation.benched),
                    " | ".join(f"{entry.slot}:{entry.player.name}" for entry in recommendation.lineup),
                    *(_format_value(category, recommendation.deltas[category]) for category in HITTER_CATEGORIES),
                ]
            )


def export_markdown_report(
    path: str | Path,
    *,
    current_totals: dict[str, float],
    current_lineup_rows: list[dict[str, float | str]],
    category_summary: str,
    positional_bottlenecks: list[str],
    one_player: list[Recommendation],
    two_player: list[Recommendation],
) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Fantasy Baseball Optimizer Report",
        "",
        "## Baseline Totals",
        "",
        "```text",
        format_totals_table(current_totals),
        category_summary,
        "```",
        "",
        "## Current Lineup",
        "",
        "```text",
        format_player_table(current_lineup_rows),
        "```",
        "",
        "## Positional Bottlenecks",
        "",
        *[f"- {message}" for message in positional_bottlenecks],
        "",
        "## Best One-Player Upgrades",
        "",
        "```text",
        format_recommendations(one_player, 10),
        "```",
        "",
        "## Best Two-Player Upgrades",
        "",
        "```text",
        format_recommendations(two_player, 10),
        "```",
    ]
    destination.write_text("\n".join(lines), encoding="utf-8")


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
