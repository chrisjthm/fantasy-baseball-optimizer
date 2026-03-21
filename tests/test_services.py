import sys

from fantasy_optimizer.load_data import DataValidationError, normalize_name
from fantasy_optimizer.models import ObjectiveConfig, PitcherProjection, PlayerProjection
from fantasy_optimizer.objective import build_category_context, build_pitcher_category_context
from fantasy_optimizer.report import build_strength_scores
from fantasy_optimizer.services import (
    AnalysisRequest,
    ProjectionRefreshRequest,
    TransactionImpactResult,
    WinWinTeamImpact,
    analyze_transaction_impact,
    bootstrap_yahoo_login,
    build_transaction_snapshot,
    discover_trade_targets,
    discover_win_win_trades,
    _bootstrap_helper_command,
    refresh_projection_prereqs,
    run_analysis,
    RefreshRequest,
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


def test_build_transaction_snapshot_skips_recommendation_ranking(tmp_path, monkeypatch):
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

    def fail_rank(*args, **kwargs):
        raise AssertionError("ranking should not run for transaction snapshots")

    monkeypatch.setattr("fantasy_optimizer.services.rank_one_player_replacements", fail_rank)
    monkeypatch.setattr("fantasy_optimizer.services.rank_two_player_replacements", fail_rank)

    result = build_transaction_snapshot(
        AnalysisRequest(
            analysis_mode="hitters",
            hitters=str(hitters_path),
            roster=str(roster_path),
            lineup=str(lineup_path),
            weights=str(weights_path),
        )
    )

    assert len(result.sections) == 1
    assert result.sections[0]["one_player"] == []
    assert result.sections[0]["two_player"] == []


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


def test_bootstrap_helper_command_uses_desktop_entrypoint_from_repo():
    command = _bootstrap_helper_command("config/yahoo_browser.yaml")

    assert command[0] == sys.executable
    assert command[1].endswith("yahoo_bootstrap_helper.py")
    assert command[2:] == ["--config", "config/yahoo_browser.yaml"]


def test_bootstrap_yahoo_login_launches_helper_when_not_waiting(monkeypatch):
    calls = {}

    def fake_launch(request):
        calls["request"] = request

    monkeypatch.setattr("fantasy_optimizer.services._launch_bootstrap_helper", fake_launch)

    request = RefreshRequest(
        config_path="config/yahoo_browser.yaml",
        overrides={"wait_for_confirmation": False},
    )

    bootstrap_yahoo_login(request)

    assert calls["request"] == request


def test_bootstrap_yahoo_login_launches_thread_when_frozen(monkeypatch):
    calls = {}

    monkeypatch.setattr("fantasy_optimizer.services.sys", type("FakeSys", (), {"frozen": True})())

    def fake_launch(request):
        calls["request"] = request

    monkeypatch.setattr("fantasy_optimizer.services._launch_bootstrap_thread", fake_launch)

    request = RefreshRequest(
        config_path="config/yahoo_browser.yaml",
        overrides={"wait_for_confirmation": False},
    )

    bootstrap_yahoo_login(request)

    assert calls["request"] == request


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
        "transaction_candidates": [free_agent],
        "strength_scores": build_strength_scores(current_totals, {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}, player_pool, 2),
    }

    result = analyze_transaction_impact(section, added_player_name="Free Agent", removed_player_name="Starter Bat")

    assert result.added_player_names == ("Free Agent",)
    assert result.removed_player_names == ("Starter Bat",)
    assert [row["player"] for row in result.lineup_rows] == ["Free Agent", "Bench Bat"]
    assert result.raw_deltas["HR"] > 0
    assert result.strength_score_changes["HR"] > 0


def test_analyze_transaction_impact_allows_non_free_agent_external_player():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    bench = make_hitter("Bench Bat", ("UTIL",), hr=12, sb=7, avg=0.255)
    rival = make_hitter("Rival Slugger", ("1B",), hr=35, sb=4, avg=0.285)
    player_pool = [starter, bench, rival]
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
        "available_players": [],
        "transaction_candidates": [rival],
        "strength_scores": build_strength_scores(current_totals, {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}, player_pool, 2),
    }

    result = analyze_transaction_impact(section, added_player_name="Rival Slugger", removed_player_name="Starter Bat")

    assert result.added_player_names == ("Rival Slugger",)
    assert result.raw_deltas["HR"] > 0


