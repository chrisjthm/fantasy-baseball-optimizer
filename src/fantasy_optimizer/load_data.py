from __future__ import annotations

import csv
import json
import unicodedata
from pathlib import Path

import yaml

from fantasy_optimizer.models import (
    COUNTING_CATEGORIES,
    HITTER_CATEGORIES,
    PITCHER_CATEGORIES,
    PITCHER_COUNTING_CATEGORIES,
    CandidateFilterConfig,
    ObjectiveConfig,
    PitcherProjection,
    PlayerProjection,
)


class DataValidationError(ValueError):
    """Raised when an input file does not meet the MVP contract."""


STAT_FIELD_MAP = {
    "PA": {"PA", "pa"},
    "AB": {"AB", "ab"},
    "H": {"H", "h", "Hits"},
    "R": {"R", "runs"},
    "2B": {"2B", "doubles"},
    "3B": {"3B", "triples"},
    "HR": {"HR", "home runs"},
    "RBI": {"RBI", "runs batted in"},
    "SB": {"SB", "stolen bases"},
    "BB": {"BB", "walks"},
    "AVG": {"AVG", "avg", "batting average"},
}

PITCHER_STAT_FIELD_MAP = {
    "IP": {"IP", "ip", "innings pitched"},
    "ER": {"ER", "er", "earned runs"},
    "ERA": {"ERA", "era"},
    "WHIP": {"WHIP", "whip"},
    "BASERUNNERS": {"BASERUNNERS", "baserunners", "wh", "h+bb", "bb+h"},
    "W": {"W", "wins"},
    "SV": {"SV", "saves"},
    "HLD": {"HLD", "holds", "hd"},
    "K": {"K", "so", "strikeouts"},
    "QS": {"QS", "quality starts"},
}

NAME_ALIASES = {"Name", "Player", "player", "Player Name", "player name"}
TEAM_ALIASES = {"Team", "MLB Team", "team"}
POSITION_ALIASES = {"Positions", "Eligible Positions", "Position", "position", "positions"}


def normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    cleaned = "".join(ch for ch in normalized.lower() if ch.isalnum())
    return cleaned


def resolve_name(value: str, aliases: dict[str, str] | None = None) -> str:
    normalized = normalize_name(value)
    if aliases and normalized in aliases:
        return aliases[normalized]
    return normalized


def parse_positions(value: str) -> tuple[str, ...]:
    positions = []
    for raw in value.split(","):
        position = raw.strip().upper()
        if not position:
            continue
        if position == "UTIL":
            positions.append("UTIL")
        else:
            positions.append(position)
    return tuple(dict.fromkeys(positions))


def _detect_delimiter(path: Path) -> str:
    return "\t" if path.suffix.lower() == ".tsv" else ","


def _read_rows(path: str | Path) -> list[dict[str, str]]:
    file_path = Path(path)
    delimiter = _detect_delimiter(file_path)
    with file_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        return list(reader)


def _pick_column(fieldnames: list[str], aliases: set[str], required: bool = True) -> str | None:
    for field in fieldnames:
        if field in aliases:
            return field
    lowered = {field.lower(): field for field in fieldnames}
    for alias in aliases:
        if alias.lower() in lowered:
            return lowered[alias.lower()]
    if required:
        raise DataValidationError(f"Missing required column. Expected one of: {sorted(aliases)}")
    return None


def load_roster_positions(path: str | Path, aliases: dict[str, str] | None = None) -> dict[str, tuple[str, ...]]:
    rows = _read_rows(path)
    if not rows:
        return {}
    fieldnames = list(rows[0].keys())
    name_column = _pick_column(fieldnames, NAME_ALIASES)
    positions_column = _pick_column(fieldnames, POSITION_ALIASES)

    positions_by_name: dict[str, tuple[str, ...]] = {}
    for row in rows:
        name = (row.get(name_column) or "").strip()
        positions = parse_positions(row.get(positions_column, ""))
        if not name or not positions:
            continue
        positions_by_name[resolve_name(name, aliases)] = positions
    return positions_by_name


