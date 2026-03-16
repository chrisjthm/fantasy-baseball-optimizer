from __future__ import annotations

import argparse
import sys

from fantasy_optimizer.aggregate import aggregate_lineup, player_contribution_rows
from fantasy_optimizer.lineup import build_lineup
from fantasy_optimizer.load_data import (
    DataValidationError,
    load_hitter_projections,
    load_lineup_config,
    load_roster_positions,
    load_weights,
)
from fantasy_optimizer.optimize import candidate_pool_from_roster, rank_one_player_replacements
from fantasy_optimizer.report import (
    export_recommendations_csv,
    format_player_table,
    format_recommendations,
    format_strengths_and_weaknesses,
    format_totals_table,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fantasy baseball hitter optimizer MVP")
    parser.add_argument("--hitters", required=True, help="Primary hitter projection TSV/CSV")
    parser.add_argument("--roster", required=True, help="Roster TSV/CSV used to supplement positions")
    parser.add_argument("--lineup", required=True, help="YAML or JSON lineup config")
    parser.add_argument("--weights", required=True, help="YAML weights config")
    parser.add_argument(
        "--candidate-file",
        action="append",
        default=[],
        help="Optional extra candidate projection file(s) with position eligibility columns",
    )
    parser.add_argument("--top-n", type=int, default=10, help="Number of recommendations to print")
    parser.add_argument("--export-csv", help="Optional CSV export path for all ranked recommendations")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        roster_positions = load_roster_positions(args.roster)
        projected_players = load_hitter_projections(
            args.hitters,
            source="primary_projections",
            fallback_positions=roster_positions,
        )
        for candidate_file in args.candidate_file:
            projected_players.update(
                load_hitter_projections(candidate_file, source="candidate_file", fallback_positions=roster_positions)
            )

        slots, lineup_config = load_lineup_config(args.lineup)
        weights = load_weights(args.weights)
        lineup_entries = build_lineup(slots, lineup_config, projected_players)
        totals = aggregate_lineup(lineup_entries)
        candidate_pool = candidate_pool_from_roster(projected_players, lineup_entries)
        recommendations = rank_one_player_replacements(lineup_entries, candidate_pool, totals, weights)
    except DataValidationError as exc:
        print(f"Input error:\n{exc}", file=sys.stderr)
        return 2

    print("Current lineup")
    print(format_player_table(player_contribution_rows(lineup_entries)))
    print()
    print(format_totals_table(totals))
    print(format_strengths_and_weaknesses(totals, weights, list(projected_players.values()), len(lineup_entries)))
    print()
    print("Top one-player replacements")
    print(format_recommendations(recommendations, args.top_n))

    if args.export_csv:
        export_recommendations_csv(args.export_csv, recommendations)
        print(f"\nExported recommendations to {args.export_csv}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
