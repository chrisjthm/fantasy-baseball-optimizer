from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from fantasy_optimizer.yahoo_positions import fetch_yahoo_fantasy_xml


@dataclass(frozen=True)
class YahooOwnedPlayer:
    player_id: str
    name: str
    mlb_team: str
    positions: str
    owner_team: str
    owner_team_id: str


@dataclass(frozen=True)
class YahooPlayersRequest:
    url: str
    headers: dict[str, str]
    seed_pos: str
    seed_status: str


class YahooPlayersTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_tbody = False
        self.in_tr = False
        self.cell_index = -1
        self.current_row: dict[str, str] | None = None
        self.current_cell_text: list[str] = []
        self.capture_meta_text = False
        self.players: list[YahooOwnedPlayer] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {key: value or "" for key, value in attrs}
        if tag == "tbody":
            self.in_tbody = True
            return
        if not self.in_tbody:
            return

        if tag == "tr":
            self.in_tr = True
            self.cell_index = -1
            self.current_row = {
                "player_id": "",
                "name": "",
                "meta": "",
                "owner_team": "",
                "owner_team_id": "",
            }
            return

        if not self.in_tr or self.current_row is None:
            return

        if tag == "td":
            self.cell_index += 1
            self.current_cell_text = []
            self.capture_meta_text = False
            return

        if tag == "a":
            if self.cell_index == 2 and "data-ys-playerid" in attr_map:
                self.current_row["player_id"] = attr_map["data-ys-playerid"]
                if attr_map.get("title"):
                    self.current_row["name"] = attr_map["title"]
            elif self.cell_index == 4:
                href = attr_map.get("href", "")
                team_match = re.search(r"/b1/\d+/(\d+)", href)
                if team_match:
                    self.current_row["owner_team_id"] = team_match.group(1)
        elif tag == "span" and self.cell_index == 2:
            class_name = attr_map.get("class", "")
            if "Fz-xxs" in class_name:
                self.capture_meta_text = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "tbody":
            self.in_tbody = False
            return
        if not self.in_tbody:
            return

        if tag == "td":
            text = _collapse_text(self.current_cell_text)
            if self.current_row is not None and self.cell_index == 4 and text:
                self.current_row["owner_team"] = text
            self.current_cell_text = []
            self.capture_meta_text = False
            return

        if tag == "tr" and self.in_tr and self.current_row is not None:
            player = _player_from_row(self.current_row)
            if player is not None:
                self.players.append(player)
            self.in_tr = False
            self.current_row = None
            self.cell_index = -1

    def handle_data(self, data: str) -> None:
        if not self.in_tbody or not self.in_tr or self.current_row is None:
            return
        text = data.strip()
        if not text:
            return
        self.current_cell_text.append(text)
        if self.capture_meta_text:
            existing = self.current_row["meta"]
            self.current_row["meta"] = f"{existing} {text}".strip() if existing else text


def fetch_players_response_json(url: str, headers: dict[str, str], *, verify_ssl: bool = True) -> dict:
    return json.loads(fetch_yahoo_fantasy_xml(url, headers=headers, verify_ssl=verify_ssl))


def extract_players_from_response_json(payload: dict) -> list[YahooOwnedPlayer]:
    content = payload.get("content", "")
    parser = YahooPlayersTableParser()
    parser.feed(content)
    return parser.players


def paginate_taken_players(
    base_url: str,
    headers: dict[str, str],
    *,
    verify_ssl: bool,
    pos: str,
    page_size: int = 25,
    max_pages: int = 200,
) -> list[YahooOwnedPlayer]:
    return paginate_taken_players_with_fetcher(
        lambda url, headers, verify_ssl=True: fetch_yahoo_fantasy_xml(url, headers=headers, verify_ssl=verify_ssl),
        base_url,
        headers=headers,
        verify_ssl=verify_ssl,
        pos=pos,
        page_size=page_size,
        max_pages=max_pages,
    )


def paginate_taken_players_with_fetcher(
    fetch_text,
    base_url: str,
    *,
    headers: dict[str, str],
    verify_ssl: bool,
    pos: str,
    page_size: int = 25,
    max_pages: int = 200,
    progress_callback=None,
) -> list[YahooOwnedPlayer]:
    seen_ids: set[str] = set()
    players: list[YahooOwnedPlayer] = []

    for page_index in range(max_pages):
        if progress_callback is not None:
            progress_callback(f"Fetching Yahoo taken players: pos={pos}, page={page_index + 1}")
        url = build_players_url(base_url, pos=pos, status="T", count=page_index * page_size)
        payload = json.loads(fetch_text(url, headers, verify_ssl=verify_ssl))
        batch = extract_players_from_response_json(payload)
        new_batch = [player for player in batch if player.player_id and player.player_id not in seen_ids]
        if not new_batch:
            if progress_callback is not None:
                progress_callback(f"Finished Yahoo taken players: pos={pos}, total={len(players)}")
            break
        for player in new_batch:
            seen_ids.add(player.player_id)
            players.append(player)

    return players


def build_players_url(base_url: str, *, pos: str, status: str, count: int) -> str:
    parsed = urlparse(base_url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    query["pos"] = [pos]
    query["status"] = [status]
    query["count"] = [str(count)]
    query["jsenabled"] = ["1"]
    encoded_query = urlencode(query, doseq=True)
    return urlunparse(parsed._replace(query=encoded_query))


def parse_curl_command(command: str) -> tuple[str, dict[str, str]]:
    import shlex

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
            name, value = _split_header(tokens[index])
            headers[name] = value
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


def parse_players_curl_command(command: str) -> YahooPlayersRequest:
    url, headers = parse_curl_command(command)
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    seed_pos = query.get("pos", [""])[0]
    seed_status = query.get("status", [""])[0]
    return YahooPlayersRequest(url=url, headers=headers, seed_pos=seed_pos, seed_status=seed_status)


def to_tsv_rows(players: list[YahooOwnedPlayer]) -> list[list[str]]:
    rows = [["Player", "Positions", "Owner Team", "Owner Team ID", "MLB Team", "Player ID"]]
    for player in sorted(players, key=lambda item: item.name.casefold()):
        rows.append([player.name, player.positions, player.owner_team, player.owner_team_id, player.mlb_team, player.player_id])
    return rows


def _player_from_row(row: dict[str, str]) -> YahooOwnedPlayer | None:
    if not row["player_id"] or not row["name"] or not row["owner_team"]:
        return None
    meta = row["meta"]
    mlb_team = ""
    positions = ""
    if " - " in meta:
        mlb_team, positions = [part.strip() for part in meta.split(" - ", 1)]
    return YahooOwnedPlayer(
        player_id=row["player_id"],
        name=row["name"],
        mlb_team=mlb_team,
        positions=positions,
        owner_team=row["owner_team"],
        owner_team_id=row["owner_team_id"],
    )


def _collapse_text(parts: list[str]) -> str:
    return " ".join(part.strip() for part in parts if part.strip())


def _split_header(header: str) -> tuple[str, str]:
    if ":" not in header:
        raise ValueError(f"Malformed cURL header: {header!r}")
    name, value = header.split(":", 1)
    return name.strip(), value.strip()
