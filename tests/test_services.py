from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import ObjectiveConfig, PitcherProjection, PlayerProjection
from fantasy_optimizer.objective import build_category_context, build_pitcher_category_context
from fantasy_optimizer.report import build_strength_scores
from fantasy_optimizer.services import (
    AnalysisRequest,
    ProjectionRefreshRequest,
    analyze_transaction_impact,
    refresh_projection_prereqs,
    run_analysis,
)


def make_hitter(name: str, positions: tuple[str, ...], *, hr: float, sb: float, avg: float) -> PlayerProjection:
    ab = 500
    hits = round(ab * avg)
    return PlayerProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=positions,
        pa=575,
        ab=ab,
        hits=hits,
        stats={"R": 80, "2B": 24, "3B": 2, "HR": hr, "RBI": 82, "SB": sb, "BB": 55},
        source="test",
    )


def make_pitcher(name: str, positions: tuple[str, ...], *, era: float, whip: float, strikeouts: float) -> PitcherProjection:
    ip = 180.0
    return PitcherProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=positions,
        ip=ip,
        earned_runs=era * ip / 9.0,
        baserunners=whip * ip,
        stats={"W": 12, "SV": 0, "HLD": 0, "K": strikeouts, "QS": 16},
        source="test",
    )


def test_run_analysis_returns_structured_result(tmp_path):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t140\t80\t25\t2\t20\t75\t10\t60\t0.280\n"
        "Upgrade Bat\t620\t510\t150\t90\t30\t3\t28\t88\t12\t70\t0.294\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter Bat\t1B\nUpgrade Bat\t1B\n", encoding="utf-8")
    lineup_path = tmp_path / "lineup.yaml"
    lineup_path.write_text("1B: Starter Bat\n", encoding="utf-8")
    weights_path = tmp_path / "weights.yaml"
    weights_path.write_text("weights:\n  HR: 1.0\n", encoding="utf-8")
    markdown_path = tmp_path / "report.md"

    result = run_analysis(
        AnalysisRequest(
            analysis_mode="hitters",
            hitters=str(hitters_path),
            roster=str(roster_path),
            lineup=str(lineup_path),
            weights=str(weights_path),
            export_markdown=str(markdown_path),
            top_n=3,
        )
    )

    assert len(result.sections) == 1
    assert "Hitter Analysis" in result.console_output
    assert result.markdown_report is not None
    assert markdown_path.read_text(encoding="utf-8").startswith("# Fantasy Baseball Optimizer Report")


def test_refresh_projection_prereqs_returns_output_paths(tmp_path, monkeypatch):
    captured = {}

    def fake_refresh(config):
        captured["config"] = config
        return {
            "hitters_output": str(tmp_path / "hitters.tsv"),
            "pitchers_output": str(tmp_path / "pitchers.tsv"),
        }

    monkeypatch.setattr("fantasy_optimizer.services.refresh_fangraphs_projections", fake_refresh)

    result = refresh_projection_prereqs(
        ProjectionRefreshRequest(
            headless=False,
            hitter_output=str(tmp_path / "hitters.tsv"),
            pitcher_output=str(tmp_path / "pitchers.tsv"),
        )
    )

    assert result.outputs["hitters_output"].endswith("hitters.tsv")
    assert result.outputs["pitchers_output"].endswith("pitchers.tsv")
    assert captured["config"].headless is False


def test_analyze_transaction_impact_recomputes_hitter_lineup():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    bench = make_hitter("Bench Bat", ("UTIL",), hr=12, sb=7, avg=0.255)
    free_agent = make_hitter("Free Agent", ("1B",), hr=32, sb=11, avg=0.290)
    player_pool = [starter, bench, free_agent]
    current_totals = {
        "R": 160.0,
        "2B": 48.0,
        "3B": 4.0,
        "HR": 32.0,
        "RBI": 164.0,
        "SB": 12.0,
        "BB": 110.0,
        "AVG": (starter.hits + bench.hits) / (starter.ab + bench.ab),
    }
    section = {
        "slug": "hitters",
        "slots": ["1B", "UTIL"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights={category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")},
        "player_pool": player_pool,
        "lineup_size": 2,
        "current_team_pool": [starter, bench],
        "available_players": [free_agent],
        "strength_scores": build_strength_scores(current_totals, {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}, player_pool, 2),
    }

    result = analyze_transaction_impact(section, added_player_name="Free Agent", removed_player_name="Starter Bat")

    assert result.added_player_name == "Free Agent"
    assert result.removed_player_name == "Starter Bat"
    assert [row["player"] for row in result.lineup_rows] == ["Free Agent", "Bench Bat"]
    assert result.raw_deltas["HR"] > 0
    assert result.strength_score_changes["HR"] > 0


def test_analyze_transaction_impact_recomputes_pitcher_staff_usage():
    current_sp = make_pitcher("Current SP", ("SP",), era=3.80, whip=1.24, strikeouts=170)
    current_rp = make_pitcher("Current RP", ("RP",), era=3.10, whip=1.10, strikeouts=95)
    free_agent = make_pitcher("Free Agent SP", ("SP",), era=3.20, whip=1.08, strikeouts=220)
    player_pool = [current_sp, current_rp, free_agent]
    current_totals = {"W": 24.0, "SV": 0.0, "HLD": 0.0, "K": 265.0, "QS": 32.0, "ERA": 3.45, "WHIP": 1.17}
    weights = {category: 1.0 for category in ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP")}
    section = {
        "slug": "pitchers",
        "slots": ["SP", "RP"],
        "categories": ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
        "lower_is_better": ("ERA", "WHIP"),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_pitcher_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 2.0,
        "current_team_pool": [current_sp, current_rp],
        "available_players": [free_agent],
        "strength_scores": build_strength_scores(
            current_totals,
            weights,
            player_pool,
            2.0,
            categories=("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
            lower_is_better=("ERA", "WHIP"),
        ),
    }

    result = analyze_transaction_impact(section, added_player_name="Free Agent SP", removed_player_name="Current SP")

    assert result.added_player_name == "Free Agent SP"
    assert result.raw_deltas["K"] > 0
    assert result.raw_deltas["ERA"] < 0
    assert result.strength_score_changes["ERA"] > 0