def load_name_aliases(path: str | Path | None) -> dict[str, str]:
    if not path:
        return {}
    with Path(path).open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise DataValidationError("Alias config must be a mapping of alternate name to canonical name.")
    return {normalize_name(alias): normalize_name(canonical) for alias, canonical in data.items()}


def load_name_list(path: str | Path, aliases: dict[str, str] | None = None) -> set[str]:
    rows = _read_rows(path)
    if not rows:
        return set()
    fieldnames = list(rows[0].keys())
    name_column = _pick_column(fieldnames, NAME_ALIASES)
    return {resolve_name((row.get(name_column) or "").strip(), aliases) for row in rows if (row.get(name_column) or "").strip()}


def load_hitter_projections(
    path: str | Path,
    *,
    source: str,
    fallback_positions: dict[str, tuple[str, ...]] | None = None,
    aliases: dict[str, str] | None = None,
) -> dict[str, PlayerProjection]:
    rows = _read_rows(path)
    if not rows:
        raise DataValidationError(f"No rows found in {path}")

    fieldnames = list(rows[0].keys())
    name_column = _pick_column(fieldnames, NAME_ALIASES)
    team_column = _pick_column(fieldnames, TEAM_ALIASES, required=False)
    positions_column = _pick_column(fieldnames, POSITION_ALIASES, required=False)
    stat_columns = {stat: _pick_column(fieldnames, aliases) for stat, aliases in STAT_FIELD_MAP.items()}

    players: dict[str, PlayerProjection] = {}
    for row in rows:
        raw_name = (row.get(name_column) or "").strip()
        if not raw_name:
            continue

        normalized_name = resolve_name(raw_name, aliases)
        raw_positions = row.get(positions_column, "") if positions_column else ""
        positions = parse_positions(raw_positions)
        if not positions and fallback_positions:
            positions = fallback_positions.get(normalized_name, ())
        if not positions:
            continue

        stats = {stat: _parse_float(row.get(column, "")) for stat, column in stat_columns.items()}
        if stats["AB"] <= 0:
            raise DataValidationError(f"{raw_name} is missing a usable AB value in {path}")
        if stats["H"] < 0:
            raise DataValidationError(f"{raw_name} is missing a usable H value in {path}")

        players[normalized_name] = PlayerProjection(
            name=raw_name,
            normalized_name=normalized_name,
            team=(row.get(team_column) or "").strip() if team_column else "",
            eligible_positions=positions,
            pa=stats["PA"],
            ab=stats["AB"],
            hits=stats["H"],
            stats={stat: stats[stat] for stat in COUNTING_CATEGORIES},
            source=source,
        )
    if not players:
        raise DataValidationError(
            f"No hitter rows with usable positions were found in {path}. "
            "Provide a Positions column or a fallback roster file."
        )
    return players


def load_pitcher_projections(
    path: str | Path,
    *,
    source: str,
    fallback_positions: dict[str, tuple[str, ...]] | None = None,
    aliases: dict[str, str] | None = None,
) -> dict[str, PitcherProjection]:
    rows = _read_rows(path)
    if not rows:
        raise DataValidationError(f"No rows found in {path}")

    fieldnames = list(rows[0].keys())
    name_column = _pick_column(fieldnames, NAME_ALIASES)
    team_column = _pick_column(fieldnames, TEAM_ALIASES, required=False)
    positions_column = _pick_column(fieldnames, POSITION_ALIASES, required=False)
    stat_columns = {stat: _pick_column(fieldnames, aliases, required=False) for stat, aliases in PITCHER_STAT_FIELD_MAP.items()}

    players: dict[str, PitcherProjection] = {}
    for row in rows:
        raw_name = (row.get(name_column) or "").strip()
        if not raw_name:
            continue

        normalized_name = resolve_name(raw_name, aliases)
        raw_positions = row.get(positions_column, "") if positions_column else ""
        positions = parse_positions(raw_positions)
        if not positions and fallback_positions:
            positions = fallback_positions.get(normalized_name, ())
        if not positions:
            continue

        ip = _parse_float(row.get(stat_columns["IP"], "")) if stat_columns["IP"] else 0.0
        if ip <= 0:
            raise DataValidationError(f"{raw_name} is missing a usable IP value in {path}")

        earned_runs = _derive_earned_runs(raw_name, row, stat_columns, ip, path)
        baserunners = _derive_baserunners(raw_name, row, stat_columns, ip, path)
        stats = {
            stat: _parse_float(row.get(stat_columns[stat], "")) if stat_columns[stat] else 0.0
            for stat in PITCHER_COUNTING_CATEGORIES
        }

        players[normalized_name] = PitcherProjection(
            name=raw_name,
            normalized_name=normalized_name,
            team=(row.get(team_column) or "").strip() if team_column else "",
            eligible_positions=positions,
            ip=ip,
            earned_runs=earned_runs,
            baserunners=baserunners,
            stats=stats,
            source=source,
        )
    if not players:
        raise DataValidationError(
            f"No pitcher rows with usable positions were found in {path}. "
            "Provide a Positions column or a fallback roster file."
        )
    return players


