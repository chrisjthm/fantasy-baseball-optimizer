import pytest

from fantasy_optimizer.lineup import build_lineup, find_best_lineup, is_player_eligible_for_slot
from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import PlayerProjection


def make_player(name: str, positions: tuple[str, ...]) -> PlayerProjection:
    return PlayerProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=positions,
        pa=600,
        ab=500,
        hits=140,
        stats={"R": 80, "2B": 25, "3B": 2, "HR": 20, "RBI": 75, "SB": 10, "BB": 60},
        source="test",
    )


def test_is_player_eligible_for_slot_supports_util():
    player = make_player("Flex Bat", ("LF", "CF"))
    assert is_player_eligible_for_slot(player, "UTIL")
    assert is_player_eligible_for_slot(player, "CF")
    assert not is_player_eligible_for_slot(player, "1B")


def test_is_player_eligible_for_slot_supports_numbered_slots():
    player = make_player("Starter SP", ("SP",))
    assert is_player_eligible_for_slot(player, "SP1")
    assert is_player_eligible_for_slot(player, "SP_2")


def test_is_player_eligible_for_slot_supports_generic_pitcher_slot():
    starter = make_player("Starter SP", ("SP",))
    reliever = make_player("Reliever RP", ("RP",))
    assert is_player_eligible_for_slot(starter, "P")
    assert is_player_eligible_for_slot(reliever, "P")


def test_build_lineup_rejects_duplicates():
    player = make_player("Repeat Bat", ("1B",))
    with pytest.raises(DataValidationError):
        build_lineup(
            ["1B", "UTIL"],
            {"1B": "Repeat Bat", "UTIL": "Repeat Bat"},
            {normalize_name("Repeat Bat"): player},
        )


def test_find_best_lineup_supports_repeated_numbered_slots():
    player_a = make_player("SP A", ("SP",))
    player_b = make_player("SP B", ("SP",))
    player_c = make_player("SP C", ("SP",))

    lineup, _ = find_best_lineup(
        ["SP1", "SP2"],
        [player_a, player_b, player_c],
        score_fn=lambda totals: totals["HR"],
    )

    assert len(lineup) == 2
    assert all(entry.slot in {"SP1", "SP2"} for entry in lineup)
    assert len({entry.player.name for entry in lineup}) == 2


def test_find_best_lineup_supports_mixed_pitcher_family_slots():
    starter_a = make_player("SP A", ("SP",))
    starter_b = make_player("SP B", ("SP",))
    reliever = make_player("RP A", ("RP",))

    lineup, _ = find_best_lineup(
        ["SP1", "RP1", "P1"],
        [starter_a, starter_b, reliever],
        score_fn=lambda totals: totals["HR"],
    )

    assert len(lineup) == 3
    assert {entry.slot for entry in lineup} == {"SP1", "RP1", "P1"}
    assert {entry.player.name for entry in lineup} == {"SP A", "SP B", "RP A"}
