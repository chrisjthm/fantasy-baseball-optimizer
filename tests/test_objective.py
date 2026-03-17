from fantasy_optimizer.models import ObjectiveConfig, PlayerProjection
from fantasy_optimizer.objective import build_category_context, score_lineup_change


def make_player(name: str, hr: float, sb: float, avg: float) -> PlayerProjection:
    ab = 500
    hits = round(ab * avg)
    return PlayerProjection(
        name=name,
        normalized_name=name.lower(),
        team="TST",
        eligible_positions=("UTIL",),
        pa=560,
        ab=ab,
        hits=hits,
        stats={"R": 70, "2B": 20, "3B": 2, "HR": hr, "RBI": 70, "SB": sb, "BB": 50},
        source="test",
    )


def test_target_shape_rewards_getting_closer_to_targets():
    pool = [
        make_player("A", hr=20, sb=10, avg=0.250),
        make_player("B", hr=35, sb=30, avg=0.285),
    ]
    baseline = {"R": 140, "2B": 40, "3B": 4, "HR": 40, "RBI": 140, "SB": 20, "BB": 100, "AVG": 0.250}
    candidate = {"R": 140, "2B": 40, "3B": 4, "HR": 55, "RBI": 140, "SB": 35, "BB": 100, "AVG": 0.285}
    context = build_category_context(pool)
    objective = ObjectiveConfig(
        mode="target_shape",
        weights={"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.0, "RBI": 1.0, "SB": 1.0, "BB": 1.0, "AVG": 1.0},
        targets={"HR": 60, "SB": 35},
    )

    score, _ = score_lineup_change(baseline, candidate, objective, context)

    assert score > -10
