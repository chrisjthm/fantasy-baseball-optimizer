import json
from pathlib import Path

import yaml

from fantasy_optimizer.yahoo_browser import (
    YahooBrowserConfig,
    YahooSessionError,
    bootstrap_yahoo_profile,
    build_eligibility_url,
    build_league_home_url,
    build_players_base_url,
    discover_league_key_from_html,
    load_yahoo_browser_config,
    refresh_yahoo_data,
)


def test_load_yahoo_browser_config_from_yaml(tmp_path):
    config_path = tmp_path / "yahoo_browser.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "browser": {
                    "family": "chromium",
                    "channel": "chrome",
                    "user_data_dir": "/tmp/profile",
                    "profile_directory": "Default",
                },
                "yahoo": {"league_id": "1225", "team_name": "Example Team"},
                "paths": {"eligibility_output": "eligibility.tsv"},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    config = load_yahoo_browser_config(config_path, overrides={})

    assert config.browser_family == "chromium"
    assert config.browser_channel == "chrome"
    assert config.user_data_dir == "/tmp/profile"
    assert config.profile_directory == "Default"
    assert config.league_id == "1225"
    assert config.team_name == "Example Team"
    assert config.eligibility_output == "eligibility.tsv"


def test_build_urls_and_discover_league_key():
    assert build_league_home_url("1225") == "https://baseball.fantasysports.yahoo.com/b1/1225"
    assert build_players_base_url("1225") == "https://baseball.fantasysports.yahoo.com/b1/1225/players"
    assert "469.l.1225" in build_eligibility_url("469.l.1225")
    html = '<html><body><a href="/fantasy/v2/leagues;league_keys=469.l.1225/players">players</a></body></html>'
    assert discover_league_key_from_html(html, "1225") == "469.l.1225"


def test_refresh_yahoo_data_orchestrates_outputs(tmp_path):
    profile_dir = tmp_path / "profile"
    profile_dir.mkdir()
    config = YahooBrowserConfig(
        browser_family="chromium",
        browser_channel="chrome",
        user_data_dir=str(profile_dir),
        profile_directory="Default",
        league_id="1225",
        league_key=None,
        team_name="Example Team",
        page_size=25,
        max_pages=5,
        verify_ssl=True,
        headless=True,
        eligibility_output=str(tmp_path / "eligibility.tsv"),
        taken_batters_output=str(tmp_path / "batters.tsv"),
        taken_pitchers_output=str(tmp_path / "pitchers.tsv"),
        lineup_output=str(tmp_path / "current_lineup.yaml"),
        league_settings_path="league_settings.tsv",
        objective_path="config/objective.yaml",
        hitter_projections_path="hitter_projections_thebatx.tsv",
        pitcher_projections_path="pitcher_projections_atc.tsv",
        aliases_path=None,
        startup_timeout_ms=5000,
    )

    calls = {}

    class FakeSession:
        def __init__(self, passed_config):
            self.passed_config = passed_config

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return None

        def discover_league_key(self, league_id):
            assert league_id == "1225"
            return "469.l.1225"

        def fetch_text(self, url, *, headers=None):
            assert "469.l.1225" in url
            return (
                "<fantasy_content><leagues><league><players count='1'><player>"
                "<player_id>8875</player_id>"
                "<name><full>Bryce Harper</full></name>"
                "<editorial_team_abbr>PHI</editorial_team_abbr>"
                "<display_position>1B</display_position>"
                "<eligible_positions><position>1B</position><position>Util</position></eligible_positions>"
                "</player></players></league></leagues></fantasy_content>"
            )

        def fetch_json_text(self, url, headers, *, verify_ssl=True):
            del headers, verify_ssl
            if "pos=B" in url and "count=0" in url:
                return _players_json("Juan Soto", "100", "NYM", "RF", "Example Team", "7")
            if "pos=P" in url and "count=0" in url:
                return _players_json("Zack Wheeler", "200", "PHI", "SP", "Example Team", "7")
            return '{"content": "<table><tbody></tbody></table>"}'

    def fake_populator(**kwargs):
        calls.update(kwargs)
        Path(kwargs["output_path"]).write_text("hitters: {}\npitchers: {}\n", encoding="utf-8")

    outputs = refresh_yahoo_data(config, session_factory=FakeSession, lineup_populator=fake_populator)

    assert Path(outputs["eligibility_output"]).exists()
    assert Path(outputs["taken_batters_output"]).read_text(encoding="utf-8")
    assert Path(outputs["taken_pitchers_output"]).read_text(encoding="utf-8")
    assert Path(outputs["lineup_output"]).exists()
    assert calls["team_name"] == "Example Team"
    assert calls["taken_batters_path"] == str(tmp_path / "batters.tsv")
    assert calls["taken_pitchers_path"] == str(tmp_path / "pitchers.tsv")


