from __future__ import annotations

from fantasy_optimizer.models import COUNTING_CATEGORIES, HITTER_CATEGORIES, LineupEntry, PITCHER_CATEGORIES, PITCHER_COUNTING_CATEGORIES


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


def aggregate_pitcher_lineup(entries: list[LineupEntry]) -> dict[str, float]:
    totals = {category: 0.0 for category in PITCHER_CATEGORIES}
    total_ip = 0.0
    total_earned_runs = 0.0
    total_baserunners = 0.0

    for entry in entries:
        player = entry.player
        for category in PITCHER_COUNTING_CATEGORIES:
            totals[category] += player.stats[category]
        total_ip += player.ip
        total_earned_runs += player.earned_runs
        total_baserunners += player.baserunners

    totals["ERA"] = (9.0 * total_earned_runs / total_ip) if total_ip else 0.0
    totals["WHIP"] = (total_baserunners / total_ip) if total_ip else 0.0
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


def pitcher_contribution_rows(entries: list[LineupEntry]) -> list[dict[str, float | str]]:
    rows = []
    for entry in entries:
        row = {"slot": entry.slot, "player": entry.player.name}
        row.update(entry.player.stats)
        row["ERA"] = (9.0 * entry.player.earned_runs / entry.player.ip) if entry.player.ip else 0.0
        row["WHIP"] = (entry.player.baserunners / entry.player.ip) if entry.player.ip else 0.0
        row["IP"] = entry.player.ip
        rows.append(row)
    return rows
