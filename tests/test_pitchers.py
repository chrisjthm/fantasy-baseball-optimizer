from fantasy_optimizer.aggregate import aggregate_pitcher_lineup
from fantasy_optimizer.cli import main
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import LineupEntry, ObjectiveConfig, PitcherProjection
from fantasy_optimizer.objective import build_pitcher_category_context, score_lineup_change
from fantasy_optimizer.pitcher_model import (
    aggregate_pitcher_staff,
    prune_pitcher_candidates,
    prune_pitcher_drop_candidates,
    rank_pitcher_one_player_replacements,
)


def make_pitcher(
    name: str,
    positions: tuple[str, ...],
    ip: float,
    era: float,
    whip: float,
    k: float,
    qs: float,
) -> PitcherProjection:
    return PitcherProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=positions,
        ip=ip,
        earned_runs=era * ip / 9.0,
        baserunners=whip * ip,
        stats={"W": 10, "SV": 0, "HLD": 0, "K": k, "QS": qs},
        source="test",
    )


def test_aggregate_pitcher_lineup_recomputes_ratio_stats():
    lineup = [
        LineupEntry(slot="SP", player=make_pitcher("A", ("SP",), 180, 3.50, 1.20, 200, 20)),
        LineupEntry(slot="RP", player=make_pitcher("B", ("RP",), 60, 2.70, 1.05, 75, 0)),
    ]

    totals = aggregate_pitcher_lineup(lineup)

    assert totals["K"] == 275
    assert round(totals["ERA"], 3) == 3.300
    assert round(totals["WHIP"], 3) == 1.163


def test_pitcher_score_treats_lower_era_and_whip_as_improvements():
    pool = [
        make_pitcher("Baseline", ("SP",), 180, 4.00, 1.30, 180, 15),
        make_pitcher("Upgrade", ("SP",), 180, 3.20, 1.10, 210, 20),
    ]
    baseline = {"W": 10, "SV": 0, "HLD": 0, "K": 180, "QS": 15, "ERA": 4.00, "WHIP": 1.30}
    candidate = {"W": 11, "SV": 0, "HLD": 0, "K": 210, "QS": 20, "ERA": 3.20, "WHIP": 1.10}
    context = build_pitcher_category_context(pool)
    objective = ObjectiveConfig(
        mode="raw_gain",
        weights={"W": 1.0, "SV": 1.0, "HLD": 1.0, "K": 1.0, "QS": 1.0, "ERA": 1.0, "WHIP": 1.0},
        targets={},
    )

    score, deltas = score_lineup_change(
        baseline,
        candidate,
        objective,
        context,
        categories=("W", "SV", "HLD", "K", "QS", "ERA", "WHIP"),
        lower_is_better=("ERA", "WHIP"),
    )

    assert score > 0
    assert deltas["ERA"] < 0
    assert deltas["WHIP"] < 0


def test_aggregate_pitcher_staff_counts_bench_sp_but_not_bench_rp():
    starter_sp = make_pitcher("Starter SP", ("SP",), 180, 3.80, 1.20, 180, 18)
    bench_sp = make_pitcher("Bench SP", ("SP",), 160, 3.40, 1.15, 170, 17)
    active_rp = make_pitcher("Active RP", ("RP",), 70, 3.00, 1.10, 85, 0)
    bench_rp = make_pitcher("Bench RP", ("RP",), 65, 2.90, 1.08, 80, 0)

    active_lineup = [
        LineupEntry(slot="SP1", player=starter_sp),
        LineupEntry(slot="RP1", player=active_rp),
    ]

    totals, usage = aggregate_pitcher_staff(
        [starter_sp, bench_sp, active_rp, bench_rp],
        active_lineup,
        ["SP1", "RP1"],
    )

    assert totals["K"] == 180 + 170 + 85
    assert totals["SV"] == 0
    assert usage.sp_capacity_slots == 1
    assert usage.rp_capacity_slots == 1


