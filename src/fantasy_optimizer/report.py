from __future__ import annotations

import csv
import math
from pathlib import Path

from fantasy_optimizer.models import (
    COUNTING_CATEGORIES,
    HITTER_CATEGORIES,
    PITCHER_CATEGORIES,
    PITCHER_COUNTING_CATEGORIES,
    PITCHER_NEGATIVE_CATEGORIES,
    PlayerProjection,
    Recommendation,
)


def format_totals_table(totals: dict[str, float], categories: tuple[str, ...] = HITTER_CATEGORIES) -> str:
    lines = ["Projected totals:"]
    for category in categories:
        lines.append(f"  {category:>3}: {_format_value(category, totals[category])}")
    return "\n".join(lines)


def format_totals_markdown_table(totals: dict[str, float], categories: tuple[str, ...] = HITTER_CATEGORIES) -> str:
    lines = [
        "| Category | Total |",
        "| --- | --- |",
    ]
    for category in categories:
        lines.append(f"| {category} | {_format_value(category, totals[category])} |")
    return "\n".join(lines)


def format_strengths_and_weaknesses(
    totals: dict[str, float],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: float,
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
) -> str:
    category_scores = _category_strength_scores(
        totals,
        weights,
        player_pool,
        lineup_size,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    ranked = sorted(category_scores.items(), key=lambda item: item[1])
    weakest = ", ".join(f"{category} ({score:+.2f})" for category, score in ranked[:3])
    strongest = ", ".join(f"{category} ({score:+.2f})" for category, score in ranked[-3:])
    return (
        "Weakest categories vs projected player pool baseline: "
        f"{weakest}\n"
        "Strongest categories vs projected player pool baseline: "
        f"{strongest}"
    )


def build_strength_scores(
    totals: dict[str, float],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: float,
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
) -> dict[str, float]:
    return _category_strength_scores(
        totals,
        weights,
        player_pool,
        lineup_size,
        categories=categories,
        lower_is_better=lower_is_better,
    )


def format_player_table(rows: list[dict[str, float | str]], categories: tuple[str, ...] = HITTER_CATEGORIES) -> str:
    widths = {category: 7 if category in {"AVG", "ERA", "WHIP"} else 5 for category in categories}
    header = f"{'Slot':<5} {'Player':<24} " + " ".join(f"{category:>{widths[category]}}" for category in categories)
    lines = [header, "-" * len(header)]
    for row in rows:
        stat_values = " ".join(f"{_format_table_value(category, row[category]):>{widths[category]}}" for category in categories)
        lines.append(f"{row['slot']:<5} {str(row['player'])[:24]:<24} {stat_values}")
    return "\n".join(lines)


def format_player_markdown_table(rows: list[dict[str, float | str]], categories: tuple[str, ...] = HITTER_CATEGORIES) -> str:
    header = ["Slot", "Player", *categories]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in rows:
        values = [str(row["slot"]), str(row["player"]), *(_format_value(category, float(row[category])) for category in categories)]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def format_recommendations(recommendations: list[Recommendation], limit: int, categories: tuple[str, ...] = HITTER_CATEGORIES) -> str:
    if not recommendations:
        return "No beneficial recommendations found in the current candidate pool."
    widths = {category: 8 if category in {"AVG", "ERA", "WHIP"} else 6 for category in categories}
    header = (
        f"{'Rank':<5} {'Add':<28} {'Drop':<28} {'Slots':<10} {'Score':>8} "
        + " ".join(f"{category:>{widths[category]}}" for category in categories)
    )
    lines = [header, "-" * len(header)]
    for index, recommendation in enumerate(recommendations[:limit], start=1):
        add_names = ", ".join(player.name for player in recommendation.added)
        drop_names = ", ".join(player.name for player in recommendation.removed)
        slots = ", ".join(recommendation.slots)
        delta_values = " ".join(
            f"{_format_delta_value(category, recommendation.deltas[category]):>{widths[category]}}"
            for category in categories
        )
        lines.append(
            f"{index:<5} {add_names[:28]:<28} {drop_names[:28]:<28} {slots[:10]:<10} {recommendation.score:>8.4f} {delta_values}"
        )
        lines.append(
            f"      Bench: {', '.join(player.name for player in recommendation.benched) or '-'} | "
            f"Lineup: {', '.join(f'{entry.slot}:{entry.player.name}' for entry in recommendation.lineup)}"
        )
    return "\n".join(lines)


def format_recommendations_markdown_table(
    recommendations: list[Recommendation],
    limit: int,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    *,
    weights: dict[str, float] | None = None,
    player_pool: list[PlayerProjection] | None = None,
    lineup_size: int | None = None,
    lower_is_better: tuple[str, ...] = (),
) -> str:
    if not recommendations:
        return "No beneficial recommendations found in the current candidate pool."

    header = ["Rank", "Add", "Drop", "Slots", "Score"]
    if weights is not None and player_pool is not None and lineup_size is not None:
        header.extend(["Baseline Total", "Min Baseline"])
    header.extend(categories)
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for index, recommendation in enumerate(recommendations[:limit], start=1):
        row = [
            str(index),
            ", ".join(player.name for player in recommendation.added),
            ", ".join(player.name for player in recommendation.removed),
            ", ".join(recommendation.slots),
            f"{recommendation.score:.4f}",
        ]
        if weights is not None and player_pool is not None and lineup_size is not None:
            baseline_scores = build_strength_scores(
                recommendation.new_totals,
                weights,
                player_pool,
                lineup_size,
                categories=categories,
                lower_is_better=lower_is_better,
            )
            row.extend([f"{sum(baseline_scores.values()):+.2f}", f"{min(baseline_scores.values()):+.2f}"])
        row.extend(_format_delta_value(category, recommendation.deltas[category]) for category in categories)
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def export_recommendations_csv(path: str | Path, recommendations: list[Recommendation]) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        categories = tuple(recommendations[0].deltas.keys()) if recommendations else HITTER_CATEGORIES
        writer.writerow(["add", "drop", "slots", "score", "objective_mode", "bench", "lineup", *categories])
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
                    *(_format_value(category, recommendation.deltas[category]) for category in categories),
                ]
            )


