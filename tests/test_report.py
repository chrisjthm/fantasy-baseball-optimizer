from fantasy_optimizer.report import (
    format_baseline_score_comparison_markdown_table,
    format_strengths_and_weaknesses,
    pick_best_fit_recommendation,
)
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import LineupEntry, PlayerProjection, Recommendation
from fantasy_optimizer.models import PitcherProjection
from fantasy_optimizer.report import build_strength_scores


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


def make_pitcher(name: str, era: float, whip: float, k: float) -> PitcherProjection:
    ip = 180
    return PitcherProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=("SP",),
        ip=ip,
        earned_runs=era * ip / 9.0,
        baserunners=whip * ip,
        stats={"W": 10, "SV": 0, "HLD": 0, "K": k, "QS": 15},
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


def test_baseline_score_comparison_table_includes_summary_rows():
    player_pool = [
        make_player("A", sb=5, hr=25, avg=0.260),
        make_player("B", sb=6, hr=24, avg=0.258),
    ]
    weights = {"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.0, "RBI": 1.0, "SB": 1.0, "BB": 1.0, "AVG": 1.0}
    table = format_baseline_score_comparison_markdown_table(
        current_totals={"R": 140, "2B": 40, "3B": 4, "HR": 40, "RBI": 140, "SB": 20, "BB": 100, "AVG": 0.250},
        candidate_totals={"R": 150, "2B": 42, "3B": 4, "HR": 50, "RBI": 150, "SB": 25, "BB": 105, "AVG": 0.270},
        weights=weights,
        player_pool=player_pool,
        lineup_size=2,
        categories=("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
    )

    assert "| Category | Current Baseline | Recommended Baseline | Change |" in table
    assert "| Baseline Total |" in table
    assert "| Min Baseline |" in table


def test_best_fit_prefers_improving_the_weakest_category_floor():
    player_pool = [
        make_player("A", sb=5, hr=25, avg=0.260),
        make_player("B", sb=15, hr=20, avg=0.258),
        make_player("C", sb=30, hr=18, avg=0.262),
    ]
    weights = {"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.0, "RBI": 1.0, "SB": 1.0, "BB": 1.0, "AVG": 1.0}

    def recommendation(name: str, sb: float, hr: float, avg: float) -> Recommendation:
        player = make_player(name, sb=sb, hr=hr, avg=avg)
        return Recommendation(
            added=(player,),
            removed=(),
            slots=("UTIL",),
            score=1.0,
            new_totals={"R": 140, "2B": 40, "3B": 4, "HR": hr, "RBI": 140, "SB": sb, "BB": 100, "AVG": avg},
            deltas={"R": 0, "2B": 0, "3B": 0, "HR": 0, "RBI": 0, "SB": 0, "BB": 0, "AVG": 0},
            lineup=(LineupEntry(slot="UTIL", player=player),),
            benched=(),
            objective_mode="raw_gain",
        )

    power_only = recommendation("Power", sb=8, hr=40, avg=0.260)
    balanced = recommendation("Balanced", sb=25, hr=28, avg=0.262)

    best_fit = pick_best_fit_recommendation(
        [power_only, balanced],
        weights,
        player_pool,
        1,
        categories=("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
    )

    assert best_fit is balanced


def test_pitcher_ratio_baseline_scores_do_not_blow_up_like_counting_stats():
    player_pool = [
        make_pitcher("A", era=3.20, whip=1.08, k=210),
        make_pitcher("B", era=3.40, whip=1.12, k=205),
        make_pitcher("C", era=3.60, whip=1.18, k=195),
        make_pitcher("D", era=3.80, whip=1.22, k=190),
    ]
    weights = {"W": 1.0, "SV": 1.0, "HLD": 1.0, "K": 1.0, "QS": 1.0, "ERA": 1.0, "WHIP": 1.0}
    totals = {"W": 50, "SV": 0, "HLD": 0, "K": 1000, "QS": 75, "ERA": 3.35, "WHIP": 1.10}

    scores = build_strength_scores(
        totals,
        weights,
        player_pool,
        lineup_size=5,
        categories=("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
        lower_is_better=("ERA", "WHIP"),
    )

    assert abs(scores["ERA"]) < 10
    assert abs(scores["WHIP"]) < 10