def test_aggregate_pitcher_staff_generic_p_slot_expands_sp_capacity():
    sp_a = make_pitcher("SP A", ("SP",), 180, 3.80, 1.20, 180, 18)
    sp_b = make_pitcher("SP B", ("SP",), 160, 3.40, 1.15, 170, 17)
    active_lineup = [LineupEntry(slot="SP1", player=sp_a), LineupEntry(slot="P1", player=sp_b)]

    totals, usage = aggregate_pitcher_staff([sp_a, sp_b], active_lineup, ["SP1", "P1"])

    assert totals["K"] == 350
    assert usage.sp_capacity_slots == 2


def test_pitcher_one_player_recommendations_keep_best_drop_per_add_target():
    current_active = [LineupEntry(slot="SP1", player=make_pitcher("Starter SP", ("SP",), 180, 3.80, 1.20, 180, 18))]
    current_roster = [
        current_active[0].player,
        make_pitcher("Bench SP", ("SP",), 120, 4.50, 1.35, 110, 10),
    ]
    candidate = make_pitcher("Upgrade SP", ("SP",), 190, 3.10, 1.08, 220, 22)
    baseline_totals, _ = aggregate_pitcher_staff(current_roster, current_active, ["SP1"])
    objective = ObjectiveConfig(
        mode="raw_gain",
        weights={"W": 1.0, "SV": 1.0, "HLD": 1.0, "K": 1.0, "QS": 1.0, "ERA": 1.0, "WHIP": 1.0},
        targets={},
    )
    context = build_pitcher_category_context(current_roster + [candidate])

    recommendations = rank_pitcher_one_player_replacements(
        slots=["SP1"],
        current_roster_pool=current_roster,
        current_active_lineup=current_active,
        candidates=[candidate],
        baseline_totals=baseline_totals,
        objective=objective,
        context=context,
        player_pool=current_roster + [candidate],
    )

    assert len(recommendations) == 1
    assert recommendations[0].added[0].name == "Upgrade SP"
    assert recommendations[0].removed[0].name == "Bench SP"


def test_prune_pitcher_candidates_preserves_file_order_with_role_limits():
    candidates = [
        make_pitcher("SP One", ("SP",), 180, 3.80, 1.20, 180, 18),
        make_pitcher("RP One", ("RP",), 70, 3.00, 1.10, 85, 0),
        make_pitcher("SP Two", ("SP",), 170, 3.50, 1.15, 175, 17),
        make_pitcher("RP Two", ("RP",), 68, 2.90, 1.05, 80, 0),
        make_pitcher("SP Three", ("SP",), 160, 3.40, 1.12, 170, 16),
    ]

    pruned = prune_pitcher_candidates(candidates, sp_limit=2, rp_limit=1)

    assert [player.name for player in pruned] == ["SP One", "RP One", "SP Two"]


def test_prune_pitcher_drop_candidates_takes_worst_rostered_by_role():
    roster = [
        make_pitcher("SP One", ("SP",), 180, 3.80, 1.20, 180, 18),
        make_pitcher("SP Two", ("SP",), 170, 3.50, 1.15, 175, 17),
        make_pitcher("RP One", ("RP",), 70, 3.00, 1.10, 85, 0),
        make_pitcher("SP Three", ("SP",), 160, 3.40, 1.12, 170, 16),
        make_pitcher("RP Two", ("RP",), 68, 2.90, 1.05, 80, 0),
    ]

    pruned = prune_pitcher_drop_candidates(roster, sp_limit=2, rp_limit=1)

    assert [player.name for player in pruned] == ["SP Two", "SP Three", "RP Two"]


