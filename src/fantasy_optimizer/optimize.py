from __future__ import annotations

from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.lineup import is_player_eligible_for_slot
from fantasy_optimizer.models import LineupEntry, Recommendation
from fantasy_optimizer.objective import score_lineup_change


def candidate_pool_from_roster(
    projected_players: dict[str, object],
    lineup_entries: list[LineupEntry],
) -> list:
    starter_names = {entry.player.normalized_name for entry in lineup_entries}
    return [
        player
        for player in projected_players.values()
        if player.normalized_name not in starter_names and any(pos in _hitter_slots() for pos in player.eligible_positions)
    ]


def rank_one_player_replacements(
    lineup_entries: list[LineupEntry],
    candidates: list,
    baseline_totals: dict[str, float],
    weights: dict[str, float],
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []

    for candidate in candidates:
        for index, entry in enumerate(lineup_entries):
            if not is_player_eligible_for_slot(candidate, entry.slot):
                continue
            swapped_lineup = list(lineup_entries)
            swapped_lineup[index] = LineupEntry(slot=entry.slot, player=candidate)
            new_totals = aggregate_lineup(swapped_lineup)
            score, deltas = score_lineup_change(baseline_totals, new_totals, weights)
            if score <= 0:
                continue
            recommendations.append(
                Recommendation(
                    add=candidate,
                    drop=entry.player,
                    slot=entry.slot,
                    score=score,
                    new_totals=new_totals,
                    deltas=deltas,
                )
            )

    recommendations.sort(key=lambda item: (item.score, item.deltas["HR"], item.deltas["RBI"]), reverse=True)
    return recommendations


def _hitter_slots() -> set[str]:
    return {"C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "UTIL"}
