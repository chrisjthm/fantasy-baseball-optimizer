from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import LineupEntry, PlayerProjection


def make_player(name: str, ab: float, hits: float, hr: float) -> PlayerProjection:
    return PlayerProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=("UTIL",),
        pa=ab + 50,
        ab=ab,
        hits=hits,
        stats={"R": 80, "2B": 20, "3B": 2, "HR": hr, "RBI": 70, "SB": 5, "BB": 50},
        source="test",
    )


def test_aggregate_lineup_uses_weighted_avg():
    lineup = [
        LineupEntry(slot="UTIL", player=make_player("A", 500, 150, 20)),
        LineupEntry(slot="UTIL2", player=make_player("B", 100, 20, 5)),
    ]
    totals = aggregate_lineup(lineup)

    assert totals["HR"] == 25
    assert round(totals["AVG"], 3) == 0.283
