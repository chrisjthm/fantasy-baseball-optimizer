from __future__ import annotations

import argparse
import sys

from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.services import RefreshRequest, bootstrap_yahoo_login
from fantasy_optimizer.yahoo_browser import YahooSessionError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open the dedicated Yahoo browser profile so you can log in once before refreshing optimizer data."
    )
    parser.add_argument("--config", help="Optional YAML config for Yahoo browser bootstrap.")
    parser.add_argument("--browser-family", default=None, help="Browser family. v1 supports chromium.")
    parser.add_argument("--browser-channel", default=None, help="Chromium-family channel, e.g. chrome.")
    parser.add_argument("--user-data-dir", default=None, help="Dedicated browser user data directory for optimizer Yahoo login.")
    parser.add_argument("--profile-directory", default=None, help="Optional Chromium profile directory name.")
    parser.add_argument("--league-id", default=None, help="Yahoo league id, e.g. 1225.")
    parser.add_argument("--headless", action="store_true", help="Run headlessly. Not recommended for manual login.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        bootstrap_yahoo_login(
            RefreshRequest(
                config_path=args.config,
                overrides={
                    "browser_family": args.browser_family,
                    "browser_channel": args.browser_channel,
                    "user_data_dir": args.user_data_dir,
                    "profile_directory": args.profile_directory,
                    "league_id": args.league_id,
                    "headless": args.headless if args.headless else None,
                },
            )
        )
    except (DataValidationError, YahooSessionError) as exc:
        print(f"Input error:\n{exc}", file=sys.stderr)
        return 2

    print("Opened the dedicated Yahoo browser profile.")
    print("Log into Yahoo in that browser window, then close it when finished.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
