from __future__ import annotations

import argparse
import sys

from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.services import AnalysisRequest, run_analysis


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fantasy baseball optimizer Phase 3")
    parser.add_argument("--analysis-mode", choices=("hitters", "pitchers", "combined"), default="hitters")
    parser.add_argument("--hitters", help="Primary hitter projection TSV/CSV")
    parser.add_argument("--roster", help="Hitter position eligibility TSV/CSV used to supplement projections")
    parser.add_argument("--lineup", help="Hitter lineup YAML or JSON")
    parser.add_argument("--weights", help="Hitter objective YAML")
    parser.add_argument("--pitchers", help="Primary pitcher projection TSV/CSV")
    parser.add_argument("--pitcher-roster", help="Pitcher position eligibility TSV/CSV used to supplement projections")
    parser.add_argument("--pitcher-lineup", help="Pitcher lineup YAML or JSON")
    parser.add_argument("--pitcher-weights", help="Pitcher objective YAML")
    parser.add_argument("--current-team", help="Optional hitter roster file listing your currently rostered hitters")
    parser.add_argument("--current-pitching-team", help="Optional roster file listing your currently rostered pitchers")
    parser.add_argument("--taken-hitters", help="Optional TSV/CSV of Yahoo taken hitters used to identify unavailable hitters.")
    parser.add_argument("--taken-pitchers", help="Optional TSV/CSV of Yahoo taken pitchers used to identify unavailable pitchers.")
    parser.add_argument("--player-pool", choices=("all", "available"), default="all")
    parser.add_argument("--available-only", action="store_true", help="Deprecated alias for --player-pool available.")
    parser.add_argument("--aliases", help="Optional YAML mapping of alternate player names to canonical names")
    parser.add_argument("--candidates", help="Optional YAML candidate filter config")
    parser.add_argument(
        "--candidate-file",
        action="append",
        default=[],
        help="Optional extra hitter candidate projection file(s) with position eligibility columns",
    )
    parser.add_argument("--top-n", type=int, default=10, help="Number of recommendations to print")
    parser.add_argument(
        "--include-two-player",
        action="store_true",
        help="Also compute and report slower two-player replacement searches.",
    )
    parser.add_argument("--two-player-limit", type=int, default=30, help="Candidate cap for two-player pair search")
    parser.add_argument("--pitcher-sp-limit", type=int, help="Optional cap on SP candidates, preserving projection file order.")
    parser.add_argument("--pitcher-rp-limit", type=int, help="Optional cap on RP candidates, preserving projection file order.")
    parser.add_argument("--pitcher-drop-sp-limit", type=int, help="Optional cap on droppable SPs, using the worst rostered SPs by projection-file order.")
    parser.add_argument("--pitcher-drop-rp-limit", type=int, help="Optional cap on droppable RPs, using the worst rostered RPs by projection-file order.")
    parser.add_argument("--export-csv", help="Optional CSV export path prefix for ranked recommendations")
    parser.add_argument("--export-markdown", help="Optional markdown report output path")
    parser.add_argument("--auto-best-lineup", action="store_true", help="Also compute the best legal lineup from current roster")
    parser.add_argument("--log-level", default="WARNING", help="Python logging level, e.g. INFO")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run_analysis(AnalysisRequest(**vars(args)))
    except DataValidationError as exc:
        print(f"Input error:\n{exc}", file=sys.stderr)
        return 2

    print(result.console_output, end="")
    if result.exported_csv_paths:
        print(f"Exported CSV recommendations to {', '.join(result.exported_csv_paths)}")
    if result.exported_markdown_path:
        print(f"Exported markdown report to {result.exported_markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
