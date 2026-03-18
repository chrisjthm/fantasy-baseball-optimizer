from __future__ import annotations

from itertools import combinations

from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.lineup import canonicalize_slot, find_best_lineup
from fantasy_optimizer.models import CandidateFilterConfig, HITTER_CATEGORIES, LineupEntry, ObjectiveConfig, PlayerProjection, Recommendation
from fantasy_optimizer.objective import CategoryContext, make_lineup_score_fn, score_lineup_change


def build_candidate_pool(
    projected_players: dict[str, PlayerProjection],
    lineup_entries: list[LineupEntry],
    filters: CandidateFilterConfig,
    rostered_names: set[str] | None = None,
    excluded_names: set[str] | None = None,
    *,
    sort_results: bool = True,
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
        if filters.min_pa and _player_volume(player) < filters.min_pa:
            continue
        if filters.positions and not any(position in filters.positions for position in player.eligible_positions):
            continue
        if filters.allow and player.normalized_name not in filters.allow:
            continue
        if filters.block and player.normalized_name in filters.block:
            continue
        candidates.append(player)

    if sort_results:
        candidates.sort(key=_candidate_sort_key, reverse=True)
    if filters.limit is not None:
        candidates = candidates[: filters.limit]
    return candidates


def compute_best_lineup_from_pool(
    slots: list[str],
    player_pool: list[PlayerProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
    aggregate_fn=aggregate_lineup,
) -> tuple[list[LineupEntry], float]:
    score_fn = make_lineup_score_fn(
        baseline_totals,
        objective,
        context,
        categories=categories,
        lower_is_better=lower_is_better,
    )
    return find_best_lineup(slots, player_pool, score_fn, aggregate_fn=aggregate_fn)


def rank_one_player_replacements(
    slots: list[str],
    lineup_entries: list[LineupEntry],
    candidates: list[PlayerProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    *,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
    aggregate_fn=aggregate_lineup,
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
            categories=categories,
            lower_is_better=lower_is_better,
            aggregate_fn=aggregate_fn,
        )
        if lineup and recommendation:
            recommendations.append(recommendation)

    recommendations.sort(key=lambda item: item.score, reverse=True)
    return _dedupe_one_player_recommendations(recommendations)


def rank_two_player_replacements(
    slots: list[str],
    lineup_entries: list[LineupEntry],
    candidates: list[PlayerProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context: CategoryContext,
    *,
    candidate_pair_limit: int = 30,
    categories: tuple[str, ...] = HITTER_CATEGORIES,
    lower_is_better: tuple[str, ...] = (),
    aggregate_fn=aggregate_lineup,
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
            categories=categories,
            lower_is_better=lower_is_better,
            aggregate_fn=aggregate_fn,
        )
        if lineup and recommendation:
            recommendations.append(recommendation)

    recommendations.sort(key=lambda item: item.score, reverse=True)
    return recommendations


def positional_bottlenecks(slots: list[str], player_pool: list[PlayerProjection]) -> list[str]:
    messages = []
    for slot in slots:
        canonical_slot = canonicalize_slot(slot)
        eligible = sum(1 for player in player_pool if canonical_slot == "UTIL" or canonical_slot in player.eligible_positions)
        messages.append(f"{slot}: {eligible} eligible players")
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
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
    aggregate_fn,
) -> tuple[list[LineupEntry] | None, Recommendation | None]:
    try:
        lineup, _ = compute_best_lineup_from_pool(
            slots,
            pool,
            baseline_totals,
            objective,
            context,
            categories=categories,
            lower_is_better=lower_is_better,
            aggregate_fn=aggregate_fn,
        )
    except Exception:
        return None, None
    new_totals = aggregate_fn(lineup)
    score, deltas = score_lineup_change(
        baseline_totals,
        new_totals,
        objective,
        context,
        categories=categories,
        lower_is_better=lower_is_better,
    )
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
        deltas={category: deltas[category] for category in categories},
        lineup=tuple(lineup),
        benched=benched,
        objective_mode=objective.mode,
    )
    return lineup, recommendation


def _player_volume(player) -> float:
    return getattr(player, "pa", getattr(player, "ip", 0.0))


def _candidate_sort_key(player) -> tuple[float, float, float]:
    stats = getattr(player, "stats", {})
    if hasattr(player, "pa"):
        return (_player_volume(player), stats.get("HR", 0.0), stats.get("RBI", 0.0))
    return (_player_volume(player), stats.get("K", 0.0), stats.get("QS", 0.0) + stats.get("SV", 0.0) + stats.get("HLD", 0.0))


def _dedupe_one_player_recommendations(recommendations: list[Recommendation]) -> list[Recommendation]:
    best_by_added: dict[tuple[str, ...], Recommendation] = {}
    for recommendation in recommendations:
        key = tuple(player.normalized_name for player in recommendation.added)
        current_best = best_by_added.get(key)
        if current_best is None or recommendation.score > current_best.score:
            best_by_added[key] = recommendation
    return sorted(best_by_added.values(), key=lambda item: item.score, reverse=True)
