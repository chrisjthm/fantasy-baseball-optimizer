from __future__ import annotations

from dataclasses import dataclass

from fantasy_optimizer.aggregate import aggregate_pitcher_lineup
from fantasy_optimizer.lineup import canonicalize_slot, find_best_lineup
from fantasy_optimizer.models import (
    PITCHER_CATEGORIES,
    PITCHER_COUNTING_CATEGORIES,
    PITCHER_NEGATIVE_CATEGORIES,
    LineupEntry,
    ObjectiveConfig,
    PitcherProjection,
)
from fantasy_optimizer.report import build_strength_scores


DEFAULT_SP_CYCLE_DAYS = 5.0


@dataclass(frozen=True)
class PitcherUsageContext:
    effective_lineup_size: float
    sp_capacity_slots: int
    rp_capacity_slots: int


def aggregate_pitcher_staff(
    roster_pool: list[PitcherProjection],
    active_lineup: list[LineupEntry],
    slots: list[str],
    *,
    sp_cycle_days: float = DEFAULT_SP_CYCLE_DAYS,
) -> tuple[dict[str, float], PitcherUsageContext]:
    totals = {category: 0.0 for category in PITCHER_CATEGORIES}
    total_ip = 0.0
    total_earned_runs = 0.0
    total_baserunners = 0.0

    active_rp_entries = _active_rp_entries(active_lineup)
    for entry in active_rp_entries:
        player = entry.player
        for category in PITCHER_COUNTING_CATEGORIES:
            totals[category] += player.stats[category]
        total_ip += player.ip
        total_earned_runs += player.earned_runs
        total_baserunners += player.baserunners

    sp_pool = [player for player in roster_pool if "SP" in player.eligible_positions]
    sp_capacity_slots = _sp_capacity_slots(slots, active_lineup)
    sp_usage_fraction = 0.0
    if sp_pool and sp_capacity_slots > 0:
        sp_usage_fraction = min(1.0, (sp_capacity_slots * sp_cycle_days) / len(sp_pool))
        for player in sp_pool:
            for category in PITCHER_COUNTING_CATEGORIES:
                totals[category] += player.stats[category] * sp_usage_fraction
            total_ip += player.ip * sp_usage_fraction
            total_earned_runs += player.earned_runs * sp_usage_fraction
            total_baserunners += player.baserunners * sp_usage_fraction

    totals["ERA"] = (9.0 * total_earned_runs / total_ip) if total_ip else 0.0
    totals["WHIP"] = (total_baserunners / total_ip) if total_ip else 0.0

    usage = PitcherUsageContext(
        effective_lineup_size=(len(active_rp_entries) + (len(sp_pool) * sp_usage_fraction)),
        sp_capacity_slots=sp_capacity_slots,
        rp_capacity_slots=sum(1 for slot in slots if canonicalize_slot(slot) == "RP"),
    )
    return totals, usage


def find_best_pitcher_active_lineup(
    slots: list[str],
    roster_pool: list[PitcherProjection],
    weights: dict[str, float],
    player_pool: list[PitcherProjection],
) -> tuple[list[LineupEntry], float]:
    score_fn = lambda candidate_totals: sum(  # noqa: E731
        build_strength_scores(
            candidate_totals,
            weights,
            player_pool,
            len(slots),
            categories=PITCHER_CATEGORIES,
            lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
        ).values()
    )
    return find_best_lineup(slots, roster_pool, score_fn, aggregate_fn=aggregate_pitcher_lineup)


