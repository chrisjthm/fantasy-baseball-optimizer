from __future__ import annotations

import argparse

from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.services import LineupGenerationRequest, generate_lineup_from_team


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Populate config/current_lineup.yaml starters and bench for a Yahoo team using taken-player TSVs."
    )
    parser.add_argument("--team-name", required=True, help="Exact Yahoo fantasy team name to populate from.")
    parser.add_argument("--lineup-config", help="Optional existing shared lineup config path to update.")
    parser.add_argument("--league-settings", default="league_settings.tsv", help="League settings TSV used to derive slots when --lineup-config is omitted.")
    parser.add_argument("--weights-config", default="config/objective.yaml", help="Shared objective config path.")
    parser.add_argument("--hitters", default="hitter_projections_thebatx.tsv", help="Hitter projections TSV/CSV.")
    parser.add_argument("--pitchers", default="pitcher_projections_atc.tsv", help="Pitcher projections TSV/CSV.")
    parser.add_argument("--taken-batters", default="all_taken_batters.tsv", help="Taken batters TSV/CSV.")
    parser.add_argument("--taken-pitchers", default="all_taken_pitchers.tsv", help="Taken pitchers TSV/CSV.")
    parser.add_argument("--aliases", help="Optional YAML aliases file.")
    parser.add_argument("--output", help="Optional output path. Defaults to overwriting --lineup-config.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        generate_lineup_from_team(
            LineupGenerationRequest(
                team_name=args.team_name,
                weights_config_path=args.weights_config,
                hitter_projections_path=args.hitters,
                pitcher_projections_path=args.pitchers,
                taken_batters_path=args.taken_batters,
                taken_pitchers_path=args.taken_pitchers,
                lineup_config_path=args.lineup_config,
                league_settings_path=args.league_settings,
                aliases_path=args.aliases,
                output_path=args.output,
            )
        )
    except DataValidationError as exc:
        raise SystemExit(f"Input error:\n{exc}")
    print(f"Updated lineup config for team: {args.team_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
