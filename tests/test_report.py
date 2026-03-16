from fantasy_optimizer.report import format_strengths_and_weaknesses
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import PlayerProjection


def make_player(name: str, sb: float, hr: float, avg: float) -> PlayerProjection:
    ab = 500
    hits = round(ab * avg)
    return PlayerProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=("UTIL",),
        pa=560,
        ab=ab,
        hits=hits,
        stats={"R": 70, "2B": 20, "3B": 2, "HR": hr, "RBI": 70, "SB": sb, "BB": 50},
        source="test",
    )


def test_strength_summary_is_category_aware():
    player_pool = [
        make_player("A", sb=5, hr=25, avg=0.260),
        make_player("B", sb=6, hr=24, avg=0.258),
        make_player("C", sb=7, hr=23, avg=0.262),
        make_player("D", sb=8, hr=22, avg=0.261),
    ]
    totals = {"R": 280, "2B": 80, "3B": 8, "HR": 94, "RBI": 280, "SB": 80, "BB": 200, "AVG": 0.260}
    weights = {"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.0, "RBI": 1.0, "SB": 1.0, "BB": 1.0, "AVG": 1.0}

    summary = format_strengths_and_weaknesses(totals, weights, player_pool, lineup_size=4)

    assert "SB (" in summary
    assert "Strongest categories vs projected player pool baseline" in summary
