import pytest

from fantasy_optimizer.lineup import build_lineup, is_player_eligible_for_slot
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


def test_build_lineup_rejects_duplicates():
    player = make_player("Repeat Bat", ("1B",))
    with pytest.raises(DataValidationError):
        build_lineup(
            ["1B", "UTIL"],
            {"1B": "Repeat Bat", "UTIL": "Repeat Bat"},
            {normalize_name("Repeat Bat"): player},
        )