def test_bootstrap_yahoo_profile_uses_dedicated_profile_path(tmp_path, monkeypatch):
    profile_dir = tmp_path / "optimizer-profile"
    config = YahooBrowserConfig(
        browser_family="chromium",
        browser_channel="chrome",
        user_data_dir=str(profile_dir),
        profile_directory=None,
        league_id="1225",
        league_key=None,
        team_name=None,
        page_size=25,
        max_pages=5,
        verify_ssl=True,
        headless=False,
        eligibility_output=str(tmp_path / "eligibility.tsv"),
        taken_batters_output=str(tmp_path / "batters.tsv"),
        taken_pitchers_output=str(tmp_path / "pitchers.tsv"),
        lineup_output=None,
        league_settings_path="league_settings.tsv",
        objective_path="config/objective.yaml",
        hitter_projections_path="hitter_projections_thebatx.tsv",
        pitcher_projections_path="pitcher_projections_atc.tsv",
        aliases_path=None,
        startup_timeout_ms=5000,
    )
    calls = {}

    class FakeSession:
        def __init__(self, passed_config):
            calls["config"] = passed_config

        def __enter__(self):
            calls["entered"] = True
            return self

        def __exit__(self, exc_type, exc, tb):
            calls["exited"] = True

        def open_login_ready_page(self):
            calls["opened"] = True

    monkeypatch.setattr("builtins.input", lambda _: "")
    bootstrap_yahoo_profile(config, session_factory=FakeSession)

    assert profile_dir.exists()
    assert calls["entered"] is True
    assert calls["opened"] is True


def test_bootstrap_yahoo_profile_waits_for_close_without_tty(tmp_path, monkeypatch):
    profile_dir = tmp_path / "optimizer-profile"
    config = YahooBrowserConfig(
        browser_family="chromium",
        browser_channel="chrome",
        user_data_dir=str(profile_dir),
        profile_directory=None,
        league_id="1225",
        league_key=None,
        team_name=None,
        page_size=25,
        max_pages=5,
        verify_ssl=True,
        headless=False,
        eligibility_output=str(tmp_path / "eligibility.tsv"),
        taken_batters_output=str(tmp_path / "batters.tsv"),
        taken_pitchers_output=str(tmp_path / "pitchers.tsv"),
        lineup_output=None,
        league_settings_path="league_settings.tsv",
        objective_path="config/objective.yaml",
        hitter_projections_path="hitter_projections_thebatx.tsv",
        pitcher_projections_path="pitcher_projections_atc.tsv",
        aliases_path=None,
        startup_timeout_ms=5000,
    )
    calls = {}

    class FakeSession:
        def __init__(self, passed_config):
            calls["config"] = passed_config

        def __enter__(self):
            calls["entered"] = True
            return self

        def __exit__(self, exc_type, exc, tb):
            calls["exited"] = True

        def open_login_ready_page(self):
            calls["opened"] = True

        def wait_until_closed(self):
            calls["waited_for_close"] = True

    class FakeStdin:
        @staticmethod
        def isatty():
            return False

    monkeypatch.setattr("fantasy_optimizer.yahoo_browser.sys.stdin", FakeStdin())

    bootstrap_yahoo_profile(config, session_factory=FakeSession)

    assert calls["opened"] is True
    assert calls["waited_for_close"] is True