def export_markdown_report(
    path: str | Path,
    *,
    sections: list[dict[str, object]],
) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(build_markdown_report_text(sections=sections), encoding="utf-8")


def build_markdown_report_text(
    *,
    sections: list[dict[str, object]],
) -> str:
    lines = ["# Fantasy Baseball Optimizer Report", ""]
    for section in sections:
        categories = section["categories"]
        lines.extend(
            [
                f"## {section['title']}",
                "",
                "### Baseline Totals",
                "",
                format_totals_markdown_table(section["current_totals"], categories),
            "",
                *( [str(section["totals_note"]), ""] if section.get("totals_note") else [] ),
                str(section["category_summary"]),
                "",
                "### Current Lineup",
                "",
                format_player_markdown_table(section["current_lineup_rows"], categories),
            ]
        )
        if section.get("best_roster_lineup_rows") and section.get("best_roster_totals"):
            lines.extend(
                [
                    "",
                    "### Current Best Lineup From Team Roster",
                    "",
                    format_player_markdown_table(section["best_roster_lineup_rows"], categories),
                    "",
                    format_totals_markdown_table(section["best_roster_totals"], categories),
                    "",
                    *( [str(section["best_roster_totals_note"])] if section.get("best_roster_totals_note") else [] ),
                ]
            )
        lines.extend(
            [
                "",
                "### Category Baseline Visual",
                "",
                "```text",
                format_strength_chart(section["strength_scores"], lower_is_better=section.get("lower_is_better", ())),
                "```",
                "",
                "### Positional Bottlenecks",
                "",
                *[f"- {message}" for message in section["positional_bottlenecks"]],
                "",
                "### Best One-Player Upgrades",
                "",
                format_recommendations_markdown_table(
                    section["one_player"],
                    10,
                    categories,
                    weights=section.get("weights"),
                    player_pool=section.get("player_pool"),
                    lineup_size=section.get("lineup_size"),
                    lower_is_better=section.get("lower_is_better", ()),
                ),
            ]
        )
        if section["one_player"]:
            lines.extend(
                [
                    "",
                    "### Current vs Top Recommendation Category Baseline Scores",
                    "",
                    format_baseline_score_comparison_markdown_table(
                        current_totals=section["current_totals"],
                        candidate_totals=section["one_player"][0].new_totals,
                        weights=section["weights"],
                        player_pool=section["player_pool"],
                        lineup_size=section["lineup_size"],
                        categories=categories,
                        lower_is_better=section.get("lower_is_better", ()),
                    ),
                    "",
                    "### Best Fit Recommendation",
                    "",
                    format_best_fit_markdown(
                        recommendation=pick_best_fit_recommendation(
                            section["one_player"],
                            section["weights"],
                            section["player_pool"],
                            section["lineup_size"],
                            categories=categories,
                            lower_is_better=section.get("lower_is_better", ()),
                        ),
                        weights=section["weights"],
                        player_pool=section["player_pool"],
                        lineup_size=section["lineup_size"],
                        current_totals=section["current_totals"],
                        categories=categories,
                        lower_is_better=section.get("lower_is_better", ()),
                    ),
                    "",
                    "### Top Recommendation Delta Visual",
                    "",
                    "```text",
                    format_delta_chart(
                        section["one_player"][0].deltas,
                        categories=categories,
                        lower_is_better=section.get("lower_is_better", ()),
                    ),
                    "```",
                ]
            )
        if section["two_player"]:
            lines.extend(
                [
                    "",
                    "### Best Two-Player Upgrades",
                    "",
                    format_recommendations_markdown_table(
                        section["two_player"],
                        10,
                        categories,
                        weights=section.get("weights"),
                        player_pool=section.get("player_pool"),
                        lineup_size=section.get("lineup_size"),
                        lower_is_better=section.get("lower_is_better", ()),
                    ),
                ]
            )
    return "\n".join(lines)


