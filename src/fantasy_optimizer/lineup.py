from __future__ import annotations

from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.load_data import DataValidationError, normalize_name
from fantasy_optimizer.models import LineupEntry, PlayerProjection


def is_player_eligible_for_slot(player: PlayerProjection, slot: str) -> bool:
    normalized_slot = slot.strip().upper()
    if normalized_slot == "UTIL":
        return True
    return normalized_slot in player.eligible_positions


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
) -> tuple[list[LineupEntry], float]:
    ordered_slots = sorted(slots, key=lambda slot: (slot == "UTIL", slot))
    eligible_by_slot = {
        slot: [player for player in player_pool if is_player_eligible_for_slot(player, slot)] for slot in ordered_slots
    }
    ordered_slots = sorted(ordered_slots, key=lambda slot: len(eligible_by_slot[slot]))

    best_score = float("-inf")
    best_lineup: list[LineupEntry] = []
    used_names: set[str] = set()

    def dfs(index: int, current_entries: list[LineupEntry]) -> None:
        nonlocal best_score, best_lineup
        if index == len(ordered_slots):
            totals = aggregate_lineup(current_entries)
            score = score_fn(totals)
            if score > best_score:
                best_score = score
                best_lineup = sorted(current_entries, key=lambda entry: slots.index(entry.slot))
            return

        slot = ordered_slots[index]
        for player in eligible_by_slot[slot]:
            if player.normalized_name in used_names:
                continue
            used_names.add(player.normalized_name)
            current_entries.append(LineupEntry(slot=slot, player=player))
            dfs(index + 1, current_entries)
            current_entries.pop()
            used_names.remove(player.normalized_name)

    dfs(0, [])
    if not best_lineup:
        raise DataValidationError("Could not build a legal lineup from the supplied player pool.")
    return best_lineup, best_score
