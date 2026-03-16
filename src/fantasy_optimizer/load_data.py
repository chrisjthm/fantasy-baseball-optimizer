from __future__ import annotations

import csv
import json
import unicodedata
from pathlib import Path

import yaml

from fantasy_optimizer.models import COUNTING_CATEGORIES, HITTER_CATEGORIES, PlayerProjection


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

NAME_ALIASES = {"Name", "Player", "player", "Player Name", "player name"}
TEAM_ALIASES = {"Team", "MLB Team", "team"}
POSITION_ALIASES = {"Positions", "Eligible Positions", "Position", "position", "positions"}


def normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    cleaned = "".join(ch for ch in normalized.lower() if ch.isalnum())
    return cleaned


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


def load_roster_positions(path: str | Path) -> dict[str, tuple[str, ...]]:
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
        positions_by_name[normalize_name(name)] = positions
    return positions_by_name


def load_hitter_projections(
    path: str | Path,
    *,
    source: str,
    fallback_positions: dict[str, tuple[str, ...]] | None = None,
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

        normalized_name = normalize_name(raw_name)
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


def load_lineup_config(path: str | Path) -> tuple[list[str], dict[str, str]]:
    file_path = Path(path)
    with file_path.open(encoding="utf-8") as handle:
        if file_path.suffix.lower() == ".json":
            data = json.load(handle)
        else:
            data = yaml.safe_load(handle)

    if not isinstance(data, dict):
        raise DataValidationError("Lineup config must be a mapping.")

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
    return normalized_slots, lineup


def load_weights(path: str | Path) -> dict[str, float]:
    with Path(path).open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    if not isinstance(data, dict) or "weights" not in data or not isinstance(data["weights"], dict):
        raise DataValidationError("Weights config must contain a top-level 'weights' mapping.")

    weights = {}
    for category in HITTER_CATEGORIES:
        weights[category] = float(data["weights"].get(category, 1.0))
    return weights


def _parse_float(value: str | None) -> float:
    text = (value or "").strip()
    if text in {"", "-", "--"}:
        return 0.0
    return float(text.replace(",", ""))
