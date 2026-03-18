from fantasy_optimizer.cli import main


def test_player_pool_available_requires_taken_hitters(tmp_path, capsys):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter A\t600\t500\t140\t80\t25\t2\t20\t75\t10\t60\t0.280\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter A\t1B\n", encoding="utf-8")
    lineup_path = tmp_path / "lineup.yaml"
    lineup_path.write_text("1B: Starter A\n", encoding="utf-8")
    weights_path = tmp_path / "weights.yaml"
    weights_path.write_text("weights:\n  HR: 1.0\n", encoding="utf-8")

    exit_code = main(
        [
            "--hitters",
            str(hitters_path),
            "--roster",
            str(roster_path),
            "--lineup",
            str(lineup_path),
            "--weights",
            str(weights_path),
            "--player-pool",
            "available",
        ]
    )

    assert exit_code == 2
    assert "--player-pool available requires --taken-hitters" in capsys.readouterr().err


def test_combined_cli_writes_markdown_report(tmp_path):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t140\t80\t25\t2\t20\t75\t10\t60\t0.280\n"
        "Upgrade Bat\t620\t510\t150\t90\t30\t3\t28\t88\t12\t70\t0.294\n",
        encoding="utf-8",
    )
    hitter_roster_path = tmp_path / "hitter_roster.tsv"
    hitter_roster_path.write_text("Player\tPositions\nStarter Bat\t1B\nUpgrade Bat\t1B\n", encoding="utf-8")
    hitter_lineup_path = tmp_path / "hitter_lineup.yaml"
    hitter_lineup_path.write_text("1B: Starter Bat\n", encoding="utf-8")
    hitter_weights_path = tmp_path / "hitter_weights.yaml"
    hitter_weights_path.write_text("weights:\n  HR: 1.0\n", encoding="utf-8")

    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Upgrade SP\t190\t3.20\t1.10\t13\t0\t0\t215\t22\n",
        encoding="utf-8",
    )
    pitcher_roster_path = tmp_path / "pitcher_roster.tsv"
    pitcher_roster_path.write_text("Player\tPositions\nStarter SP\tSP\nUpgrade SP\tSP\n", encoding="utf-8")
    pitcher_lineup_path = tmp_path / "pitcher_lineup.yaml"
    pitcher_lineup_path.write_text("SP: Starter SP\n", encoding="utf-8")
    pitcher_weights_path = tmp_path / "pitcher_weights.yaml"
    pitcher_weights_path.write_text(
        "weights:\n  W: 1.0\n  SV: 1.0\n  HLD: 1.0\n  K: 1.0\n  QS: 1.0\n  ERA: 1.0\n  WHIP: 1.0\n",
        encoding="utf-8",
    )
    markdown_path = tmp_path / "report.md"

    exit_code = main(
        [
            "--analysis-mode",
            "combined",
            "--hitters",
            str(hitters_path),
            "--roster",
            str(hitter_roster_path),
            "--lineup",
            str(hitter_lineup_path),
            "--weights",
            str(hitter_weights_path),
            "--pitchers",
            str(pitchers_path),
            "--pitcher-roster",
            str(pitcher_roster_path),
            "--pitcher-lineup",
            str(pitcher_lineup_path),
            "--pitcher-weights",
            str(pitcher_weights_path),
            "--export-markdown",
            str(markdown_path),
            "--top-n",
            "3",
        ]
    )

    assert exit_code == 0
    report = markdown_path.read_text(encoding="utf-8")
    assert "## Hitter Analysis" in report
    assert "## Pitcher Analysis" in report
    assert "### Top Recommendation Delta Visual" in report
    assert "| Category | Total |" in report
    assert "| Slot | Player |" in report
    assert "| Rank | Add | Drop | Slots | Score |" in report
    assert "### Current vs Top Recommendation Category Baseline Scores" in report
    assert "### Best Fit Recommendation" in report
    assert "| Category | Current Baseline | Recommended Baseline | Change |" in report


