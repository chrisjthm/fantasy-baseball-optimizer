from __future__ import annotations

from fantasy_optimizer.models import COUNTING_CATEGORIES, HITTER_CATEGORIES, LineupEntry


def aggregate_lineup(entries: list[LineupEntry]) -> dict[str, float]:
    totals = {category: 0.0 for category in HITTER_CATEGORIES}
    total_hits = 0.0
    total_ab = 0.0

    for entry in entries:
        player = entry.player
        for category in COUNTING_CATEGORIES:
            totals[category] += player.stats[category]
        total_hits += player.hits
        total_ab += player.ab

    totals["AVG"] = total_hits / total_ab if total_ab else 0.0
    return totals


def player_contribution_rows(entries: list[LineupEntry]) -> list[dict[str, float | str]]:
    rows = []
    for entry in entries:
        row = {"slot": entry.slot, "player": entry.player.name}
        row.update(entry.player.stats)
        row["AVG"] = entry.player.hits / entry.player.ab if entry.player.ab else 0.0
        row["PA"] = entry.player.pa
        rows.append(row)
    return rows
