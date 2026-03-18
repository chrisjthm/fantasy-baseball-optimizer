import yaml

from fantasy_optimizer.team_config import populate_lineup_config_for_team


def test_populate_lineup_config_for_team_updates_starters_and_bench(tmp_path):
    lineup_path = tmp_path / "current_lineup.yaml"
    lineup_path.write_text(
        "hitters:\n"
        "  slots:\n"
        "    - 1B\n"
        "  starters:\n"
        "    1B: Placeholder Hitter\n"
        "pitchers:\n"
        "  slots:\n"
        "    - SP1\n"
        "  starters:\n"
        "    SP1: Placeholder Pitcher\n",
        encoding="utf-8",
    )
    weights_path = tmp_path / "objective.yaml"
    weights_path.write_text(
        "hitters:\n"
        "  weights:\n"
        "    R: 1.0\n"
        "    2B: 1.0\n"
        "    3B: 1.0\n"
        "    HR: 2.0\n"
        "    RBI: 1.0\n"
        "    SB: 1.0\n"
        "    BB: 1.0\n"
        "    AVG: 1.0\n"
        "pitchers:\n"
        "  weights:\n"
        "    W: 1.0\n"
        "    SV: 1.0\n"
        "    HLD: 1.0\n"
        "    K: 2.0\n"
        "    QS: 1.0\n"
        "    ERA: 1.0\n"
        "    WHIP: 1.0\n",
        encoding="utf-8",
    )
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t120\t70\t20\t2\t15\t65\t5\t50\t0.240\n"
        "Bench Upgrade\t620\t510\t150\t90\t30\t3\t28\t88\t12\t70\t0.294\n",
        encoding="utf-8",
    )
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n"
        "Bench Ace\t190\t3.20\t1.10\t13\t0\t0\t215\t22\n",
        encoding="utf-8",
    )
    taken_batters_path = tmp_path / "all_taken_batters.tsv"
    taken_batters_path.write_text(
        "Player\tPositions\tOwner Team\n"
        "Starter Bat\t1B\tMy Team\n"
        "Bench Upgrade\t1B\tMy Team\n",
        encoding="utf-8",
    )
    taken_pitchers_path = tmp_path / "all_taken_pitchers.tsv"
    taken_pitchers_path.write_text(
        "Player\tPositions\tOwner Team\n"
        "Starter SP\tSP\tMy Team\n"
        "Bench Ace\tSP\tMy Team\n",
        encoding="utf-8",
    )

    config = populate_lineup_config_for_team(
        team_name="My Team",
        lineup_config_path=lineup_path,
        weights_config_path=weights_path,
        hitter_projections_path=hitters_path,
        pitcher_projections_path=pitchers_path,
        taken_batters_path=taken_batters_path,
        taken_pitchers_path=taken_pitchers_path,
    )

    assert config["hitters"]["starters"]["1B"] == "Bench Upgrade"
    assert config["hitters"]["bench"] == ["Starter Bat"]
    assert config["pitchers"]["starters"]["SP1"] == "Bench Ace"
    assert config["pitchers"]["bench"] == ["Starter SP"]

    written = yaml.safe_load(lineup_path.read_text(encoding="utf-8"))
    assert written["hitters"]["starters"]["1B"] == "Bench Upgrade"


def test_populate_lineup_config_for_team_can_generate_from_league_settings(tmp_path):
    weights_path = tmp_path / "objective.yaml"
    weights_path.write_text(
        "hitters:\n"
        "  weights:\n"
        "    R: 1.0\n"
        "    2B: 1.0\n"
        "    3B: 1.0\n"
        "    HR: 2.0\n"
        "    RBI: 1.0\n"
        "    SB: 1.0\n"
        "    BB: 1.0\n"
        "    AVG: 1.0\n"
        "pitchers:\n"
        "  weights:\n"
        "    W: 1.0\n"
        "    SV: 1.0\n"
        "    HLD: 1.0\n"
        "    K: 2.0\n"
        "    QS: 1.0\n"
        "    ERA: 1.0\n"
        "    WHIP: 1.0\n",
        encoding="utf-8",
    )
    settings_path = tmp_path / "league_settings.tsv"
    settings_path.write_text(
        "Setting\tValue\n"
        "Roster Positions\t1B, SP, BN, BN\n",
        encoding="utf-8",
    )
    hitters_path = tmp_path / "hitters.tsv"
    hitters_path.write_text(
        "Name\tPA\tAB\tH\tR\t2B\t3B\tHR\tRBI\tSB\tBB\tAVG\n"
        "Starter Bat\t600\t500\t120\t70\t20\t2\t15\t65\t5\t50\t0.240\n",
        encoding="utf-8",
    )
    pitchers_path = tmp_path / "pitchers.tsv"
    pitchers_path.write_text(
        "Name\tIP\tERA\tWHIP\tW\tSV\tHLD\tK\tQS\n"
        "Starter SP\t180\t4.00\t1.30\t10\t0\t0\t180\t15\n",
        encoding="utf-8",
    )
    taken_batters_path = tmp_path / "all_taken_batters.tsv"
    taken_batters_path.write_text("Player\tPositions\tOwner Team\nStarter Bat\t1B\tMy Team\n", encoding="utf-8")
    taken_pitchers_path = tmp_path / "all_taken_pitchers.tsv"
    taken_pitchers_path.write_text("Player\tPositions\tOwner Team\nStarter SP\tSP\tMy Team\n", encoding="utf-8")
    output_path = tmp_path / "generated_current_lineup.yaml"

    config = populate_lineup_config_for_team(
        team_name="My Team",
        weights_config_path=weights_path,
        hitter_projections_path=hitters_path,
        pitcher_projections_path=pitchers_path,
        taken_batters_path=taken_batters_path,
        taken_pitchers_path=taken_pitchers_path,
        league_settings_path=settings_path,
        output_path=output_path,
    )

    assert config["hitters"]["slots"] == ["1B"]
    assert config["pitchers"]["slots"] == ["SP1"]
    assert output_path.exists()
