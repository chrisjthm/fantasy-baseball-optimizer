from __future__ import annotations

import csv
from pathlib import Path

import yaml

from fantasy_optimizer.aggregate import aggregate_lineup, aggregate_pitcher_lineup
from fantasy_optimizer.lineup import find_best_lineup
from fantasy_optimizer.load_data import (
    DataValidationError,
    load_hitter_projections,
    load_league_lineup_slots,
    load_name_aliases,
    load_objective_config,
    load_pitcher_projections,
    normalize_name,
    parse_positions,
    resolve_name,
)
from fantasy_optimizer.models import HITTER_CATEGORIES, PITCHER_CATEGORIES, PITCHER_NEGATIVE_CATEGORIES
from fantasy_optimizer.objective import build_category_context, build_pitcher_category_context
from fantasy_optimizer.pitcher_model import find_best_pitcher_active_lineup
from fantasy_optimizer.report import build_strength_scores


def populate_lineup_config_for_team(
    *,
    team_name: str,
    weights_config_path: str | Path,
    hitter_projections_path: str | Path,
    pitcher_projections_path: str | Path,
    taken_batters_path: str | Path,
    taken_pitchers_path: str | Path,
    lineup_config_path: str | Path | None = None,
    league_settings_path: str | Path | None = None,
    aliases_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> dict:
    aliases = load_name_aliases(aliases_path)
    config, lineup_path = _load_or_initialize_lineup_config(lineup_config_path, league_settings_path)

    normalized_target_team = normalize_name(team_name)
    batter_rows = _read_team_rows(taken_batters_path, normalized_target_team)
    pitcher_rows = _read_team_rows(taken_pitchers_path, normalized_target_team)
    if not batter_rows and not pitcher_rows:
        raise DataValidationError(f"No rows found for team '{team_name}' in the taken-player files.")

    if "hitters" in config:
        config["hitters"] = _populate_section(
            section_config=config["hitters"],
            projection_loader=load_hitter_projections,
            projections_path=hitter_projections_path,
            taken_rows=batter_rows,
            weights_config_path=weights_config_path,
            aliases=aliases,
            categories=HITTER_CATEGORIES,
            lower_is_better=(),
            aggregate_fn=aggregate_lineup,
            context_builder=build_category_context,
            section_name="hitters",
        )
    if "pitchers" in config:
        config["pitchers"] = _populate_section(
            section_config=config["pitchers"],
            projection_loader=load_pitcher_projections,
            projections_path=pitcher_projections_path,
            taken_rows=pitcher_rows,
            weights_config_path=weights_config_path,
            aliases=aliases,
            categories=PITCHER_CATEGORIES,
            lower_is_better=PITCHER_NEGATIVE_CATEGORIES,
            aggregate_fn=aggregate_pitcher_lineup,
            context_builder=build_pitcher_category_context,
            section_name="pitchers",
        )

    destination = Path(output_path) if output_path else lineup_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return config


def _populate_section(
    *,
    section_config: dict,
    projection_loader,
    projections_path: str | Path,
    taken_rows: list[dict[str, str]],
    weights_config_path: str | Path,
    aliases: dict[str, str],
    categories: tuple[str, ...],
    lower_is_better: tuple[str, ...],
    aggregate_fn,
    context_builder,
    section_name: str,
) -> dict:
    slots = [str(slot).strip().upper() for slot in section_config.get("slots", [])]
    if not slots:
        raise DataValidationError(f"Lineup config section '{section_name}' must define slots.")

    positions_by_name = _positions_from_rows(taken_rows, aliases)
    projected_players = projection_loader(
        projections_path,
        source=f"{section_name}_projections",
        fallback_positions=positions_by_name,
        aliases=aliases,
    )
    team_players = []
    roster_order: list[str] = []
    for row in taken_rows:
        normalized_name = normalize_name(row["Player"])
        player = projected_players.get(normalized_name)
        if player is None:
            continue
        team_players.append(player)
        roster_order.append(player.normalized_name)
    if len(team_players) < len(slots):
        raise DataValidationError(
            f"Not enough projected {section_name} for the requested slots. "
            f"Found {len(team_players)} projected players for {len(slots)} slots."
        )

    objective = load_objective_config(weights_config_path, categories=categories, section=section_name)
    player_pool = list(projected_players.values())
    lineup_size = len(slots)
    if section_name == "pitchers":
        best_lineup, _ = find_best_pitcher_active_lineup(slots, team_players, objective.weights, player_pool)
    else:
        score_fn = lambda totals: sum(  # noqa: E731
            build_strength_scores(
                totals,
                objective.weights,
                player_pool,
                lineup_size,
                categories=categories,
                lower_is_better=lower_is_better,
            ).values()
        )
        best_lineup, _ = find_best_lineup(slots, team_players, score_fn, aggregate_fn=aggregate_fn)
    starter_names = {entry.player.normalized_name for entry in best_lineup}
    starters = {entry.slot: entry.player.name for entry in best_lineup}
    bench = [_display_name_for_order(normalized_name, team_players) for normalized_name in roster_order if normalized_name not in starter_names]
    updated = dict(section_config)
    updated["starters"] = starters
    updated["bench"] = bench
    return updated


def _read_team_rows(path: str | Path, normalized_target_team: str) -> list[dict[str, str]]:
    file_path = Path(path)
    delimiter = "\t" if file_path.suffix.lower() == ".tsv" else ","
    with file_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        return [row for row in reader if normalize_name((row.get("Owner Team") or "").strip()) == normalized_target_team]


def _positions_from_rows(rows: list[dict[str, str]], aliases: dict[str, str]) -> dict[str, tuple[str, ...]]:
    positions_by_name: dict[str, tuple[str, ...]] = {}
    for row in rows:
        name = (row.get("Player") or "").strip()
        positions = parse_positions(row.get("Positions", ""))
        if not name or not positions:
            continue
        positions_by_name[resolve_name(name, aliases)] = positions
    return positions_by_name


def _display_name_for_order(normalized_name: str, team_players: list) -> str:
    for player in team_players:
        if player.normalized_name == normalized_name:
            return player.name
    return normalized_name


def _load_or_initialize_lineup_config(
    lineup_config_path: str | Path | None,
    league_settings_path: str | Path | None,
) -> tuple[dict, Path]:
    if lineup_config_path:
        lineup_path = Path(lineup_config_path)
        with lineup_path.open(encoding="utf-8") as handle:
            config = yaml.safe_load(handle)
        if not isinstance(config, dict):
            raise DataValidationError("Lineup config must be a mapping.")
        return config, lineup_path

    if not league_settings_path:
        raise DataValidationError("Provide either lineup_config_path or league_settings_path.")

    lineup_path = Path("config/current_lineup.yaml")
    slots = load_league_lineup_slots(league_settings_path)
    return (
        {
            "hitters": {"slots": slots["hitters"], "starters": {}, "bench": []},
            "pitchers": {"slots": slots["pitchers"], "starters": {}, "bench": []},
        },
        lineup_path,
    )
