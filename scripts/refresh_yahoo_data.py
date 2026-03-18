from __future__ import annotations

import argparse
import sys

from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.services import RefreshRequest, refresh_yahoo_prereqs
from fantasy_optimizer.yahoo_browser import YahooSessionError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Refresh Yahoo eligibility/taken-player data using a dedicated local browser profile session."
    )
    parser.add_argument("--config", help="Optional YAML config for Yahoo browser-session bootstrap.")
    parser.add_argument("--browser-family", default=None, help="Browser family. v1 supports chromium.")
    parser.add_argument("--browser-channel", default=None, help="Chromium-family channel, e.g. chrome.")
    parser.add_argument("--user-data-dir", default=None, help="Dedicated browser user data directory for optimizer Yahoo login/session.")
    parser.add_argument("--profile-directory", default=None, help="Optional Chromium profile directory name inside that dedicated user data dir.")
    parser.add_argument("--league-id", default=None, help="Yahoo league id, e.g. 1225.")
    parser.add_argument("--league-key", default=None, help="Optional Yahoo league key override, e.g. 469.l.1225.")
    parser.add_argument("--team-name", default=None, help="Optional Yahoo fantasy team name to regenerate config/current_lineup.yaml.")
    parser.add_argument("--page-size", type=int, default=None, help="Taken-players page size.")
    parser.add_argument("--max-pages", type=int, default=None, help="Maximum taken-players pages to fetch per position group.")
    parser.add_argument("--headless", action="store_true", help="Run the browser session headlessly.")
    parser.add_argument("--eligibility-output", default=None, help="Output path for yahoo_position_eligibility.tsv.")
    parser.add_argument("--taken-batters-output", default=None, help="Output path for all_taken_batters.tsv.")
    parser.add_argument("--taken-pitchers-output", default=None, help="Output path for all_taken_pitchers.tsv.")
    parser.add_argument("--lineup-output", default=None, help="Optional output path for generated lineup config.")
    parser.add_argument("--league-settings", default=None, help="League settings TSV used for lineup generation.")
    parser.add_argument("--objective", default=None, help="Objective YAML used for lineup generation.")
    parser.add_argument("--hitters", default=None, help="Hitter projections TSV used for lineup generation.")
    parser.add_argument("--pitchers", default=None, help="Pitcher projections TSV used for lineup generation.")
    parser.add_argument("--aliases", default=None, help="Optional aliases YAML used for lineup generation.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = refresh_yahoo_prereqs(RefreshRequest(
            config_path=args.config,
            overrides={
                "browser_family": args.browser_family,
                "browser_channel": args.browser_channel,
                "user_data_dir": args.user_data_dir,
                "profile_directory": args.profile_directory,
                "league_id": args.league_id,
                "league_key": args.league_key,
                "team_name": args.team_name,
                "page_size": args.page_size,
                "max_pages": args.max_pages,
                "headless": args.headless if args.headless else None,
                "eligibility_output": args.eligibility_output,
                "taken_batters_output": args.taken_batters_output,
                "taken_pitchers_output": args.taken_pitchers_output,
                "lineup_output": args.lineup_output,
                "league_settings_path": args.league_settings,
                "objective_path": args.objective,
                "hitter_projections_path": args.hitters,
                "pitcher_projections_path": args.pitchers,
                "aliases_path": args.aliases,
            },
        ))
    except (DataValidationError, YahooSessionError) as exc:
        print(f"Input error:\n{exc}", file=sys.stderr)
        return 2

    outputs = result.outputs
    print(f"Wrote position eligibility to {outputs['eligibility_output']}")
    print(f"Wrote taken batters to {outputs['taken_batters_output']}")
    print(f"Wrote taken pitchers to {outputs['taken_pitchers_output']}")
    if "lineup_output" in outputs:
        print(f"Updated lineup config at {outputs['lineup_output']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