def rank_pitcher_one_player_replacements(
    *,
    slots: list[str],
    current_roster_pool: list[PitcherProjection],
    current_active_lineup: list[LineupEntry],
    candidates: list[PitcherProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context,
    player_pool: list[PitcherProjection],
    drop_pool: list[PitcherProjection] | None = None,
):
    from fantasy_optimizer.objective import score_lineup_change
    from fantasy_optimizer.models import Recommendation

    recommendations: list[Recommendation] = []
    current_active_names = {entry.player.normalized_name for entry in current_active_lineup}
    current_roster_names = {player.normalized_name for player in current_roster_pool}
    removable_pitchers = drop_pool or current_roster_pool
    lineup_cache: dict[tuple[str, ...], tuple[list[LineupEntry], dict[str, float]]] = {}

    for candidate in candidates:
        if candidate.normalized_name in current_roster_names:
            continue
        for removed in removable_pitchers:
            next_roster = [player for player in current_roster_pool if player.normalized_name != removed.normalized_name]
            next_roster.append(candidate)
            lineup_key = tuple(sorted(player.normalized_name for player in next_roster))
            if lineup_key in lineup_cache:
                next_lineup, new_totals = lineup_cache[lineup_key]
            else:
                try:
                    next_lineup, _ = find_best_pitcher_active_lineup(slots, next_roster, objective.weights, player_pool)
                except Exception:
                    continue
                new_totals, _ = aggregate_pitcher_staff(next_roster, next_lineup, slots)
                lineup_cache[lineup_key] = (next_lineup, new_totals)
            score, deltas = score_lineup_change(
                baseline_totals,
                new_totals,
                objective,
                context,
                categories=PITCHER_CATEGORIES,
                lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
            )
            if score <= 0:
                continue
            final_names = {entry.player.normalized_name for entry in next_lineup}
            benched = tuple(player for player in next_roster if player.normalized_name not in final_names)
            changed_slots = tuple(entry.slot for entry in next_lineup if entry.player.normalized_name not in current_active_names)
            recommendations.append(
                Recommendation(
                    added=(candidate,),
                    removed=(removed,),
                    slots=changed_slots,
                    score=score,
                    new_totals=new_totals,
                    deltas={category: deltas[category] for category in PITCHER_CATEGORIES},
                    lineup=tuple(next_lineup),
                    benched=benched,
                    objective_mode=objective.mode,
                )
            )

    recommendations.sort(key=lambda item: item.score, reverse=True)
    return _dedupe_one_player_recommendations(recommendations)


def rank_pitcher_two_player_replacements(
    *,
    slots: list[str],
    current_roster_pool: list[PitcherProjection],
    current_active_lineup: list[LineupEntry],
    candidates: list[PitcherProjection],
    baseline_totals: dict[str, float],
    objective: ObjectiveConfig,
    context,
    player_pool: list[PitcherProjection],
    candidate_pair_limit: int,
    drop_pool: list[PitcherProjection] | None = None,
):
    from itertools import combinations

    from fantasy_optimizer.objective import score_lineup_change
    from fantasy_optimizer.models import Recommendation

    recommendations: list[Recommendation] = []
    current_active_names = {entry.player.normalized_name for entry in current_active_lineup}
    current_roster_names = {player.normalized_name for player in current_roster_pool}
    removable_pitchers = drop_pool or current_roster_pool
    lineup_cache: dict[tuple[str, ...], tuple[list[LineupEntry], dict[str, float]]] = {}
    narrowed_candidates = [player for player in candidates if player.normalized_name not in current_roster_names][:candidate_pair_limit]

    for candidate_a, candidate_b in combinations(narrowed_candidates, 2):
        for removed_a, removed_b in combinations(removable_pitchers, 2):
            removed_names = {removed_a.normalized_name, removed_b.normalized_name}
            next_roster = [player for player in current_roster_pool if player.normalized_name not in removed_names]
            next_roster.extend([candidate_a, candidate_b])
            lineup_key = tuple(sorted(player.normalized_name for player in next_roster))
            if lineup_key in lineup_cache:
                next_lineup, new_totals = lineup_cache[lineup_key]
            else:
                try:
                    next_lineup, _ = find_best_pitcher_active_lineup(slots, next_roster, objective.weights, player_pool)
                except Exception:
                    continue
                new_totals, _ = aggregate_pitcher_staff(next_roster, next_lineup, slots)
                lineup_cache[lineup_key] = (next_lineup, new_totals)
            score, deltas = score_lineup_change(
                baseline_totals,
                new_totals,
                objective,
                context,
                categories=PITCHER_CATEGORIES,
                lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
            )
            if score <= 0:
                continue
            final_names = {entry.player.normalized_name for entry in next_lineup}
            benched = tuple(player for player in next_roster if player.normalized_name not in final_names)
            changed_slots = tuple(entry.slot for entry in next_lineup if entry.player.normalized_name not in current_active_names)
            recommendations.append(
                Recommendation(
                    added=(candidate_a, candidate_b),
                    removed=(removed_a, removed_b),
                    slots=changed_slots,
                    score=score,
                    new_totals=new_totals,
                    deltas={category: deltas[category] for category in PITCHER_CATEGORIES},
                    lineup=tuple(next_lineup),
                    benched=benched,
                    objective_mode=objective.mode,
                )
            )

    recommendations.sort(key=lambda item: item.score, reverse=True)
    return recommendations


def prune_pitcher_candidates(
    candidates: list[PitcherProjection],
    *,
    sp_limit: int | None,
    rp_limit: int | None,
) -> list[PitcherProjection]:
    if sp_limit is None and rp_limit is None:
        return candidates

    kept: list[PitcherProjection] = []
    sp_kept = 0
    rp_kept = 0
    for player in candidates:
        is_sp = "SP" in player.eligible_positions
        is_rp = "RP" in player.eligible_positions
        keep = False
        if is_sp and (sp_limit is None or sp_kept < sp_limit):
            keep = True
            sp_kept += 1
        elif is_rp and (rp_limit is None or rp_kept < rp_limit):
            keep = True
            rp_kept += 1
        if keep:
            kept.append(player)
    return kept


def prune_pitcher_drop_candidates(
    roster_pool: list[PitcherProjection],
    *,
    sp_limit: int | None,
    rp_limit: int | None,
) -> list[PitcherProjection]:
    if sp_limit is None and rp_limit is None:
        return roster_pool

    sp_candidates = [player for player in roster_pool if "SP" in player.eligible_positions]
    rp_candidates = [player for player in roster_pool if "SP" not in player.eligible_positions and "RP" in player.eligible_positions]

    selected_names = {
        player.normalized_name
        for player in _take_from_tail(sp_candidates, sp_limit) + _take_from_tail(rp_candidates, rp_limit)
    }
    return [player for player in roster_pool if player.normalized_name in selected_names]


def _take_from_tail(players: list[PitcherProjection], limit: int | None) -> list[PitcherProjection]:
    if limit is None:
        return players
    if limit <= 0:
        return []
    return players[-limit:]


def _dedupe_one_player_recommendations(recommendations):
    best_by_added = {}
    for recommendation in recommendations:
        key = tuple(player.normalized_name for player in recommendation.added)
        current_best = best_by_added.get(key)
        if current_best is None or recommendation.score > current_best.score:
            best_by_added[key] = recommendation
    return sorted(best_by_added.values(), key=lambda item: item.score, reverse=True)


def _active_rp_entries(active_lineup: list[LineupEntry]) -> list[LineupEntry]:
    entries: list[LineupEntry] = []
    for entry in active_lineup:
        canonical_slot = canonicalize_slot(entry.slot)
        if canonical_slot not in {"RP", "P"}:
            continue
        if "RP" not in entry.player.eligible_positions:
            continue
        entries.append(entry)
    return entries


def _sp_capacity_slots(slots: list[str], active_lineup: list[LineupEntry]) -> int:
    total_sp_like_slots = sum(1 for slot in slots if canonicalize_slot(slot) in {"SP", "P"})
    rp_in_generic_pitcher_slots = sum(
        1
        for entry in active_lineup
        if canonicalize_slot(entry.slot) == "P" and "RP" in entry.player.eligible_positions and "SP" not in entry.player.eligible_positions
    )
    return max(0, total_sp_like_slots - rp_in_generic_pitcher_slots)
