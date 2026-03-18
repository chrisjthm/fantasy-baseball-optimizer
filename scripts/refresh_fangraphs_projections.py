from __future__ import annotations

import argparse
import sys

from fantasy_optimizer.fangraphs_projections import (
    DEFAULT_HITTER_URL,
    DEFAULT_PITCHER_URL,
    FangraphsProjectionConfig,
    FangraphsScrapeError,
    refresh_fangraphs_projections,
)
from fantasy_optimizer.load_data import DataValidationError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Refresh FanGraphs hitter and pitcher projection TSVs by scraping the rendered table with Playwright."
    )
    parser.add_argument("--browser-family", default="chromium", help="Browser family for Playwright. Defaults to chromium.")
    parser.add_argument("--browser-channel", default=None, help="Optional browser channel, e.g. chrome.")
    parser.add_argument("--headless", action="store_true", help="Run headlessly instead of showing the browser.")
    parser.add_argument("--timeout-ms", type=int, default=30000, help="Timeout waiting for the projections table to render.")
    parser.add_argument("--settle-ms", type=int, default=1250, help="Extra settle time after page-size or pagination changes.")
    parser.add_argument("--max-pages", type=int, default=50, help="Maximum pages to paginate per projection table if Infinity page size is unavailable.")
    parser.add_argument("--hitter-url", default=DEFAULT_HITTER_URL, help="FanGraphs hitter projection URL.")
    parser.add_argument("--pitcher-url", default=DEFAULT_PITCHER_URL, help="FanGraphs pitcher projection URL.")
    parser.add_argument("--hitter-output", default="hitter_projections_thebatx.tsv", help="Output path for hitter projections TSV.")
    parser.add_argument("--pitcher-output", default="pitcher_projections_atc.tsv", help="Output path for pitcher projections TSV.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = FangraphsProjectionConfig(
        browser_family=args.browser_family,
        browser_channel=args.browser_channel,
        headless=args.headless,
        timeout_ms=args.timeout_ms,
        settle_ms=args.settle_ms,
        max_pages=args.max_pages,
        hitter_url=args.hitter_url,
        pitcher_url=args.pitcher_url,
        hitter_output=args.hitter_output,
        pitcher_output=args.pitcher_output,
    )
    try:
        outputs = refresh_fangraphs_projections(config)
    except (DataValidationError, FangraphsScrapeError) as exc:
        print(f"Input error:\n{exc}", file=sys.stderr)
        return 2

    print(f"Wrote hitter projections to {outputs['hitters_output']}")
    print(f"Wrote pitcher projections to {outputs['pitchers_output']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
