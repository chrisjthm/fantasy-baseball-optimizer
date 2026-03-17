from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from fantasy_optimizer.aggregate import aggregate_lineup, player_contribution_rows
from fantasy_optimizer.lineup import build_lineup
from fantasy_optimizer.load_data import (
    DataValidationError,
    load_candidate_filter_config,
    load_hitter_projections,
    load_lineup_config,
    load_name_aliases,
    load_name_list,
    load_objective_config,
    load_roster_positions,
)
from fantasy_optimizer.objective import build_category_context
from fantasy_optimizer.optimize import (
    build_candidate_pool,
    compute_best_lineup_from_pool,
    positional_bottlenecks,
    rank_one_player_replacements,
    rank_two_player_replacements,
)
from fantasy_optimizer.report import (
    export_markdown_report,
    export_recommendations_csv,
    format_player_table,
    format_recommendations,
    format_strengths_and_weaknesses,
    format_totals_table,
)


LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fantasy baseball hitter optimizer Phase 2")
    parser.add_argument("--hitters", required=True, help="Primary hitter projection TSV/CSV")
    parser.add_argument("--roster", required=True, help="Position eligibility TSV/CSV used to supplement projections")
    parser.add_argument("--lineup", required=True, help="YAML or JSON lineup config")
    parser.add_argument("--weights", required=True, help="YAML objective config")
    parser.add_argument("--current-team", help="Optional roster file listing your currently rostered players")
    parser.add_argument(
        "--taken-hitters",
        help="Optional TSV/CSV of Yahoo taken hitters used to identify unavailable players.",
    )
    parser.add_argument(
        "--player-pool",
        choices=("all", "available"),
        default="all",
        help="Candidate pool scope: all projected hitters or only hitters not found in --taken-hitters.",
    )
    parser.add_argument(
        "--available-only",
        action="store_true",
        help="Deprecated alias for --player-pool available.",
    )
    parser.add_argument("--aliases", help="Optional YAML mapping of alternate player names to canonical names")
    parser.add_argument("--candidates", help="Optional YAML candidate filter config")
    parser.add_argument(
        "--candidate-file",
        action="append",
        default=[],
        help="Optional extra candidate projection file(s) with position eligibility columns",
    )
    parser.add_argument("--top-n", type=int, default=10, help="Number of recommendations to print")
    parser.add_argument("--two-player-limit", type=int, default=30, help="Candidate cap for two-player pair search")
    parser.add_argument("--export-csv", help="Optional CSV export path prefix for ranked recommendations")
    parser.add_argument("--export-markdown", help="Optional markdown report output path")
    parser.add_argument("--auto-best-lineup", action="store_true", help="Also compute the best legal lineup from current roster")
    parser.add_argument("--log-level", default="WARNING", help="Python logging level, e.g. INFO")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.WARNING))

    try:
        aliases = load_name_aliases(args.aliases)
        roster_positions = load_roster_positions(args.roster, aliases)
        projected_players = load_hitter_projections(
            args.hitters,
            source="primary_projections",
            fallback_positions=roster_positions,
            aliases=aliases,
        )
        for candidate_file in args.candidate_file:
            projected_players.update(
                load_hitter_projections(
                    candidate_file,
                    source="candidate_file",
                    fallback_positions=roster_positions,
                    aliases=aliases,
                )
            )

        slots, lineup_config = load_lineup_config(args.lineup)
        objective = load_objective_config(args.weights)
        candidate_filters = load_candidate_filter_config(args.candidates)
        lineup_entries = build_lineup(slots, lineup_config, projected_players)
        totals = aggregate_lineup(lineup_entries)
        category_context = build_category_context(list(projected_players.values()))
        rostered_names = load_name_list(args.current_team, aliases) if args.current_team else set()
        unavailable_names = set()
        if args.taken_hitters:
            unavailable_names = load_name_list(args.taken_hitters, aliases)
        player_pool = "available" if args.available_only else args.player_pool
        if player_pool == "available" and not args.taken_hitters:
            raise DataValidationError(
                "--player-pool available requires --taken-hitters so unavailable players can be filtered."
            )

        candidate_pool = build_candidate_pool(
            projected_players,
            lineup_entries,
            candidate_filters,
            rostered_names,
            excluded_names=unavailable_names if player_pool == "available" else set(),
        )
        one_player = rank_one_player_replacements(
            slots,
            lineup_entries,
            candidate_pool,
            totals,
            objective,
            category_context,
        )
        two_player = rank_two_player_replacements(
            slots,
            lineup_entries,
            candidate_pool,
            totals,
            objective,
            category_context,
            candidate_pair_limit=args.two_player_limit,
        )
        bottlenecks = positional_bottlenecks(slots, list(projected_players.values()))

        best_roster_lineup = None
        best_roster_totals = None
        if args.auto_best_lineup and args.current_team:
            current_team_names = load_name_list(args.current_team, aliases)
            current_team_pool = [
                player for player in projected_players.values() if player.normalized_name in current_team_names
            ]
            best_roster_lineup, _ = compute_best_lineup_from_pool(
                slots,
                current_team_pool,
                totals,
                objective,
                category_context,
            )
            best_roster_totals = aggregate_lineup(best_roster_lineup)
    except DataValidationError as exc:
        print(f"Input error:\n{exc}", file=sys.stderr)
        return 2

    current_rows = player_contribution_rows(lineup_entries)
    category_summary = format_strengths_and_weaknesses(
        totals,
        objective.weights,
        list(projected_players.values()),
        len(lineup_entries),
    )

    print("Current lineup")
    print(format_player_table(current_rows))
    print()
    print(format_totals_table(totals))
    print(category_summary)
    print()
    print("Positional bottlenecks")
    for message in bottlenecks[: len(slots)]:
        print(f"  - {message}")
    if best_roster_lineup and best_roster_totals:
        print()
        print("Best lineup from current roster")
        print(format_player_table(player_contribution_rows(best_roster_lineup)))
        print(format_totals_table(best_roster_totals))
    print()
    print(f"Top one-player replacements ({objective.mode})")
    print(format_recommendations(one_player, args.top_n))
    print()
    print(f"Top two-player replacements ({objective.mode})")
    print(format_recommendations(two_player, args.top_n))

    if args.export_csv:
        one_player_path = Path(args.export_csv)
        two_player_path = one_player_path.with_name(f"{one_player_path.stem}.two_player{one_player_path.suffix or '.csv'}")
        export_recommendations_csv(one_player_path, one_player)
        export_recommendations_csv(two_player_path, two_player)
        print(f"\nExported CSV recommendations to {one_player_path} and {two_player_path}")
    if args.export_markdown:
        export_markdown_report(
            args.export_markdown,
            current_totals=totals,
            current_lineup_rows=current_rows,
            category_summary=category_summary,
            positional_bottlenecks=bottlenecks,
            one_player=one_player,
            two_player=two_player,
        )
        print(f"Exported markdown report to {args.export_markdown}")

    LOGGER.info("Phase 2 optimization complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