def test_combined_cli_can_use_shared_roster_lineup_and_weights(tmp_path):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t140\t80\t25\t2\t20\t75\t10\t60\t0.280\n"
        "Upgrade Bat\t620\t510\t150\t90\t30\t3\t28\t88\t12\t70\t0.294\n",
        encoding="utf-8",
    )
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Upgrade SP\t190\t3.20\t1.10\t13\t0\t0\t215\t22\n",
        encoding="utf-8",
    )
    shared_roster_path = tmp_path / "yahoo_position_eligibility.tsv"
    shared_roster_path.write_text(
        "Player\tPositions\n"
        "Starter Bat\t1B\n"
        "Upgrade Bat\t1B\n"
        "Starter SP\tSP\n"
        "Upgrade SP\tSP\n",
        encoding="utf-8",
    )
    shared_lineup_path = tmp_path / "lineup.yaml"
    shared_lineup_path.write_text(
        "hitters:\n"
        "  slots:\n"
        "    - 1B\n"
        "  starters:\n"
        "    1B: Starter Bat\n"
        "pitchers:\n"
        "  slots:\n"
        "    - SP\n"
        "  starters:\n"
        "    SP: Starter SP\n",
        encoding="utf-8",
    )
    shared_weights_path = tmp_path / "objective.yaml"
    shared_weights_path.write_text(
        "hitters:\n"
        "  mode: raw_gain\n"
        "  weights:\n"
        "    R: 1.0\n"
        "    2B: 1.0\n"
        "    3B: 1.0\n"
        "    HR: 1.0\n"
        "    RBI: 1.0\n"
        "    SB: 1.0\n"
        "    BB: 1.0\n"
        "    AVG: 1.0\n"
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
            "combined",
            "--hitters",
            str(hitters_path),
            "--pitchers",
            str(pitchers_path),
            "--roster",
            str(shared_roster_path),
            "--lineup",
            str(shared_lineup_path),
            "--weights",
            str(shared_weights_path),
            "--top-n",
            "3",
        ]
    )

    assert exit_code == 0


def test_hitter_markdown_includes_current_best_lineup_from_bench(tmp_path):
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t120\t70\t20\t2\t15\t65\t5\t50\t0.240\n"
        "Bench Upgrade\t620\t510\t150\t90\t30\t3\t28\t88\t12\t70\t0.294\n",
        encoding="utf-8",
    )
    roster_path = tmp_path / "roster.tsv"
    roster_path.write_text("Player\tPositions\nStarter Bat\t1B\nBench Upgrade\t1B\n", encoding="utf-8")
    lineup_path = tmp_path / "lineup.yaml"
    lineup_path.write_text(
        "hitters:\n"
        "  slots:\n"
        "    - 1B\n"
        "  starters:\n"
        "    1B: Starter Bat\n"
        "  bench:\n"
        "    - Bench Upgrade\n",
        encoding="utf-8",
    )
    weights_path = tmp_path / "weights.yaml"
    weights_path.write_text(
        "hitters:\n"
        "  weights:\n"
        "    R: 1.0\n"
        "    2B: 1.0\n"
        "    3B: 1.0\n"
        "    HR: 1.0\n"
        "    RBI: 1.0\n"
        "    SB: 1.0\n"
        "    BB: 1.0\n"
        "    AVG: 1.0\n",
        encoding="utf-8",
    )
    markdown_path = tmp_path / "report.md"

    exit_code = main(
        [
            "--analysis-mode",
            "hitters",
            "--hitters",
            str(hitters_path),
            "--roster",
            str(roster_path),
            "--lineup",
            str(lineup_path),
            "--weights",
            str(weights_path),
            "--export-markdown",
            str(markdown_path),
        ]
    )

    report = markdown_path.read_text(encoding="utf-8")
    assert exit_code == 0
    assert "### Current Best Lineup From Team Roster" in report
    assert "Bench Upgrade" in report
    assert "| Slot | Player |" in report