def load_lineup_config(path: str | Path, section: str | None = None) -> tuple[list[str], dict[str, str], list[dict[str, str]]]:
    file_path = Path(path)
    with file_path.open(encoding="utf-8") as handle:
        if file_path.suffix.lower() == ".json":
            data = json.load(handle)
        else:
            data = yaml.safe_load(handle)

    if not isinstance(data, dict):
        raise DataValidationError("Lineup config must be a mapping.")
    if section:
        data = _select_section(data, section, "lineup")

    if "starters" in data:
        starters = data["starters"]
        slots = data.get("slots") or list(starters.keys())
    else:
        starters = data
        slots = list(starters.keys())

    if not isinstance(starters, dict):
        raise DataValidationError("Lineup starters must be a slot-to-player mapping.")

    normalized_slots = [str(slot).strip().upper() for slot in slots]
    lineup = {str(slot).strip().upper(): str(player).strip() for slot, player in starters.items()}
    bench = _parse_bench_entries(data.get("bench", []))
    return normalized_slots, lineup, bench


def load_objective_config(path: str | Path, categories: tuple[str, ...] = HITTER_CATEGORIES, section: str | None = None) -> ObjectiveConfig:
    with Path(path).open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict) or "weights" not in data or not isinstance(data["weights"], dict):
        if not isinstance(data, dict):
            raise DataValidationError("Weights config must contain a top-level 'weights' mapping.")
    if section:
        data = _select_section(data, section, "objective")
    if "weights" not in data or not isinstance(data["weights"], dict):
        raise DataValidationError("Weights config must contain a top-level 'weights' mapping.")

    weights = {}
    for category in categories:
        weights[category] = float(data["weights"].get(category, 1.0))
    targets = {}
    if "targets" in data:
        if not isinstance(data["targets"], dict):
            raise DataValidationError("Objective targets must be a mapping when provided.")
        for category in categories:
            if category in data["targets"]:
                targets[category] = float(data["targets"][category])
    mode = str(data.get("mode", "raw_gain")).strip().lower()
    return ObjectiveConfig(mode=mode, weights=weights, targets=targets)


def load_candidate_filter_config(path: str | Path | None) -> CandidateFilterConfig:
    if not path:
        return CandidateFilterConfig(source="all", min_pa=0.0, positions=(), allow=(), block=(), limit=None)
    with Path(path).open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise DataValidationError("Candidate config must be a mapping.")
    positions = tuple(str(position).strip().upper() for position in data.get("positions", []))
    allow = tuple(normalize_name(name) for name in data.get("allow", []))
    block = tuple(normalize_name(name) for name in data.get("block", []))
    limit = data.get("limit")
    return CandidateFilterConfig(
        source=str(data.get("source", "all")).strip().lower(),
        min_pa=float(data.get("min_pa", 0.0)),
        positions=positions,
        allow=allow,
        block=block,
        limit=int(limit) if limit is not None else None,
    )