def _format_value(category: str, value: float) -> str:
    if category in {"AVG", "ERA", "WHIP"}:
        return f"{value:.3f}"
    return f"{value:.1f}"


def _category_strength_scores(
    totals: dict[str, float],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: float,
    *,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
) -> dict[str, float]:
    if not player_pool or lineup_size <= 0:
        return {category: 0.0 for category in categories}

    scores: dict[str, float] = {}
    counting_categories = COUNTING_CATEGORIES if set(categories) == set(HITTER_CATEGORIES) else PITCHER_COUNTING_CATEGORIES
    for category in counting_categories:
        if category not in categories:
            continue
        values = [player.stats[category] for player in player_pool]
        scores[category] = _weighted_z_score(
            actual=totals[category],
            samples=values,
            lineup_size=lineup_size,
            weight=weights.get(category, 1.0),
            lower_is_better=category in lower_is_better,
            ratio_stat=False,
        )

    if "AVG" in categories:
        avg_values = [(player.hits / player.ab) for player in player_pool if player.ab > 0]
        scores["AVG"] = _weighted_z_score(
            actual=totals["AVG"],
            samples=avg_values,
            lineup_size=lineup_size,
            weight=weights.get("AVG", 1.0),
            lower_is_better=False,
            ratio_stat=True,
        )
    if "ERA" in categories:
        era_values = [(9.0 * player.earned_runs / player.ip) for player in player_pool if player.ip > 0]
        scores["ERA"] = _weighted_z_score(
            actual=totals["ERA"],
            samples=era_values,
            lineup_size=lineup_size,
            weight=weights.get("ERA", 1.0),
            lower_is_better=True,
            ratio_stat=True,
        )
    if "WHIP" in categories:
        whip_values = [(player.baserunners / player.ip) for player in player_pool if player.ip > 0]
        scores["WHIP"] = _weighted_z_score(
            actual=totals["WHIP"],
            samples=whip_values,
            lineup_size=lineup_size,
            weight=weights.get("WHIP", 1.0),
            lower_is_better=True,
            ratio_stat=True,
        )
    return scores


def _weighted_z_score(
    actual: float,
    samples: list[float],
    lineup_size: float,
    weight: float,
    *,
    lower_is_better: bool,
    ratio_stat: bool,
) -> float:
    if not samples:
        return 0.0
    mean = sum(samples) / len(samples)
    variance = sum((sample - mean) ** 2 for sample in samples) / len(samples)
    std_dev = math.sqrt(variance)
    if std_dev == 0:
        return 0.0

    if not ratio_stat:
        expected_mean = mean * lineup_size
        expected_std = std_dev * math.sqrt(lineup_size)
    else:
        expected_mean = mean
        expected_std = std_dev / math.sqrt(lineup_size)

    if expected_std == 0:
        return 0.0
    direction = -1.0 if lower_is_better else 1.0
    return ((actual - expected_mean) / expected_std) * weight * direction


def summarize_strength_scores(strength_scores: dict[str, float]) -> str:
    ranked = sorted(strength_scores.items(), key=lambda item: item[1], reverse=True)
    return ", ".join(f"{category} {score:+.2f}" for category, score in ranked)


def format_strength_chart(strength_scores: dict[str, float], *, lower_is_better: tuple[str, ...] = ()) -> str:
    if not strength_scores:
        return "No category baseline data available."
    peak = max(abs(score) for score in strength_scores.values()) or 1.0
    lines = []
    for category, score in sorted(strength_scores.items(), key=lambda item: item[1], reverse=True):
        bar_length = max(1, int(round((abs(score) / peak) * 12)))
        bar = ("+" if score >= 0 else "-") * bar_length
        direction_note = " lower-is-better" if category in lower_is_better else ""
        lines.append(f"{category:>4} {score:+6.2f} {bar}{direction_note}")
    return "\n".join(lines)