def test_pitcher_only_cli_runs(tmp_path):
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Starter RP\t70\t3.50\t1.20\t4\t20\t5\t85\t0\n"
        "Upgrade SP\t190\t3.20\t1.10\t13\t0\t0\t215\t22\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "pitcher_roster.tsv"
    roster_path.write_text(
        "Player\tPositions\n"
        "Starter SP\tSP\n"
        "Starter RP\tRP\n"
        "Upgrade SP\tSP\n",
        encoding="utf-8",
    )
    lineup_path = tmp_path / "pitcher_lineup.yaml"
    lineup_path.write_text("SP: Starter SP\nRP: Starter RP\n", encoding="utf-8")
    weights_path = tmp_path / "pitcher_weights.yaml"
    weights_path.write_text(
        "mode: raw_gain\nweights:\n  W: 1.0\n  SV: 1.0\n  HLD: 1.0\n  K: 1.0\n  QS: 1.0\n  ERA: 1.0\n  WHIP: 1.0\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--analysis-mode",
            "pitchers",
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(roster_path),
            "--pitcher-lineup",
            str(lineup_path),
            "--pitcher-weights",
            str(weights_path),
            "--top-n",
            "3",
        ]
    )

    assert exit_code == 0


def test_pitcher_player_pool_available_requires_taken_pitchers(tmp_path, capsys):
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "pitcher_roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter SP\tSP\n", encoding="utf-8")
    lineup_path = tmp_path / "pitcher_lineup.yaml"
    lineup_path.write_text("SP: Starter SP\n", encoding="utf-8")
    weights_path = tmp_path / "pitcher_weights.yaml"
    weights_path.write_text(
        "mode: raw_gain\nweights:\n  W: 1.0\n  SV: 1.0\n  HLD: 1.0\n  K: 1.0\n  QS: 1.0\n  ERA: 1.0\n  WHIP: 1.0\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--analysis-mode",
            "pitchers",
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(roster_path),
            "--pitcher-lineup",
            str(lineup_path),
            "--pitcher-weights",
            str(weights_path),
            "--player-pool",
            "available",
        ]
    )

    assert exit_code == 2
    assert "--player-pool available requires --taken-pitchers" in capsys.readouterr().err


