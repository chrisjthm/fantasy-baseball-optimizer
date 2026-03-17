from fantasy_optimizer.aggregate import aggregate_lineup
from fantasy_optimizer.load_data import normalize_name
from fantasy_optimizer.models import LineupEntry, PlayerProjection
from fantasy_optimizer.models import ObjectiveConfig
from fantasy_optimizer.objective import build_category_context
from fantasy_optimizer.models import CandidateFilterConfig
from fantasy_optimizer.optimize import build_candidate_pool, compute_best_lineup_from_pool, rank_one_player_replacements


def make_player(name: str, positions: tuple[str, ...], hr: float, rbi: float, avg: float) -> PlayerProjection:
    ab = 500
    hits = round(ab * avg)
    return PlayerProjection(
        name=name,
        normalized_name=normalize_name(name),
        team="TST",
        eligible_positions=positions,
        pa=560,
        ab=ab,
        hits=hits,
        stats={"R": 70, "2B": 20, "3B": 1, "HR": hr, "RBI": rbi, "SB": 5, "BB": 50},
        source="test",
    )


def test_rank_one_player_replacements_prefers_better_swap():
    slots = ["1B", "LF"]
    lineup = [
        LineupEntry(slot="1B", player=make_player("Starter A", ("1B",), 20, 70, 0.260)),
        LineupEntry(slot="LF", player=make_player("Starter B", ("LF",), 15, 60, 0.250)),
    ]
    baseline_totals = aggregate_lineup(lineup)
    candidates = [
        make_player("Bench Upgrade", ("1B",), 30, 95, 0.290),
        make_player("Bench Sidegrade", ("LF",), 15, 62, 0.252),
    ]
    objective = ObjectiveConfig(
        mode="raw_gain",
        weights={"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.2, "RBI": 1.2, "SB": 0.8, "BB": 1.0, "AVG": 1.0},
        targets={},
    )
    context = build_category_context([entry.player for entry in lineup] + candidates)

    recommendations = rank_one_player_replacements(slots, lineup, candidates, baseline_totals, objective, context)

    assert recommendations[0].added[0].name == "Bench Upgrade"
    assert recommendations[0].removed[0].name == "Starter A"
    assert recommendations[0].slots == ("1B",)


def test_compute_best_lineup_from_pool_supports_internal_reshuffling():
    slots = ["CF", "RF"]
    baseline_lineup = [
        LineupEntry(slot="CF", player=make_player("Current CF", ("CF",), 10, 50, 0.260)),
        LineupEntry(slot="RF", player=make_player("Current RF", ("RF", "CF"), 15, 60, 0.265)),
    ]
    baseline_totals = aggregate_lineup(baseline_lineup)
    added_player = make_player("New RF", ("RF",), 30, 90, 0.280)
    pool = [baseline_lineup[0].player, baseline_lineup[1].player, added_player]
    objective = ObjectiveConfig(
        mode="raw_gain",
        weights={"R": 1.0, "2B": 1.0, "3B": 1.0, "HR": 1.0, "RBI": 1.0, "SB": 1.0, "BB": 1.0, "AVG": 1.0},
        targets={},
    )
    context = build_category_context(pool)

    lineup, _ = compute_best_lineup_from_pool(slots, pool, baseline_totals, objective, context)

    assert [(entry.slot, entry.player.name) for entry in lineup] == [("CF", "Current RF"), ("RF", "New RF")]


def test_build_candidate_pool_excludes_taken_players_when_requested():
    lineup = [
        LineupEntry(slot="1B", player=make_player("Starter A", ("1B",), 20, 70, 0.260)),
    ]
    projected_players = {
        make_player("Starter A", ("1B",), 20, 70, 0.260).normalized_name: make_player("Starter A", ("1B",), 20, 70, 0.260),
        make_player("Available Upgrade", ("1B",), 30, 90, 0.285).normalized_name: make_player("Available Upgrade", ("1B",), 30, 90, 0.285),
        make_player("Taken Upgrade", ("1B",), 35, 100, 0.290).normalized_name: make_player("Taken Upgrade", ("1B",), 35, 100, 0.290),
    }
    filters = CandidateFilterConfig(source="all", min_pa=0.0, positions=(), allow=(), block=(), limit=None)

    candidates = build_candidate_pool(
        projected_players,
        lineup,
        filters,
        rostered_names=set(),
        excluded_names={normalize_name("Taken Upgrade")},
    )

    assert [candidate.name for candidate in candidates] == ["Available Upgrade"]
