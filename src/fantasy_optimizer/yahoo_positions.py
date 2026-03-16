from __future__ import annotations

import csv
import gzip
import re
import ssl
import zlib
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class YahooEligiblePlayer:
    player_id: str
    name: str
    team: str
    display_position: str
    eligible_positions: tuple[str, ...]


def fetch_yahoo_fantasy_xml(
    url: str,
    headers: dict[str, str] | None = None,
    *,
    verify_ssl: bool = True,
) -> str:
    request = urllib.request.Request(url, headers=headers or {})
    context = None if verify_ssl else ssl._create_unverified_context()
    with urllib.request.urlopen(request, context=context) as response:
        payload = response.read()
        encoding = (response.headers.get("Content-Encoding") or "").lower()
        payload = _decode_http_payload(payload, encoding)
        return payload.decode("utf-8")


def parse_yahoo_fantasy_players_xml(xml_text: str) -> list[YahooEligiblePlayer]:
    root = ET.fromstring(_normalize_xml(xml_text))
    _strip_namespaces(root)
    players: list[YahooEligiblePlayer] = []

    for player_node in root.findall(".//player"):
        name = _text(player_node.find("./name/full"))
        if not name:
            continue

        eligible_positions = tuple(
            dict.fromkeys(
                _normalize_position(position_node.text or "")
                for position_node in player_node.findall("./eligible_positions/position")
                if (position_node.text or "").strip()
            )
        )
        if not eligible_positions:
            continue

        players.append(
            YahooEligiblePlayer(
                player_id=_text(player_node.find("./player_id")),
                name=name,
                team=_text(player_node.find("./editorial_team_abbr")),
                display_position=_normalize_position(_text(player_node.find("./display_position"))),
                eligible_positions=eligible_positions,
            )
        )

    return players


def merge_players(players: list[YahooEligiblePlayer]) -> list[YahooEligiblePlayer]:
    merged: dict[str, YahooEligiblePlayer] = {}
    for player in players:
        key = player.player_id or player.name
        if key not in merged:
            merged[key] = player
            continue
        existing = merged[key]
        merged_positions = tuple(dict.fromkeys([*existing.eligible_positions, *player.eligible_positions]))
        merged[key] = YahooEligiblePlayer(
            player_id=existing.player_id or player.player_id,
            name=existing.name,
            team=existing.team or player.team,
            display_position=existing.display_position or player.display_position,
            eligible_positions=merged_positions,
        )
    return sorted(merged.values(), key=lambda player: player.name.casefold())


def write_position_tsv(path: str | Path, players: list[YahooEligiblePlayer]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["Player", "Positions", "Team", "Player ID", "Display Position"])
        for player in players:
            writer.writerow(
                [
                    player.name,
                    ", ".join(player.eligible_positions),
                    player.team,
                    player.player_id,
                    player.display_position,
                ]
            )


def _text(node: ET.Element | None) -> str:
    return (node.text or "").strip() if node is not None and node.text else ""


def _normalize_position(value: str) -> str:
    normalized = value.strip().upper()
    if normalized == "UTIL":
        return "UTIL"
    return normalized


def _normalize_xml(xml_text: str) -> str:
    if "yahoo:" in xml_text and "xmlns:yahoo=" not in xml_text:
        return re.sub(
            r"<fantasy_content\b",
            '<fantasy_content xmlns:yahoo="http://www.yahooapis.com/v1/base.rng"',
            xml_text,
            count=1,
        )
    return xml_text


def _decode_http_payload(payload: bytes, encoding: str) -> bytes:
    if encoding == "gzip":
        return gzip.decompress(payload)
    if encoding == "deflate":
        return zlib.decompress(payload)
    if payload[:2] == b"\x1f\x8b":
        return gzip.decompress(payload)
    return payload


def _strip_namespaces(root: ET.Element) -> None:
    for element in root.iter():
        if "}" in element.tag:
            element.tag = element.tag.split("}", 1)[1]