def test_pitcher_player_pool_available_filters_taken_pitchers(tmp_path, capsys):
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Upgrade SP\t190\t3.20\t1.10\t13\t0\t0\t215\t22\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "pitcher_roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter SP\tSP\nUpgrade SP\tSP\n", encoding="utf-8")
    lineup_path = tmp_path / "pitcher_lineup.yaml"
    lineup_path.write_text("SP: Starter SP\n", encoding="utf-8")
    weights_path = tmp_path / "pitcher_weights.yaml"
    weights_path.write_text(
        "mode: raw_gain\nweights:\n  W: 1.0\n  SV: 1.0\n  HLD: 1.0\n  K: 1.0\n  QS: 1.0\n  ERA: 1.0\n  WHIP: 1.0\n",
        encoding="utf-8",
    )
    taken_pitchers_path = tmp_path / "all_taken_pitchers.tsv"
    taken_pitchers_path.write_text("Player\tPositions\tOwner Team\nUpgrade SP\tSP\tOther Team\n", encoding="utf-8")

    exit_code = main(
        [
            "--analysis-mode",
            "pitchers",
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(roster_path),
            "--pitcher-lineup",
            str(lineup_path),
            "--pitcher-weights",
            str(weights_path),
            "--player-pool",
            "available",
            "--taken-pitchers",
            str(taken_pitchers_path),
            "--top-n",
            "3",
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "No beneficial recommendations found in the current candidate pool." in output


def test_pitcher_cli_uses_bench_sp_in_effective_totals(tmp_path, capsys):
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Bench SP\t170\t3.40\t1.12\t12\t0\t0\t190\t18\n"
        "Closer RP\t70\t3.00\t1.05\t3\t25\t4\t85\t0\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "pitcher_roster.tsv"
    roster_path.write_text(
        "Player\tPositions\nStarter SP\tSP\nBench SP\tSP\nCloser RP\tRP\n",
        encoding="utf-8",
    )
    lineup_path = tmp_path / "pitcher_lineup.yaml"
    lineup_path.write_text(
        "pitchers:\n"
        "  slots:\n"
        "    - SP1\n"
        "    - RP1\n"
        "  starters:\n"
        "    SP1: Starter SP\n"
        "    RP1: Closer RP\n"
        "  bench:\n"
        "    - Bench SP\n",
        encoding="utf-8",
    )
    weights_path = tmp_path / "pitcher_weights.yaml"
    weights_path.write_text(
        "pitchers:\n"
        "  mode: raw_gain\n"
        "  weights:\n"
        "    W: 1.0\n"
        "    SV: 1.0\n"
        "    HLD: 1.0\n"
        "    K: 1.0\n"
        "    QS: 1.0\n"
        "    ERA: 1.0\n"
        "    WHIP: 1.0\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--analysis-mode",
            "pitchers",
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(roster_path),
            "--pitcher-lineup",
            str(lineup_path),
            "--pitcher-weights",
            str(weights_path),
            "--top-n",
            "3",
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Projected totals reflect season-effective pitcher usage with daily SP substitutions from the full roster." in output
    assert "K: 455.0" in output


def test_pitcher_cli_role_limits_use_projection_order(tmp_path, capsys):
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Candidate SP One\t190\t3.10\t1.08\t13\t0\t0\t220\t22\n"
        "Candidate SP Two\t195\t3.00\t1.05\t14\t0\t0\t230\t24\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "pitcher_roster.tsv"
    roster_path.write_text(
        "Player\tPositions\nStarter SP\tSP\nCandidate SP One\tSP\nCandidate SP Two\tSP\n",
        encoding="utf-8",
    )
    lineup_path = tmp_path / "pitcher_lineup.yaml"
    lineup_path.write_text("SP: Starter SP\n", encoding="utf-8")
    weights_path = tmp_path / "pitcher_weights.yaml"
    weights_path.write_text(
        "mode: raw_gain\nweights:\n  W: 1.0\n  SV: 1.0\n  HLD: 1.0\n  K: 1.0\n  QS: 1.0\n  ERA: 1.0\n  WHIP: 1.0\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--analysis-mode",
            "pitchers",
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(roster_path),
            "--pitcher-lineup",
            str(lineup_path),
            "--pitcher-weights",
            str(weights_path),
            "--pitcher-sp-limit",
            "1",
            "--top-n",
            "3",
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Candidate SP One" in output
    assert "Candidate SP Two" not in output


def test_pitcher_cli_drop_limits_use_worst_rostered_projection_order(tmp_path, capsys):
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Roster SP One\t180\t3.50\t1.15\t12\t0\t0\t210\t20\n"
        "Roster SP Two\t170\t3.70\t1.20\t11\t0\t0\t190\t18\n"
        "Roster SP Three\t160\t4.20\t1.28\t9\t0\t0\t170\t15\n"
        "Candidate SP\t190\t3.10\t1.08\t13\t0\t0\t220\t22\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "pitcher_roster.tsv"
    roster_path.write_text(
        "Player\tPositions\nRoster SP One\tSP\nRoster SP Two\tSP\nRoster SP Three\tSP\nCandidate SP\tSP\n",
        encoding="utf-8",
    )
    lineup_path = tmp_path / "pitcher_lineup.yaml"
    lineup_path.write_text(
        "pitchers:\n"
        "  slots:\n"
        "    - SP1\n"
        "    - SP2\n"
        "  starters:\n"
        "    SP1: Roster SP One\n"
        "    SP2: Roster SP Two\n"
        "  bench:\n"
        "    - Roster SP Three\n",
        encoding="utf-8",
    )
    weights_path = tmp_path / "pitcher_weights.yaml"
    weights_path.write_text(
        "pitchers:\n"
        "  mode: raw_gain\n"
        "  weights:\n"
        "    W: 1.0\n"
        "    SV: 1.0\n"
        "    HLD: 1.0\n"
        "    K: 1.0\n"
        "    QS: 1.0\n"
        "    ERA: 1.0\n"
        "    WHIP: 1.0\n",
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--analysis-mode",
            "pitchers",
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(roster_path),
            "--pitcher-lineup",
            str(lineup_path),
            "--pitcher-weights",
            str(weights_path),
            "--pitcher-sp-limit",
            "1",
            "--pitcher-drop-sp-limit",
            "1",
            "--top-n",
            "3",
        ]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "Candidate SP" in output
    assert "Roster SP Three" in output
    assert "Candidate SP                 Roster SP One" not in output