def format_delta_chart(
    deltas: dict[str, float],
    *,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...] = (),
) -> str:
    if not deltas:
        return "No deltas available."
    magnitude = max(abs(deltas.get(category, 0.0)) for category in categories) or 1.0
    lines = []
    for category in categories:
        delta = deltas.get(category, 0.0)
        display_delta = -delta if category in lower_is_better else delta
        bar_length = max(1, int(round((abs(display_delta) / magnitude) * 12))) if display_delta != 0 else 0
        symbol = "+" if display_delta >= 0 else "-"
        bar = symbol * bar_length if bar_length else "."
        lines.append(f"{category:>4} {_format_delta_value(category, delta):>8} {bar}")
    return "\n".join(lines)


def _format_table_value(category: str, value: float) -> str:
    if category in {"AVG", "ERA", "WHIP"}:
        return f"{value:.3f}"
    return f"{int(round(value))}"


def _format_delta_value(category: str, value: float) -> str:
    if category in {"AVG", "ERA", "WHIP"}:
        return f"{value:+.3f}"
    return f"{value:+.1f}"


def format_baseline_score_comparison_markdown_table(
    *,
    current_totals: dict[str, float],
    candidate_totals: dict[str, float],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: float,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...] = (),
) -> str:
    current_scores = build_strength_scores(
        current_totals,
        weights,
        player_pool,
        lineup_size,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    candidate_scores = build_strength_scores(
        candidate_totals,
        weights,
        player_pool,
        lineup_size,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    lines = [
        "| Category | Current Baseline | Recommended Baseline | Change |",
        "| --- | --- | --- | --- |",
    ]
    for category in categories:
        change = candidate_scores[category] - current_scores[category]
        lines.append(
            f"| {category} | {current_scores[category]:+.2f} | {candidate_scores[category]:+.2f} | {change:+.2f} |"
        )
    lines.append(f"| Baseline Total | {sum(current_scores.values()):+.2f} | {sum(candidate_scores.values()):+.2f} | {sum(candidate_scores.values()) - sum(current_scores.values()):+.2f} |")
    lines.append(f"| Min Baseline | {min(current_scores.values()):+.2f} | {min(candidate_scores.values()):+.2f} | {min(candidate_scores.values()) - min(current_scores.values()):+.2f} |")
    return "\n".join(lines)


def pick_best_fit_recommendation(
    recommendations: list[Recommendation],
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: float,
    *,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...] = (),
) -> Recommendation | None:
    if not recommendations:
        return None
    return max(
        recommendations,
        key=lambda recommendation: _fit_key(
            recommendation,
            weights,
            player_pool,
            lineup_size,
            categories=categories,
            lower_is_better=lower_is_better,
        ),
    )


def format_best_fit_markdown(
    *,
    recommendation: Recommendation | None,
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: float,
    current_totals: dict[str, float],
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...] = (),
) -> str:
    if recommendation is None:
        return "No beneficial recommendations found in the current candidate pool."
    baseline_scores = build_strength_scores(
        recommendation.new_totals,
        weights,
        player_pool,
        lineup_size,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    weakest_category = min(baseline_scores, key=baseline_scores.get)
    return "\n".join(
        [
            f"Best fit: add {', '.join(player.name for player in recommendation.added)}; drop {', '.join(player.name for player in recommendation.removed)}.",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| Score | {recommendation.score:.4f} |",
            f"| Baseline Total | {sum(baseline_scores.values()):+.2f} |",
            f"| Min Baseline | {min(baseline_scores.values()):+.2f} |",
            f"| Weakest Category After Swap | {weakest_category} ({baseline_scores[weakest_category]:+.2f}) |",
            "",
            format_baseline_score_comparison_markdown_table(
                current_totals=current_totals,
                candidate_totals=recommendation.new_totals,
                weights=weights,
                player_pool=player_pool,
                lineup_size=lineup_size,
                categories=categories,
                lower_is_better=lower_is_better,
            ),
        ]
    )


def _fit_key(
    recommendation: Recommendation,
    weights: dict[str, float],
    player_pool: list[PlayerProjection],
    lineup_size: int,
    *,
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
) -> tuple[float, float, float]:
    baseline_scores = build_strength_scores(
        recommendation.new_totals,
        weights,
        player_pool,
        lineup_size,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    return (min(baseline_scores.values()), sum(baseline_scores.values()), recommendation.score)