def test_analyze_transaction_impact_supports_multi_player_swap():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    bench = make_hitter("Bench Bat", ("UTIL",), hr=12, sb=7, avg=0.255)
    depth = make_hitter("Depth Bat", ("OF",), hr=10, sb=6, avg=0.250)
    upgrade_one = make_hitter("Upgrade One", ("1B",), hr=30, sb=8, avg=0.285)
    upgrade_two = make_hitter("Upgrade Two", ("OF",), hr=24, sb=12, avg=0.278)
    player_pool = [starter, bench, depth, upgrade_one, upgrade_two]
    current_totals = {
        "R": 240.0,
        "2B": 72.0,
        "3B": 6.0,
        "HR": 42.0,
        "RBI": 246.0,
        "SB": 18.0,
        "BB": 165.0,
        "AVG": (starter.hits + bench.hits + depth.hits) / (starter.ab + bench.ab + depth.ab),
    }
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    section = {
        "slug": "hitters",
        "slots": ["1B", "OF", "UTIL"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 3,
        "current_team_pool": [starter, bench, depth],
        "available_players": [upgrade_one, upgrade_two],
        "transaction_candidates": [upgrade_one, upgrade_two],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 3),
    }

    result = analyze_transaction_impact(
        section,
        added_player_names=["Upgrade One", "Upgrade Two"],
        removed_player_names=["Starter Bat", "Depth Bat"],
    )

    assert result.added_player_names == ("Upgrade One", "Upgrade Two")
    assert result.removed_player_names == ("Starter Bat", "Depth Bat")
    assert result.raw_deltas["HR"] > 0


def test_analyze_transaction_impact_allows_promoting_existing_bench_player_without_duplication():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    second_starter = make_hitter("Second Starter", ("OF",), hr=14, sb=4, avg=0.252)
    bench = make_hitter("Bench Bat", ("OF", "UTIL"), hr=18, sb=8, avg=0.275)
    retained = make_hitter("Retained Bat", ("UTIL",), hr=16, sb=6, avg=0.268)
    free_agent = make_hitter("Free Agent", ("1B",), hr=28, sb=10, avg=0.288)
    player_pool = [starter, second_starter, bench, retained, free_agent]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    current_totals = {
        "R": 240.0,
        "2B": 72.0,
        "3B": 6.0,
        "HR": 52.0,
        "RBI": 246.0,
        "SB": 18.0,
        "BB": 165.0,
        "AVG": (starter.hits + second_starter.hits + bench.hits + retained.hits) / (starter.ab + second_starter.ab + bench.ab + retained.ab),
    }
    section = {
        "slug": "hitters",
        "slots": ["1B", "OF", "UTIL"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 3,
        "current_team_pool": [starter, second_starter, bench, retained],
        "available_players": [free_agent],
        "transaction_candidates": [starter, second_starter, bench, retained, free_agent],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 3),
    }

    result = analyze_transaction_impact(
        section,
        added_player_names=["Free Agent", "Bench Bat"],
        removed_player_names=["Starter Bat", "Second Starter"],
    )

    assert result.added_player_names == ("Free Agent", "Bench Bat")
    assert [row["player"] for row in result.lineup_rows].count("Bench Bat") == 1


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
        "transaction_candidates": [free_agent],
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

    assert result.added_player_names == ("Free Agent SP",)
    assert result.raw_deltas["K"] > 0
    assert result.raw_deltas["ERA"] < 0
    assert result.strength_score_changes["ERA"] > 0


def test_discover_trade_targets_returns_ranked_hitter_targets():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    bench = make_hitter("Bench Bat", ("UTIL",), hr=12, sb=7, avg=0.255)
    target_a = make_hitter("Target A", ("1B",), hr=18, sb=15, avg=0.275)
    target_b = make_hitter("Target B", ("1B",), hr=30, sb=2, avg=0.255)
    player_pool = [starter, bench, target_a, target_b]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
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
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 2,
        "current_team_pool": [starter, bench],
        "available_players": [target_a, target_b],
        "transaction_candidates": [starter, bench, target_a, target_b],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 2),
    }

    result = discover_trade_targets(
        section,
        selected_player_name="Starter Bat",
        similarity_tolerance_pct=200.0,
        result_limit=10,
    )

    assert result.selected_player_name == "Starter Bat"
    assert result.candidates
    assert all(candidate.candidate_name != "Starter Bat" for candidate in result.candidates)
    assert all(candidate.candidate_name != "Bench Bat" for candidate in result.candidates)