def load_league_lineup_slots(path: str | Path) -> dict[str, list[str]]:
    rows = _read_rows(path)
    if not rows:
        raise DataValidationError(f"No rows found in {path}")

    setting_column = _pick_column(list(rows[0].keys()), {"Setting"})
    value_column = _pick_column(list(rows[0].keys()), {"Value"})
    roster_positions = None
    for row in rows:
        if (row.get(setting_column) or "").strip() == "Roster Positions":
            roster_positions = (row.get(value_column) or "").strip()
            break
    if roster_positions is None:
        raise DataValidationError(f"Could not find 'Roster Positions' in {path}")

    hitters: list[str] = []
    pitchers: list[str] = []
    hitter_counts: dict[str, int] = {}
    pitcher_counts: dict[str, int] = {}
    for raw_slot in roster_positions.split(","):
        slot = raw_slot.strip().upper()
        if not slot or slot in {"BN", "IL"}:
            continue
        if slot in {"SP", "RP", "P"}:
            pitchers.append(_numbered_slot(slot, pitcher_counts))
        else:
            hitters.append(_numbered_slot(slot, hitter_counts) if hitter_counts.get(slot, 0) > 0 else _numbered_slot(slot, hitter_counts))
    return {"hitters": hitters, "pitchers": pitchers}


def load_weights(path: str | Path) -> dict[str, float]:
    return load_objective_config(path).weights


def _parse_float(value: str | None) -> float:
    text = (value or "").strip()
    if text in {"", "-", "--"}:
        return 0.0
    return float(text.replace(",", ""))


def _select_section(data: dict, section: str, config_name: str) -> dict:
    if section not in data:
        return data
    subsection = data[section]
    if not isinstance(subsection, dict):
        raise DataValidationError(f"{config_name.title()} section '{section}' must be a mapping.")
    return subsection


def _numbered_slot(slot: str, counts: dict[str, int]) -> str:
    counts[slot] = counts.get(slot, 0) + 1
    if counts[slot] == 1 and slot not in {"SP", "RP", "P"}:
        return slot
    return f"{slot}{counts[slot]}"


def _parse_bench_entries(raw_bench) -> list[dict[str, str]]:
    if raw_bench is None or raw_bench == []:
        return []
    if not isinstance(raw_bench, list):
        raise DataValidationError("Lineup bench must be a list of player names or {player} mappings.")

    bench_entries: list[dict[str, str]] = []
    for index, item in enumerate(raw_bench, start=1):
        if isinstance(item, str):
            player = item.strip()
            if not player:
                raise DataValidationError(f"Bench entry {index} must include a player name.")
            bench_entries.append({"player": player})
            continue
        if not isinstance(item, dict):
            raise DataValidationError(f"Bench entry {index} must be a player name or mapping.")
        player = str(item.get("player") or item.get("name") or "").strip()
        if not player:
            raise DataValidationError(f"Bench entry {index} must include a player.")
        bench_entries.append({"player": player})
    return bench_entries


def _derive_earned_runs(
    player_name: str,
    row: dict[str, str],
    stat_columns: dict[str, str | None],
    ip: float,
    path: str | Path,
) -> float:
    if stat_columns["ER"]:
        return _parse_float(row.get(stat_columns["ER"], ""))
    if stat_columns["ERA"]:
        era = _parse_float(row.get(stat_columns["ERA"], ""))
        return era * ip / 9.0
    raise DataValidationError(f"{player_name} needs ER or ERA in {path} to compute projected ERA.")


def _derive_baserunners(
    player_name: str,
    row: dict[str, str],
    stat_columns: dict[str, str | None],
    ip: float,
    path: str | Path,
) -> float:
    if stat_columns["BASERUNNERS"]:
        return _parse_float(row.get(stat_columns["BASERUNNERS"], ""))
    if stat_columns["WHIP"]:
        whip = _parse_float(row.get(stat_columns["WHIP"], ""))
        return whip * ip
    raise DataValidationError(f"{player_name} needs BASERUNNERS or WHIP in {path} to compute projected WHIP.")
