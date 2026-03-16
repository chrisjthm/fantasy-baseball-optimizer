from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

from fantasy_optimizer.yahoo_positions import (
    fetch_yahoo_fantasy_xml,
    merge_players,
    parse_yahoo_fantasy_players_xml,
    write_position_tsv,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert Yahoo Fantasy player eligibility XML into a TSV the optimizer can consume."
    )
    parser.add_argument("--xml", action="append", default=[], help="Path to a saved Yahoo fantasy XML response file.")
    parser.add_argument("--url", help="Yahoo Fantasy XML endpoint URL to fetch directly.")
    parser.add_argument(
        "--curl-file",
        help="Path to a text file containing a 'Copy as cURL' command from DevTools for the Yahoo request.",
    )
    parser.add_argument(
        "--header",
        action="append",
        default=[],
        help="Optional request header in 'Name: Value' format. Repeat as needed for Cookie, User-Agent, etc.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Output TSV path. The file will include Player and Positions columns for the optimizer.",
    )
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Disable SSL certificate verification for the direct URL fetch.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not args.xml and not args.url and not args.curl_file:
        print("Provide at least one --xml file, a --url, or a --curl-file.", file=sys.stderr)
        return 2

    xml_payloads: list[str] = []
    for path in args.xml:
        xml_payloads.append(Path(path).read_text(encoding="utf-8"))

    request_url = args.url
    request_headers = _parse_headers(args.header)
    if args.curl_file:
        curl_url, curl_headers = _parse_curl_command(Path(args.curl_file).read_text(encoding="utf-8"))
        request_url = request_url or curl_url
        merged_headers = dict(curl_headers)
        merged_headers.update(request_headers)
        request_headers = merged_headers

    if request_url:
        xml_payloads.append(
            fetch_yahoo_fantasy_xml(
                request_url,
                headers=request_headers,
                verify_ssl=not args.insecure,
            )
        )

    players = []
    for payload in xml_payloads:
        players.extend(parse_yahoo_fantasy_players_xml(payload))

    merged_players = merge_players(players)
    write_position_tsv(args.output, merged_players)
    print(f"Wrote {len(merged_players)} players to {args.output}")
    return 0


def _parse_headers(headers: list[str]) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for header in headers:
        if ":" not in header:
            raise ValueError(f"Invalid header {header!r}. Expected 'Name: Value'.")
        name, value = header.split(":", 1)
        clean_name = _normalize_header_text(name.strip())
        clean_value = _normalize_header_text(value.strip())
        try:
            clean_name.encode("latin-1")
            clean_value.encode("latin-1")
        except UnicodeEncodeError as exc:
            raise ValueError(
                "Header values must be plain text. If you copied from DevTools and see a Unicode ellipsis or curly quotes, "
                "use the full untruncated ASCII value instead."
            ) from exc
        parsed[clean_name] = clean_value
    return parsed


def _normalize_header_text(value: str) -> str:
    return (
        value.replace("\u2026", "...")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u00a0", " ")
    )


def _parse_curl_command(command: str) -> tuple[str, dict[str, str]]:
    tokens = shlex.split(command.strip())
    if not tokens:
        raise ValueError("The cURL file is empty.")

    headers: dict[str, str] = {}
    url = ""
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "curl":
            index += 1
            continue
        if token in {"-H", "--header"}:
            index += 1
            if index >= len(tokens):
                raise ValueError("Malformed cURL command: missing value after -H/--header.")
            header_name, header_value = _split_curl_header(tokens[index])
            headers[header_name] = header_value
        elif token == "--url":
            index += 1
            if index >= len(tokens):
                raise ValueError("Malformed cURL command: missing value after --url.")
            url = tokens[index]
        elif token.startswith("http://") or token.startswith("https://"):
            url = token
        index += 1

    if not url:
        raise ValueError("Could not find a URL in the cURL command.")
    return url, headers


def _split_curl_header(header: str) -> tuple[str, str]:
    if ":" not in header:
        raise ValueError(f"Malformed cURL header: {header!r}")
    name, value = header.split(":", 1)
    return _normalize_header_text(name.strip()), _normalize_header_text(value.strip())


if __name__ == "__main__":
    raise SystemExit(main())