def test_discover_trade_targets_tolerance_filters_candidates():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    close_target = make_hitter("Close Target", ("1B",), hr=21, sb=5, avg=0.261)
    far_target = make_hitter("Far Target", ("1B",), hr=45, sb=20, avg=0.330)
    player_pool = [starter, close_target, far_target]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    current_totals = {
        "R": 80.0,
        "2B": 24.0,
        "3B": 2.0,
        "HR": 20.0,
        "RBI": 82.0,
        "SB": 5.0,
        "BB": 55.0,
        "AVG": starter.hits / starter.ab,
    }
    section = {
        "slug": "hitters",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [close_target, far_target],
        "transaction_candidates": [starter, close_target, far_target],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
    }

    tight = discover_trade_targets(section, selected_player_name="Starter Bat", similarity_tolerance_pct=5.0, result_limit=10)
    wide = discover_trade_targets(section, selected_player_name="Starter Bat", similarity_tolerance_pct=500.0, result_limit=10)

    assert [candidate.candidate_name for candidate in tight.candidates] == ["Close Target"]
    assert len(wide.candidates) >= 2


def test_discover_trade_targets_prefers_weaker_category_improvement_in_ranking(monkeypatch):
    starter = make_hitter("Starter Bat", ("1B",), hr=25, sb=3, avg=0.260)
    speed_target = make_hitter("Speed Target", ("1B",), hr=20, sb=15, avg=0.262)
    power_target = make_hitter("Power Target", ("1B",), hr=32, sb=2, avg=0.261)
    player_pool = [starter, speed_target, power_target]
    weights = {"R": 1.0, "2B": 0.2, "3B": 0.2, "HR": 1.0, "RBI": 1.0, "SB": 3.0, "BB": 0.2, "AVG": 1.0}
    current_totals = {
        "R": 80.0,
        "2B": 24.0,
        "3B": 2.0,
        "HR": 25.0,
        "RBI": 82.0,
        "SB": 3.0,
        "BB": 55.0,
        "AVG": starter.hits / starter.ab,
    }
    section = {
        "slug": "hitters",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [speed_target, power_target],
        "transaction_candidates": [starter, speed_target, power_target],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
    }

    def fake_transaction(section_arg, *, added_player_name=None, removed_player_name=None, **kwargs):
        del section_arg, removed_player_name, kwargs
        if added_player_name == "Speed Target":
            return TransactionImpactResult(
                added_player_names=("Speed Target",),
                removed_player_names=("Starter Bat",),
                score=0.20,
                current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": -1.5, "BB": 0.0, "AVG": 0.0},
                new_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": 0.5, "BB": 0.0, "AVG": 0.0},
                strength_score_changes={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": 2.0, "BB": 0.0, "AVG": 0.0},
                current_totals=current_totals,
                new_totals={**current_totals, "SB": 15.0},
                raw_deltas={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": -5.0, "RBI": 0.0, "SB": 12.0, "BB": 0.0, "AVG": 0.002},
                lineup_rows=[{"slot": "1B", "player": "Speed Target", "R": 80.0, "2B": 24.0, "3B": 2.0, "HR": 20.0, "RBI": 82.0, "SB": 15.0, "BB": 55.0, "AVG": 0.262}],
                benched_names=(),
            )
        return TransactionImpactResult(
            added_player_names=("Power Target",),
            removed_player_names=("Starter Bat",),
            score=0.30,
            current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": -1.5, "BB": 0.0, "AVG": 0.0},
            new_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 2.5, "RBI": 0.0, "SB": -1.0, "BB": 0.0, "AVG": 0.0},
            strength_score_changes={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 2.5, "RBI": 0.0, "SB": 0.5, "BB": 0.0, "AVG": 0.0},
            current_totals=current_totals,
            new_totals={**current_totals, "HR": 32.0, "SB": 2.0},
            raw_deltas={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 7.0, "RBI": 0.0, "SB": -1.0, "BB": 0.0, "AVG": 0.001},
            lineup_rows=[{"slot": "1B", "player": "Power Target", "R": 80.0, "2B": 24.0, "3B": 2.0, "HR": 32.0, "RBI": 82.0, "SB": 2.0, "BB": 55.0, "AVG": 0.261}],
            benched_names=(),
        )

    def fake_value_score(player, weights_arg, context_arg, *, categories, lower_is_better):
        del weights_arg, context_arg, categories, lower_is_better
        scores = {
            "Starter Bat": 10.0,
            "Speed Target": 10.2,
            "Power Target": 10.1,
        }
        return scores[player.name]

    monkeypatch.setattr("fantasy_optimizer.services.analyze_transaction_impact", fake_transaction)
    monkeypatch.setattr("fantasy_optimizer.services._weighted_player_value_score", fake_value_score)

    result = discover_trade_targets(section, selected_player_name="Starter Bat", similarity_tolerance_pct=200.0, result_limit=10)

    assert result.candidates[0].candidate_name == "Speed Target"


def test_discover_trade_targets_can_prioritize_overall_team_fit_in_ranking(monkeypatch):
    starter = make_hitter("Starter Bat", ("1B",), hr=25, sb=3, avg=0.260)
    speed_target = make_hitter("Speed Target", ("1B",), hr=20, sb=15, avg=0.262)
    power_target = make_hitter("Power Target", ("1B",), hr=32, sb=2, avg=0.261)
    player_pool = [starter, speed_target, power_target]
    weights = {"R": 1.0, "2B": 0.2, "3B": 0.2, "HR": 1.0, "RBI": 1.0, "SB": 3.0, "BB": 0.2, "AVG": 1.0}
    current_totals = {
        "R": 80.0,
        "2B": 24.0,
        "3B": 2.0,
        "HR": 25.0,
        "RBI": 82.0,
        "SB": 3.0,
        "BB": 55.0,
        "AVG": starter.hits / starter.ab,
    }
    section = {
        "slug": "hitters",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [speed_target, power_target],
        "transaction_candidates": [starter, speed_target, power_target],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
    }

    def fake_transaction(section_arg, *, added_player_name=None, removed_player_name=None, **kwargs):
        del section_arg, removed_player_name, kwargs
        if added_player_name == "Speed Target":
            return TransactionImpactResult(
                added_player_names=("Speed Target",),
                removed_player_names=("Starter Bat",),
                score=0.20,
                current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": -1.5, "BB": 0.0, "AVG": 0.0},
                new_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": 0.5, "BB": 0.0, "AVG": 0.0},
                strength_score_changes={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": 2.0, "BB": 0.0, "AVG": 0.0},
                current_totals=current_totals,
                new_totals={**current_totals, "SB": 15.0},
                raw_deltas={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": -5.0, "RBI": 0.0, "SB": 12.0, "BB": 0.0, "AVG": 0.002},
                lineup_rows=[{"slot": "1B", "player": "Speed Target", "R": 80.0, "2B": 24.0, "3B": 2.0, "HR": 20.0, "RBI": 82.0, "SB": 15.0, "BB": 55.0, "AVG": 0.262}],
                benched_names=(),
            )
        return TransactionImpactResult(
            added_player_names=("Power Target",),
            removed_player_names=("Starter Bat",),
            score=0.30,
            current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": -1.5, "BB": 0.0, "AVG": 0.0},
            new_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 2.5, "RBI": 0.0, "SB": -1.0, "BB": 0.0, "AVG": 0.0},
            strength_score_changes={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 2.5, "RBI": 0.0, "SB": 0.5, "BB": 0.0, "AVG": 0.0},
            current_totals=current_totals,
            new_totals={**current_totals, "HR": 32.0, "SB": 2.0},
            raw_deltas={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 7.0, "RBI": 0.0, "SB": -1.0, "BB": 0.0, "AVG": 0.001},
            lineup_rows=[{"slot": "1B", "player": "Power Target", "R": 80.0, "2B": 24.0, "3B": 2.0, "HR": 32.0, "RBI": 82.0, "SB": 2.0, "BB": 55.0, "AVG": 0.261}],
            benched_names=(),
        )

    def fake_value_score(player, weights_arg, context_arg, *, categories, lower_is_better):
        del weights_arg, context_arg, categories, lower_is_better
        scores = {
            "Starter Bat": 10.0,
            "Speed Target": 10.2,
            "Power Target": 10.1,
        }
        return scores[player.name]

    monkeypatch.setattr("fantasy_optimizer.services.analyze_transaction_impact", fake_transaction)
    monkeypatch.setattr("fantasy_optimizer.services._weighted_player_value_score", fake_value_score)

    result = discover_trade_targets(
        section,
        selected_player_name="Starter Bat",
        similarity_tolerance_pct=200.0,
        result_limit=10,
        prioritize_overall_team_fit=True,
    )

    assert result.candidates[0].candidate_name == "Power Target"


def test_discover_trade_targets_returns_empty_when_no_similar_candidates():
    starter = make_hitter("Starter Bat", ("1B",), hr=20, sb=5, avg=0.260)
    far_target = make_hitter("Far Target", ("1B",), hr=45, sb=20, avg=0.330)
    player_pool = [starter, far_target]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    current_totals = {
        "R": 80.0,
        "2B": 24.0,
        "3B": 2.0,
        "HR": 20.0,
        "RBI": 82.0,
        "SB": 5.0,
        "BB": 55.0,
        "AVG": starter.hits / starter.ab,
    }
    section = {
        "slug": "hitters",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [far_target],
        "transaction_candidates": [starter, far_target],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
    }

    result = discover_trade_targets(section, selected_player_name="Starter Bat", similarity_tolerance_pct=1.0, result_limit=10)

    assert result.candidates == ()


def test_discover_trade_targets_like_for_like_filters_pitcher_roles():
    current_sp = make_pitcher("Current SP", ("SP",), era=3.80, whip=1.24, strikeouts=170)
    bench_rp = make_pitcher("Bench RP", ("RP",), era=3.10, whip=1.10, strikeouts=95)
    target_sp = make_pitcher("Target SP", ("SP",), era=3.60, whip=1.18, strikeouts=180)
    target_p = make_pitcher("Target P", ("SP", "RP"), era=2.90, whip=1.05, strikeouts=120)
    target_rp = make_pitcher("Target RP", ("RP",), era=2.80, whip=1.02, strikeouts=90)
    weights = {category: 1.0 for category in ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP")}
    current_totals = {"W": 12.0, "SV": 0.0, "HLD": 0.0, "K": 265.0, "QS": 16.0, "ERA": 3.45, "WHIP": 1.17}
    section = {
        "slug": "pitchers",
        "slots": ["SP", "RP"],
        "categories": ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
        "lower_is_better": ("ERA", "WHIP"),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_pitcher_category_context([current_sp, bench_rp, target_sp, target_p, target_rp]),
        "weights": weights,
        "player_pool": [current_sp, bench_rp, target_sp, target_p, target_rp],
        "lineup_size": 2.0,
        "current_team_pool": [current_sp, bench_rp],
        "available_players": [target_sp, target_p, target_rp],
        "transaction_candidates": [current_sp, bench_rp, target_sp, target_p, target_rp],
        "current_lineup_rows": [
            {"slot": "SP", "player": "Current SP"},
            {"slot": "RP", "player": "Bench RP"},
        ],
        "strength_scores": build_strength_scores(
            current_totals,
            weights,
            [current_sp, bench_rp, target_sp, target_p, target_rp],
            2.0,
            categories=("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
            lower_is_better=("ERA", "WHIP"),
        ),
    }

    default_result = discover_trade_targets(
        section,
        selected_player_name="Current SP",
        similarity_tolerance_pct=500.0,
        result_limit=10,
    )
    filtered_result = discover_trade_targets(
        section,
        selected_player_name="Current SP",
        similarity_tolerance_pct=500.0,
        result_limit=10,
        like_for_like_only=True,
    )

    assert "Target P" in [candidate.candidate_name for candidate in default_result.candidates]
    assert "Target SP" in [candidate.candidate_name for candidate in filtered_result.candidates]
    assert "Target P" in [candidate.candidate_name for candidate in filtered_result.candidates]
    assert "Target RP" not in [candidate.candidate_name for candidate in filtered_result.candidates]


def test_discover_trade_targets_like_for_like_uses_dual_pitcher_active_slot():
    current_dual = make_pitcher("Current Dual", ("SP", "RP"), era=3.35, whip=1.16, strikeouts=145)
    bench_rp = make_pitcher("Bench RP", ("RP",), era=3.10, whip=1.10, strikeouts=95)
    target_sp = make_pitcher("Target SP", ("SP",), era=3.30, whip=1.15, strikeouts=150)
    target_rp = make_pitcher("Target RP", ("RP",), era=2.85, whip=1.03, strikeouts=88)
    target_dual = make_pitcher("Target Dual", ("SP", "RP"), era=3.05, whip=1.08, strikeouts=120)
    weights = {category: 1.0 for category in ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP")}
    current_totals = {"W": 11.0, "SV": 0.0, "HLD": 4.0, "K": 240.0, "QS": 14.0, "ERA": 3.40, "WHIP": 1.15}
    section = {
        "slug": "pitchers",
        "slots": ["SP", "RP"],
        "categories": ("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
        "lower_is_better": ("ERA", "WHIP"),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "current_totals": current_totals,
        "category_context": build_pitcher_category_context([current_dual, bench_rp, target_sp, target_rp, target_dual]),
        "weights": weights,
        "player_pool": [current_dual, bench_rp, target_sp, target_rp, target_dual],
        "lineup_size": 2.0,
        "current_team_pool": [current_dual, bench_rp],
        "available_players": [target_sp, target_rp, target_dual],
        "transaction_candidates": [current_dual, bench_rp, target_sp, target_rp, target_dual],
        "current_lineup_rows": [
            {"slot": "SP", "player": "Current Dual"},
            {"slot": "RP", "player": "Bench RP"},
        ],
        "strength_scores": build_strength_scores(
            current_totals,
            weights,
            [current_dual, bench_rp, target_sp, target_rp, target_dual],
            2.0,
            categories=("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
            lower_is_better=("ERA", "WHIP"),
        ),
    }

    result = discover_trade_targets(
        section,
        selected_player_name="Current Dual",
        similarity_tolerance_pct=500.0,
        result_limit=10,
        like_for_like_only=True,
    )

    candidate_names = [candidate.candidate_name for candidate in result.candidates]
    assert "Target SP" in candidate_names
    assert "Target Dual" in candidate_names
    assert "Target RP" not in candidate_names


def test_discover_win_win_trades_requires_mutual_improvement_and_owned_targets(monkeypatch):
    starter = make_hitter("Starter Bat", ("1B",), hr=25, sb=4, avg=0.260)
    bench = make_hitter("Bench Bat", ("UTIL",), hr=10, sb=6, avg=0.255)
    rival_target = make_hitter("Rival Target", ("1B",), hr=27, sb=5, avg=0.262)
    free_agent = make_hitter("Free Agent", ("1B",), hr=26, sb=5, avg=0.261)
    player_pool = [starter, bench, rival_target, free_agent]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    current_totals = {
        "R": 160.0,
        "2B": 48.0,
        "3B": 4.0,
        "HR": 35.0,
        "RBI": 164.0,
        "SB": 10.0,
        "BB": 110.0,
        "AVG": (starter.hits + bench.hits) / (starter.ab + bench.ab),
    }
    section = {
        "slug": "hitters",
        "title": "Hitter Analysis",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "objective_mode": "raw_gain",
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [rival_target, free_agent],
        "transaction_candidates": [starter, bench, rival_target, free_agent],
        "current_lineup_rows": [{"slot": "1B", "player": "Starter Bat"}],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
        "ownership_rows": [],
        "fantasy_owner_by_name": {
            starter.normalized_name: "My Team",
            bench.normalized_name: "My Team",
            rival_target.normalized_name: "Rival Team",
        },
    }

    def fake_value_score(player, weights_arg, context_arg, *, categories, lower_is_better):
        del weights_arg, context_arg, categories, lower_is_better
        return {"Starter Bat": 10.0, "Rival Target": 10.2, "Free Agent": 10.1, "Bench Bat": 8.0}[player.name]

    def fake_transaction(section_arg, *, added_player_name=None, removed_player_name=None, **kwargs):
        del section_arg, kwargs
        if added_player_name == "Rival Target" and removed_player_name == "Starter Bat":
            return TransactionImpactResult(
                added_player_names=("Rival Target",),
                removed_player_names=("Starter Bat",),
                score=0.20,
                current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": -0.5, "BB": 0.0, "AVG": 0.0},
                new_strength_scores={"R": 0.2, "2B": 0.0, "3B": 0.0, "HR": 0.3, "RBI": 0.0, "SB": 0.1, "BB": 0.0, "AVG": 0.1},
                strength_score_changes={"R": 0.2, "2B": 0.0, "3B": 0.0, "HR": 0.3, "RBI": 0.0, "SB": 0.6, "BB": 0.0, "AVG": 0.1},
                current_totals=current_totals,
                new_totals={**current_totals, "HR": 37.0},
                raw_deltas={"R": 1.0, "2B": 0.0, "3B": 0.0, "HR": 2.0, "RBI": 0.0, "SB": 1.0, "BB": 0.0, "AVG": 0.002},
                lineup_rows=[{"slot": "1B", "player": "Rival Target"}],
                benched_names=(),
            )
        if added_player_name == "Starter Bat" and removed_player_name == "Rival Target":
            return TransactionImpactResult(
                added_player_names=("Starter Bat",),
                removed_player_names=("Rival Target",),
                score=0.15,
                current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": -0.2, "RBI": 0.0, "SB": 0.0, "BB": 0.0, "AVG": 0.0},
                new_strength_scores={"R": 0.1, "2B": 0.0, "3B": 0.0, "HR": 0.2, "RBI": 0.0, "SB": 0.1, "BB": 0.0, "AVG": 0.0},
                strength_score_changes={"R": 0.1, "2B": 0.0, "3B": 0.0, "HR": 0.4, "RBI": 0.0, "SB": 0.1, "BB": 0.0, "AVG": 0.0},
                current_totals=current_totals,
                new_totals={**current_totals, "HR": 34.0},
                raw_deltas={"R": 1.0, "2B": 0.0, "3B": 0.0, "HR": 1.0, "RBI": 0.0, "SB": 1.0, "BB": 0.0, "AVG": 0.001},
                lineup_rows=[{"slot": "1B", "player": "Starter Bat"}],
                benched_names=(),
            )
        raise AssertionError("unexpected transaction path")

    monkeypatch.setattr("fantasy_optimizer.services._weighted_player_value_score", fake_value_score)
    monkeypatch.setattr("fantasy_optimizer.services.analyze_transaction_impact", fake_transaction)

    result = discover_win_win_trades(section, similarity_tolerance_pct=200.0, result_limit=10)

    assert [candidate.target_player_name for candidate in result.candidates] == ["Rival Target"]
    assert result.candidates[0].target_team_name == "Rival Team"


def test_discover_win_win_trades_ranking_mode_can_prioritize_overall_fit(monkeypatch):
    starter = make_hitter("Starter Bat", ("1B",), hr=25, sb=4, avg=0.260)
    target_a = make_hitter("Target A", ("1B",), hr=24, sb=12, avg=0.261)
    target_b = make_hitter("Target B", ("1B",), hr=31, sb=2, avg=0.259)
    player_pool = [starter, target_a, target_b]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    current_totals = {
        "R": 80.0,
        "2B": 24.0,
        "3B": 2.0,
        "HR": 25.0,
        "RBI": 82.0,
        "SB": 4.0,
        "BB": 55.0,
        "AVG": starter.hits / starter.ab,
    }
    section = {
        "slug": "hitters",
        "title": "Hitter Analysis",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "objective_mode": "raw_gain",
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [target_a, target_b],
        "transaction_candidates": [starter, target_a, target_b],
        "current_lineup_rows": [{"slot": "1B", "player": "Starter Bat"}],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
        "ownership_rows": [],
        "fantasy_owner_by_name": {
            starter.normalized_name: "My Team",
            target_a.normalized_name: "Team A",
            target_b.normalized_name: "Team B",
        },
    }

    def fake_value_score(player, weights_arg, context_arg, *, categories, lower_is_better):
        del weights_arg, context_arg, categories, lower_is_better
        return {"Starter Bat": 10.0, "Target A": 10.1, "Target B": 10.2}[player.name]

    def fake_transaction(section_arg, *, added_player_name=None, removed_player_name=None, **kwargs):
        del kwargs
        return TransactionImpactResult(
            added_player_names=(str(added_player_name),),
            removed_player_names=(str(removed_player_name),),
            score=0.2,
            current_strength_scores={category: 0.0 for category in section_arg["categories"]},
            new_strength_scores={category: 0.0 for category in section_arg["categories"]},
            strength_score_changes={category: 0.0 for category in section_arg["categories"]},
            current_totals=section_arg["current_totals"],
            new_totals=section_arg["current_totals"],
            raw_deltas={category: 0.0 for category in section_arg["categories"]},
            lineup_rows=[{"slot": "1B", "player": str(added_player_name)}],
            benched_names=(),
        )

    def fake_team_impact(team_name, transaction_result):
        added_player_name = transaction_result.added_player_names[0]
        removed_player_name = transaction_result.removed_player_names[0]
        if added_player_name == "Target A":
            weakest, baseline = 2.0, 1.0
        elif removed_player_name == "Target A":
            weakest, baseline = 1.5, 1.0
        elif added_player_name == "Target B":
            weakest, baseline = 1.0, 2.6
        elif removed_player_name == "Target B":
            weakest, baseline = 1.1, 2.4
        else:
            raise AssertionError("unexpected transaction path")
        return WinWinTeamImpact(
            team_name=team_name,
            objective_score_delta=0.2,
            baseline_total_delta=baseline,
            weakest_category_delta=weakest,
            transaction_result=transaction_result,
        )

    monkeypatch.setattr("fantasy_optimizer.services._weighted_player_value_score", fake_value_score)
    monkeypatch.setattr("fantasy_optimizer.services.analyze_transaction_impact", fake_transaction)
    monkeypatch.setattr("fantasy_optimizer.services._win_win_team_impact", fake_team_impact)

    weakest_first = discover_win_win_trades(
        section,
        similarity_tolerance_pct=200.0,
        result_limit=10,
    )
    overall_fit_first = discover_win_win_trades(
        section,
        similarity_tolerance_pct=200.0,
        result_limit=10,
        prioritize_overall_team_fit=True,
    )

    assert weakest_first.candidates[0].target_player_name == "Target A"
    assert overall_fit_first.candidates[0].target_player_name == "Target B"


def test_discover_win_win_trades_skips_candidates_with_invalid_opponent_lineups(monkeypatch):
    starter = make_hitter("Starter Bat", ("1B",), hr=25, sb=4, avg=0.260)
    valid_target = make_hitter("Valid Target", ("1B",), hr=26, sb=5, avg=0.261)
    invalid_target = make_hitter("Invalid Target", ("1B",), hr=24, sb=6, avg=0.259)
    player_pool = [starter, valid_target, invalid_target]
    weights = {category: 1.0 for category in ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG")}
    current_totals = {
        "R": 80.0,
        "2B": 24.0,
        "3B": 2.0,
        "HR": 25.0,
        "RBI": 82.0,
        "SB": 4.0,
        "BB": 55.0,
        "AVG": starter.hits / starter.ab,
    }
    section = {
        "slug": "hitters",
        "title": "Hitter Analysis",
        "slots": ["1B"],
        "categories": ("R", "2B", "3B", "HR", "RBI", "SB", "BB", "AVG"),
        "lower_is_better": (),
        "objective": ObjectiveConfig(mode="raw_gain", weights=weights, targets={}),
        "objective_mode": "raw_gain",
        "current_totals": current_totals,
        "category_context": build_category_context(player_pool),
        "weights": weights,
        "player_pool": player_pool,
        "lineup_size": 1,
        "current_team_pool": [starter],
        "available_players": [valid_target, invalid_target],
        "transaction_candidates": [starter, valid_target, invalid_target],
        "current_lineup_rows": [{"slot": "1B", "player": "Starter Bat"}],
        "strength_scores": build_strength_scores(current_totals, weights, player_pool, 1),
        "ownership_rows": [],
        "fantasy_owner_by_name": {
            starter.normalized_name: "My Team",
            valid_target.normalized_name: "Valid Team",
            invalid_target.normalized_name: "Invalid Team",
        },
    }

    def fake_value_score(player, weights_arg, context_arg, *, categories, lower_is_better):
        del weights_arg, context_arg, categories, lower_is_better
        return {"Starter Bat": 10.0, "Valid Target": 10.1, "Invalid Target": 10.2}[player.name]

    def fake_team_snapshot(section_arg, owner_team, owner_by_name):
        del section_arg, owner_by_name
        if owner_team == "Invalid Team":
            raise DataValidationError("Could not build a legal lineup from the supplied player pool.")
        return section

    def fake_transaction(section_arg, *, added_player_name=None, removed_player_name=None, **kwargs):
        del section_arg, kwargs
        return TransactionImpactResult(
            added_player_names=(str(added_player_name),),
            removed_player_names=(str(removed_player_name),),
            score=0.2,
            current_strength_scores={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": 0.0, "BB": 0.0, "AVG": 0.0},
            new_strength_scores={"R": 0.2, "2B": 0.1, "3B": 0.1, "HR": 0.2, "RBI": 0.1, "SB": 0.1, "BB": 0.1, "AVG": 0.1},
            strength_score_changes={"R": 0.2, "2B": 0.1, "3B": 0.1, "HR": 0.2, "RBI": 0.1, "SB": 0.1, "BB": 0.1, "AVG": 0.1},
            current_totals=current_totals,
            new_totals=current_totals,
            raw_deltas={"R": 0.0, "2B": 0.0, "3B": 0.0, "HR": 0.0, "RBI": 0.0, "SB": 0.0, "BB": 0.0, "AVG": 0.0},
            lineup_rows=[{"slot": "1B", "player": str(added_player_name)}],
            benched_names=(),
        )

    monkeypatch.setattr("fantasy_optimizer.services._weighted_player_value_score", fake_value_score)
    monkeypatch.setattr("fantasy_optimizer.services._build_team_section_snapshot", fake_team_snapshot)
    monkeypatch.setattr("fantasy_optimizer.services.analyze_transaction_impact", fake_transaction)

    result = discover_win_win_trades(section, similarity_tolerance_pct=200.0, result_limit=10)

    assert [candidate.target_player_name for candidate in result.candidates] == ["Valid Target"]
