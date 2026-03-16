from __future__ import annotations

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
