from __future__ import annotations

from dataclasses import dataclass


HITTER_CATEGORIES = ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")
COUNTING_CATEGORIES = ("R", "2B", "3B", "HR", "RBI", "SB", "BB")
PITCHER_CATEGORIES = ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP")
PITCHER_COUNTING_CATEGORIES = ("W", "SV", "HLD", "K", "QS")
PITCHER_NEGATIVE_CATEGORIES = ("ERA", "WHIP")


@dataclass(frozen=True)
class PlayerProjection:
    name: str
    normalized_name: str
    team: str
    eligible_positions: tuple[str, ...]
    pa: float
    ab: float
    hits: float
    stats: dict[str, float]
    source: str


@dataclass(frozen=True)
class PitcherProjection:
    name: str
    normalized_name: str
    team: str
    eligible_positions: tuple[str, ...]
    ip: float
    earned_runs: float
    baserunners: float
    stats: dict[str, float]
    source: str


@dataclass(frozen=True)
class LineupEntry:
    slot: str
    player: PlayerProjection


@dataclass(frozen=True)
class ObjectiveConfig:
    mode: str
    weights: dict[str, float]
    targets: dict[str, float]


@dataclass(frozen=True)
class CandidateFilterConfig:
    source: str
    min_pa: float
    positions: tuple[str, ...]
    allow: tuple[str, ...]
    block: tuple[str, ...]
    limit: int | None


@dataclass(frozen=True)
class Recommendation:
    added: tuple[PlayerProjection, ...]
    removed: tuple[PlayerProjection, ...]
    slots: tuple[str, ...]
    score: float
    new_totals: dict[str, float]
    deltas: dict[str, float]
    lineup: tuple[LineupEntry, ...]
    benched: tuple[PlayerProjection, ...]
    objective_mode: str
