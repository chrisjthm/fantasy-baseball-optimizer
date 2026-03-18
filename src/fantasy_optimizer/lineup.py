from __future__ import annotations

import re

from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.load_data import DataValidationError, normalize_name
from fantasy_optimizer.models import LineupEntry, PlayerProjection


def is_player_eligible_for_slot(player: PlayerProjection, slot: str) -> bool:
    normalized_slot = canonicalize_slot(slot)
    if normalized_slot == "UTIL":
        return True
    if normalized_slot == "P":
        return any(position in {"SP", "RP", "P"} for position in player.eligible_positions)
    return normalized_slot in player.eligible_positions


def canonicalize_slot(slot: str) -> str:
    normalized_slot = slot.strip().upper()
    if normalized_slot == "UTIL":
        return normalized_slot
    return re.sub(r"[_-]?\d+$", "", normalized_slot)


def build_lineup(
    slots: list[str],
    lineup_config: dict[str, str],
    player_pool: dict[str, PlayerProjection],
) -> list[LineupEntry]:
    errors: list[str] = []
    entries: list[LineupEntry] = []
    seen_players: set[str] = set()

    for slot in slots:
        player_name = lineup_config.get(slot)
        if not player_name:
            errors.append(f"Missing player assignment for slot {slot}.")
            continue
        normalized_name = normalize_name(player_name)
        player = player_pool.get(normalized_name)
        if player is None:
            errors.append(f"{player_name} was not found in the projection data.")
            continue
        if player.normalized_name in seen_players:
            errors.append(f"{player.name} is assigned more than once.")
            continue
        if not is_player_eligible_for_slot(player, slot):
            errors.append(
                f"{player.name} is not eligible for {slot}. Eligible positions: {', '.join(player.eligible_positions)}."
            )
            continue
        seen_players.add(player.normalized_name)
        entries.append(LineupEntry(slot=slot, player=player))

    extra_slots = set(lineup_config) - set(slots)
    for slot in sorted(extra_slots):
        errors.append(f"Unexpected slot in lineup config: {slot}.")

    if errors:
        raise DataValidationError("\n".join(errors))
    return entries


def find_best_lineup(
    slots: list[str],
    player_pool: list[PlayerProjection],
    score_fn,
    aggregate_fn=aggregate_lineup,
) -> tuple[list[LineupEntry], float]:
    ordered_slots = sorted(slots, key=lambda slot: (slot == "UTIL", slot))
    eligible_by_slot = {
        slot: [player for player in player_pool if is_player_eligible_for_slot(player, slot)] for slot in ordered_slots
    }
    ordered_slots = sorted(ordered_slots, key=lambda slot: len(eligible_by_slot[slot]))
    slot_type_counts: dict[str, int] = {}
    for slot in ordered_slots:
        slot_type = canonicalize_slot(slot)
        slot_type_counts[slot_type] = slot_type_counts.get(slot_type, 0) + 1

    best_score = float("-inf")
    best_lineup: list[LineupEntry] = []
    used_names: set[str] = set()
    last_candidate_index_by_type: dict[str, int] = {}
    seen_states: set[tuple[int, frozenset[str]]] = set()

    def dfs(index: int, current_entries: list[LineupEntry]) -> None:
        nonlocal best_score, best_lineup
        if index == len(ordered_slots):
            totals = aggregate_fn(current_entries)
            score = score_fn(totals)
            if score > best_score:
                best_score = score
                best_lineup = sorted(current_entries, key=lambda entry: slots.index(entry.slot))
            return

        state = (index, frozenset(used_names))
        if state in seen_states:
            return
        seen_states.add(state)

        slot = ordered_slots[index]
        slot_type = canonicalize_slot(slot)
        previous_index = last_candidate_index_by_type.get(slot_type, -1)
        for candidate_index, player in enumerate(eligible_by_slot[slot]):
            if player.normalized_name in used_names:
                continue
            if slot_type_counts.get(slot_type, 0) > 1 and candidate_index <= previous_index:
                continue
            used_names.add(player.normalized_name)
            prior_type_index = last_candidate_index_by_type.get(slot_type)
            last_candidate_index_by_type[slot_type] = candidate_index
            current_entries.append(LineupEntry(slot=slot, player=player))
            dfs(index + 1, current_entries)
            current_entries.pop()
            if prior_type_index is None:
                last_candidate_index_by_type.pop(slot_type, None)
            else:
                last_candidate_index_by_type[slot_type] = prior_type_index
            used_names.remove(player.normalized_name)

    dfs(0, [])
    if not best_lineup:
        raise DataValidationError("Could not build a legal lineup from the supplied player pool.")
    return best_lineup, best_score
