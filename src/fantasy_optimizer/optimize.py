from __future__ import annotations

from itertools import combinations

from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.lineup import find_best_lineup
from fantasy_optimizer.models import CandidateFilterConfig, HITTER_CATEGORIES, LineupEntry, ObjectiveConfig, PlayerProjection, Recommendation
from fantasy_optimizer.objective import CategoryContext, make_lineup_score_fn, score_lineup_change


def build_candidate_pool(
    projected_players: dict[str, PlayerProjection],
    lineup_entries: list[LineupEntry],
    filters: CandidateFilterConfig,
    rostered_names: set[str] | None = None,
    excluded_names: set[str] | None = None,
) -> list[PlayerProjection]:
    starter_names = {entry.player.normalized_name for entry in lineup_entries}
    rostered_names = rostered_names or set()
    excluded_names = excluded_names or set()

    candidates = []
    for player in projected_players.values():
        if player.normalized_name in starter_names:
            continue
        if player.normalized_name in excluded_names:
            continue
        if filters.source == "bench" and player.normalized_name not in rostered_names:
            continue
        if filters.source == "all" and player.normalized_name in rostered_names:
            continue
        if filters.source == "free_agents" and player.normalized_name in rostered_names:
            continue
        if filters.min_pa and player.pa < filters.min_pa:
            continue
        if filters.positions and not any(position in filters.positions for position in player.eligible_positions):
            continue
        if filters.allow and player.normalized_name not in filters.allow:
            continue
        if filters.block and player.normalized_name in filters.block:
            continue
        candidates.append(player)

    candidates.sort(key=lambda player: (player.pa, player.stats["HR"], player.stats["RBI"]), reverse=True)
    if filters.limit is not None:
        candidates = candidates[: filters.limit]
    return candidates


def compute_best_lineup_from_pool(
    slots: list[str],
    player_pool: list[PlayerProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
) -> tuple[list[LineupEntry], float]:
    score_fn = make_lineup_score_fn(baseline_totals, objective, context)
    return find_best_lineup(slots, player_pool, score_fn)


def rank_one_player_replacements(
    slots: list[str],
    lineup_entries: list[LineupEntry],
    candidates: list[PlayerProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []
    current_players = [entry.player for entry in lineup_entries]

    for candidate in candidates:
        pool = [player for player in current_players if player.normalized_name != candidate.normalized_name] + [candidate]
        lineup, recommendation = _recommendation_from_pool(
            slots,
            baseline_totals,
            objective,
            context,
            current_players=current_players,
            pool=pool,
            added=(candidate,),
        )
        if lineup and recommendation:
            recommendations.append(recommendation)

    recommendations.sort(key=lambda item: item.score, reverse=True)
    return recommendations


def rank_two_player_replacements(
    slots: list[str],
    lineup_entries: list[LineupEntry],
    candidates: list[PlayerProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    *,
    candidate_pair_limit: int = 30,
) -> list[Recommendation]:
    current_players = [entry.player for entry in lineup_entries]
    narrowed_candidates = candidates[:candidate_pair_limit]
    recommendations: list[Recommendation] = []

    for candidate_a, candidate_b in combinations(narrowed_candidates, 2):
        pool = [player for player in current_players if player.normalized_name not in {candidate_a.normalized_name, candidate_b.normalized_name}]
        pool.extend([candidate_a, candidate_b])
        lineup, recommendation = _recommendation_from_pool(
            slots,
            baseline_totals,
            objective,
            context,
            current_players=current_players,
            pool=pool,
            added=(candidate_a, candidate_b),
        )
        if lineup and recommendation:
            recommendations.append(recommendation)

    recommendations.sort(key=lambda item: item.score, reverse=True)
    return recommendations


def positional_bottlenecks(slots: list[str], player_pool: list[PlayerProjection]) -> list[str]:
    messages = []
    for slot in slots:
        eligible = sum(1 for player in player_pool if slot == "UTIL" or slot in player.eligible_positions)
        messages.append(f"{slot}: {eligible} eligible hitters")
    return sorted(messages, key=lambda message: int(message.split(": ")[1].split()[0]))


def _recommendation_from_pool(
    slots: list[str],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    *,
    current_players: list[PlayerProjection],
    pool: list[PlayerProjection],
    added: tuple[PlayerProjection, ...],
) -> tuple[list[LineupEntry] | None, Recommendation | None]:
    try:
        lineup, _ = compute_best_lineup_from_pool(slots, pool, baseline_totals, objective, context)
    except Exception:
        return None, None
    new_totals = aggregate_lineup(lineup)
    score, deltas = score_lineup_change(baseline_totals, new_totals, objective, context)
    if score <= 0:
        return lineup, None

    final_names = {entry.player.normalized_name for entry in lineup}
    removed = tuple(player for player in current_players if player.normalized_name not in final_names)
    benched = tuple(player for player in pool if player.normalized_name not in final_names)
    changed_slots = tuple(entry.slot for entry in lineup if entry.player.normalized_name in {player.normalized_name for player in added})
    recommendation = Recommendation(
        added=added,
        removed=removed,
        slots=changed_slots,
        score=score,
        new_totals=new_totals,
        deltas={category: deltas[category] for category in HITTER_CATEGORIES},
        lineup=tuple(lineup),
        benched=benched,
        objective_mode=objective.mode,
    )
    return lineup, recommendation
