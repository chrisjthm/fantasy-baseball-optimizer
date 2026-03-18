from fantasy_optimizer.load_data import load_league_lineup_slots, load_lineup_config


def test_load_lineup_config_supports_bench_list_with_duplicate_positions(tmp_path):
    lineup_path = tmp_path / "lineup.yaml"
    lineup_path.write_text(
        "hitters:\n"
        "  slots:\n"
        "    - 1B\n"
        "  starters:\n"
        "    1B: Starter Bat\n"
        "  bench:\n"
        "    - Bench One\n"
        "    - Bench Two\n",
        encoding="utf-8",
    )

    slots, starters, bench = load_lineup_config(lineup_path, section="hitters")

    assert slots == ["1B"]
    assert starters == {"1B": "Starter Bat"}
    assert bench == [
        {"player": "Bench One"},
        {"player": "Bench Two"},
    ]


def test_load_league_lineup_slots_derives_hitter_and_pitcher_starters(tmp_path):
    settings_path = tmp_path / "league_settings.tsv"
    settings_path.write_text(
        "Setting\tValue\n"
        "Roster Positions\tC, 1B, 2B, SS, Util, SP, SP, RP, P, BN, IL\n",
        encoding="utf-8",
    )

    slots = load_league_lineup_slots(settings_path)

    assert slots["hitters"] == ["C", "1B", "2B", "SS", "UTIL"]
    assert slots["pitchers"] == ["SP1", "SP2", "RP1", "P1"]