def test_bootstrap_yahoo_profile_launches_background_session_when_not_waiting(tmp_path, monkeypatch):
    profile_dir = tmp_path / "optimizer-profile"
    config = YahooBrowserConfig(
        browser_family="chromium",
        browser_channel="chrome",
        user_data_dir=str(profile_dir),
        profile_directory=None,
        league_id="1225",
        league_key=None,
        team_name=None,
        page_size=25,
        max_pages=5,
        verify_ssl=True,
        headless=False,
        eligibility_output=str(tmp_path / "eligibility.tsv"),
        taken_batters_output=str(tmp_path / "batters.tsv"),
        taken_pitchers_output=str(tmp_path / "pitchers.tsv"),
        lineup_output=None,
        league_settings_path="league_settings.tsv",
        objective_path="config/objective.yaml",
        hitter_projections_path="hitter_projections_thebatx.tsv",
        pitcher_projections_path="pitcher_projections_atc.tsv",
        aliases_path=None,
        startup_timeout_ms=5000,
    )
    calls = {}

    class FakeThread:
        def __init__(self, *, target, args, name, daemon):
            calls["target"] = target
            calls["args"] = args
            calls["name"] = name
            calls["daemon"] = daemon

        def start(self):
            calls["started"] = True

    monkeypatch.setattr("fantasy_optimizer.yahoo_browser.threading.Thread", FakeThread)

    bootstrap_yahoo_profile(config, wait_for_confirmation=False)

    assert profile_dir.exists()
    assert calls["target"].__name__ == "_run_background_login_session"
    assert calls["args"][0] == config
    assert calls["name"] == "yahoo-bootstrap-login"
    assert calls["daemon"] is True
    assert calls["started"] is True


def test_refresh_yahoo_data_fails_fast_when_profile_needs_login(tmp_path):
    config = YahooBrowserConfig(
        browser_family="chromium",
        browser_channel="chrome",
        user_data_dir=str(tmp_path / "profile"),
        profile_directory=None,
        league_id="1225",
        league_key=None,
        team_name=None,
        page_size=25,
        max_pages=5,
        verify_ssl=True,
        headless=False,
        eligibility_output=str(tmp_path / "eligibility.tsv"),
        taken_batters_output=str(tmp_path / "batters.tsv"),
        taken_pitchers_output=str(tmp_path / "pitchers.tsv"),
        lineup_output=None,
        league_settings_path="league_settings.tsv",
        objective_path="config/objective.yaml",
        hitter_projections_path="hitter_projections_thebatx.tsv",
        pitcher_projections_path="pitcher_projections_atc.tsv",
        aliases_path=None,
        startup_timeout_ms=5000,
    )

    class FakeSession:
        def __init__(self, _config):
            pass

        def __enter__(self):
            raise YahooSessionError("Please run the Yahoo profile bootstrap/login step for this dedicated profile and retry.")

        def __exit__(self, exc_type, exc, tb):
            return None

    try:
        refresh_yahoo_data(config, session_factory=FakeSession)
    except YahooSessionError as exc:
        assert "retry" in str(exc).lower()
    else:
        raise AssertionError("Expected YahooSessionError when the dedicated profile is not logged in.")


def _players_json(name: str, player_id: str, mlb_team: str, positions: str, owner_team: str, owner_team_id: str) -> str:
    content = (
        "<table><tbody><tr>"
        "<td>1</td><td>2</td>"
        f"<td><a data-ys-playerid='{player_id}' title='{name}'></a><span class='Fz-xxs'>{mlb_team} - {positions}</span></td>"
        "<td>4</td>"
        f"<td><a href='/b1/1225/{owner_team_id}'>{owner_team}</a></td>"
        "</tr></tbody></table>"
    )
    return json.dumps({"content": content})
