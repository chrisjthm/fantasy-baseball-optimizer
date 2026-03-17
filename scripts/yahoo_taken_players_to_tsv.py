from __future__ import annotations

import argparse
import csv
from pathlib import Path

from fantasy_optimizer.yahoo_owned_players import paginate_taken_players, parse_players_curl_command, to_tsv_rows


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape Yahoo taken-player pages and write TSVs for taken batters and pitchers."
    )
    parser.add_argument(
        "--curl-file",
        required=True,
        help="Path to a text file containing a DevTools 'Copy as cURL' command for a Yahoo players page request.",
    )
    parser.add_argument("--batters-output", default="all_taken_batters.tsv", help="Output TSV path for taken batters.")
    parser.add_argument("--pitchers-output", default="all_taken_pitchers.tsv", help="Output TSV path for taken pitchers.")
    parser.add_argument("--page-size", type=int, default=25, help="Yahoo players page size.")
    parser.add_argument("--max-pages", type=int, default=200, help="Maximum number of pages to request per position group.")
    parser.add_argument("--insecure", action="store_true", help="Disable SSL verification for Yahoo requests.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    request = parse_players_curl_command(Path(args.curl_file).read_text(encoding="utf-8"))

    batter_players = paginate_taken_players(
        request.url,
        request.headers,
        verify_ssl=not args.insecure,
        pos="B",
        page_size=args.page_size,
        max_pages=args.max_pages,
    )
    pitcher_players = paginate_taken_players(
        request.url,
        request.headers,
        verify_ssl=not args.insecure,
        pos="P",
        page_size=args.page_size,
        max_pages=args.max_pages,
    )

    write_tsv(args.batters_output, to_tsv_rows(batter_players))
    write_tsv(args.pitchers_output, to_tsv_rows(pitcher_players))

    print(
        "Seed request detected:"
        f" pos={request.seed_pos or 'unknown'}"
        f" status={request.seed_status or 'unknown'}"
    )
    print(f"Wrote {len(batter_players)} taken batters to {args.batters_output}")
    print(f"Wrote {len(pitcher_players)} taken pitchers to {args.pitchers_output}")
    return 0


def write_tsv(path: str, rows: list[list[str]]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerows(rows)


if __name__ == "__main__":
    raise SystemExit(main())
