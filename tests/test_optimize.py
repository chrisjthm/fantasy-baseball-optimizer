from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import LineupEntry, PlayerProjection
from fantasy_optimizer.optimize import rank_one_player_replacements


def make_player(name: str, positions: tuple[str, ...], hr: float, rbi: float, avg: float) -> PlayerProjection:
    ab = 500
    hits = round(ab * avg)
    return PlayerProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=positions,
        pa=560,
        ab=ab,
        hits=hits,
        stats={"R": 70, "2B": 20, "3B": 1, "HR": hr, "RBI": rbi, "SB": 5, "BB": 50},
        source="test",
    )


def test_rank_one_player_replacements_prefers_better_swap():
    lineup = [
        LineupEntry(slot="1B", player=make_player("Starter A", ("1B",), 20, 70, 0.260)),
        LineupEntry(slot="LF", player=make_player("Starter B", ("LF",), 15, 60, 0.250)),
    ]
    baseline_totals = aggregate_lineup(lineup)
    candidates = [
        make_player("Bench Upgrade", ("1B",), 30, 95, 0.290),
        make_player("Bench Sidegrade", ("LF",), 15, 62, 0.252),
    ]
    weights = {"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.2, "RBI": 1.2, "SB": 0.8, "BB": 1.0, "AVG": 1.0}

    recommendations = rank_one_player_replacements(lineup, candidates, baseline_totals, weights)

    assert recommendations[0].add.name == "Bench Upgrade"
    assert recommendations[0].drop.name == "Starter A"
    assert recommendations[0].slot == "1B"
