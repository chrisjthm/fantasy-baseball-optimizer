from __future__ import annotations

import re
import csv
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

from fantasy_optimizer.load_data import DataValidationError
from fantasy_optimizer.team_config import populate_lineup_config_for_team
from fantasy_optimizer.yahoo_owned_players import (
    paginate_taken_players_with_fetcher,
    to_tsv_rows,
)
from fantasy_optimizer.yahoo_positions import (
    merge_players,
    parse_yahoo_fantasy_players_xml,
    write_position_tsv,
)


YAHOO_AJAX_HEADERS = {
    "Accept": "*/*",
    "X-Requested-With": "XMLHttpRequest",
    "Ajax-Request": "true",
}


@dataclass(frozen=True)
class YahooBrowserConfig:
    browser_family: str
    browser_channel: str | None
    user_data_dir: str
    profile_directory: str | None
    league_id: str
    league_key: str | None
    team_name: str | None
    page_size: int
    max_pages: int
    verify_ssl: bool
    headless: bool
    eligibility_output: str
    taken_batters_output: str
    taken_pitchers_output: str
    lineup_output: str | None
    league_settings_path: str
    objective_path: str
    hitter_projections_path: str
    pitcher_projections_path: str
    aliases_path: str | None
    startup_timeout_ms: int


@dataclass(frozen=True)
class FetchResult:
    status: int
    body: str


class YahooSessionError(RuntimeError):
    """Raised when Yahoo browser-session fetching fails."""


def load_yahoo_browser_config(path: str | Path | None, overrides: dict[str, object]) -> YahooBrowserConfig:
    config_data: dict[str, object] = {}
    if path:
        with Path(path).open(encoding="utf-8") as handle:
            raw = yaml.safe_load(handle) or {}
        if not isinstance(raw, dict):
            raise DataValidationError("Yahoo browser config must be a mapping.")
        config_data = raw

    browser = _nested_dict(config_data.get("browser"))
    yahoo = _nested_dict(config_data.get("yahoo"))
    paths = _nested_dict(config_data.get("paths"))

    def pick(name: str, *sources, default=None):
        override = overrides.get(name)
        if override is not None:
            return override
        for source in sources:
            if source is not None:
                return source
        return default

    user_data_dir = pick("user_data_dir", browser.get("user_data_dir"), browser.get("profile_path"))
    league_id = pick("league_id", yahoo.get("league_id"))
    if not user_data_dir:
        raise DataValidationError("Yahoo browser config requires browser.user_data_dir or --user-data-dir.")
    if not league_id:
        raise DataValidationError("Yahoo browser config requires yahoo.league_id or --league-id.")

    return YahooBrowserConfig(
        browser_family=str(pick("browser_family", browser.get("family"), default="chromium")).strip().lower(),
        browser_channel=_optional_text(pick("browser_channel", browser.get("channel"), default="chrome")),
        user_data_dir=str(user_data_dir),
        profile_directory=_optional_text(pick("profile_directory", browser.get("profile_directory"))),
        league_id=str(league_id),
        league_key=_optional_text(pick("league_key", yahoo.get("league_key"))),
        team_name=_optional_text(pick("team_name", yahoo.get("team_name"))),
        page_size=int(pick("page_size", yahoo.get("page_size"), default=25)),
        max_pages=int(pick("max_pages", yahoo.get("max_pages"), default=200)),
        verify_ssl=bool(pick("verify_ssl", yahoo.get("verify_ssl"), default=True)),
        headless=bool(pick("headless", browser.get("headless"), default=False)),
        eligibility_output=str(pick("eligibility_output", paths.get("eligibility_output"), default="yahoo_position_eligibility.tsv")),
        taken_batters_output=str(pick("taken_batters_output", paths.get("taken_batters_output"), default="all_taken_batters.tsv")),
        taken_pitchers_output=str(pick("taken_pitchers_output", paths.get("taken_pitchers_output"), default="all_taken_pitchers.tsv")),
        lineup_output=_optional_text(pick("lineup_output", paths.get("lineup_output"))),
        league_settings_path=str(pick("league_settings_path", paths.get("league_settings"), default="league_settings.tsv")),
        objective_path=str(pick("objective_path", paths.get("objective"), default="config/objective.yaml")),
        hitter_projections_path=str(pick("hitter_projections_path", paths.get("hitters"), default="hitter_projections_thebatx.tsv")),
        pitcher_projections_path=str(pick("pitcher_projections_path", paths.get("pitchers"), default="pitcher_projections_atc.tsv")),
        aliases_path=_optional_text(pick("aliases_path", paths.get("aliases"))),
        startup_timeout_ms=int(pick("startup_timeout_ms", browser.get("startup_timeout_ms"), default=15000)),
    )


def refresh_yahoo_data(
    config: YahooBrowserConfig,
    *,
    session_factory=None,
    lineup_populator=populate_lineup_config_for_team,
    progress_callback=None,
) -> dict[str, str]:
    profile_path = Path(config.user_data_dir).expanduser()
    profile_path.mkdir(parents=True, exist_ok=True)
    if config.browser_family != "chromium":
        raise DataValidationError(f"Unsupported browser family for v1: {config.browser_family}")

    session_factory = session_factory or PlaywrightYahooSession
    _report_progress(progress_callback, "Preparing Yahoo browser session...")
    session = _build_session(session_factory, config, progress_callback, require_authenticated=True)
    outputs: dict[str, str] = {}
    try:
        with session:
            _report_progress(progress_callback, "Opening Yahoo league session...")
            league_key = config.league_key or session.discover_league_key(config.league_id)
            _report_progress(progress_callback, f"Fetching Yahoo position eligibility for league {league_key}...")
            eligibility_xml = session.fetch_text(
                build_eligibility_url(league_key),
                headers={"Accept": "application/xml,text/xml,*/*"},
            )
            eligible_players = merge_players(parse_yahoo_fantasy_players_xml(eligibility_xml))
            if not eligible_players:
                raise YahooSessionError(_recovery_message("position eligibility", config))
            write_position_tsv(config.eligibility_output, eligible_players)
            outputs["eligibility_output"] = config.eligibility_output

            _report_progress(progress_callback, "Fetching Yahoo taken batters...")
            batters = paginate_taken_players_with_fetcher(
                session.fetch_json_text,
                build_players_base_url(config.league_id),
                headers=YAHOO_AJAX_HEADERS,
                verify_ssl=config.verify_ssl,
                pos="B",
                page_size=config.page_size,
                max_pages=config.max_pages,
                progress_callback=progress_callback,
            )
            _report_progress(progress_callback, "Fetching Yahoo taken pitchers...")
            pitchers = paginate_taken_players_with_fetcher(
                session.fetch_json_text,
                build_players_base_url(config.league_id),
                headers=YAHOO_AJAX_HEADERS,
                verify_ssl=config.verify_ssl,
                pos="P",
                page_size=config.page_size,
                max_pages=config.max_pages,
                progress_callback=progress_callback,
            )
    except YahooSessionError:
        raise
    except Exception as exc:
        raise YahooSessionError(_recovery_message("Yahoo fetch", config)) from exc

    _write_tsv(config.taken_batters_output, to_tsv_rows(batters))
    _write_tsv(config.taken_pitchers_output, to_tsv_rows(pitchers))
    outputs["taken_batters_output"] = config.taken_batters_output
    outputs["taken_pitchers_output"] = config.taken_pitchers_output

    if config.team_name:
        _report_progress(progress_callback, f"Regenerating lineup config for {config.team_name}...")
        lineup_populator(
            team_name=config.team_name,
            weights_config_path=config.objective_path,
            hitter_projections_path=config.hitter_projections_path,
            pitcher_projections_path=config.pitcher_projections_path,
            taken_batters_path=config.taken_batters_output,
            taken_pitchers_path=config.taken_pitchers_output,
            lineup_config_path=config.lineup_output,
            league_settings_path=config.league_settings_path,
            aliases_path=config.aliases_path,
            output_path=config.lineup_output,
        )
        outputs["lineup_output"] = config.lineup_output or "config/current_lineup.yaml"

    _report_progress(progress_callback, "Yahoo refresh complete.")
    return outputs


def bootstrap_yahoo_profile(config: YahooBrowserConfig, *, session_factory=None, wait_for_confirmation: bool = True) -> None:
    profile_path = Path(config.user_data_dir).expanduser()
    profile_path.mkdir(parents=True, exist_ok=True)
    if config.browser_family != "chromium":
        raise DataValidationError(f"Unsupported browser family for v1: {config.browser_family}")

    if not wait_for_confirmation:
        _launch_detached_browser_for_login(config)
        return

    session_factory = session_factory or PlaywrightYahooSession
    with _build_session(session_factory, config, None, require_authenticated=False) as session:
        session.open_login_ready_page()
        if wait_for_confirmation:
            input(
                "Log into Yahoo in the opened dedicated browser profile, then press Enter here to continue..."
            )


def build_league_home_url(league_id: str) -> str:
    return f"https://baseball.fantasysports.yahoo.com/b1/{league_id}"


def build_players_base_url(league_id: str) -> str:
    return f"https://baseball.fantasysports.yahoo.com/b1/{league_id}/players"


def build_eligibility_url(league_key: str) -> str:
    return (
        "https://pub-api-ro.fantasysports.yahoo.com/fantasy/v2/"
        f"leagues;league_keys={league_key}/players;"
        "show_hd_images=1;images_width=96;images_height=96;"
        "out=ranks;ranks=season,last7days,projected_week;ranks_by_position=season"
    )


def discover_league_key_from_html(html: str, league_id: str) -> str | None:
    match = re.search(rf"\b(\d+\.l\.{re.escape(str(league_id))})\b", html)
    if match:
        return match.group(1)
    return None


class PlaywrightYahooSession:
    def __init__(self, config: YahooBrowserConfig, progress_callback=None, require_authenticated: bool = True) -> None:
        self.config = config
        self.progress_callback = progress_callback
        self.require_authenticated = require_authenticated
        self._playwright = None
        self._context = None
        self._page = None

    def __enter__(self):
        _report_progress(self.progress_callback, "Starting Playwright...")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise DataValidationError(
                "Playwright is required for browser-session Yahoo fetching. Install project dependencies and Playwright browsers first."
            ) from exc

        self._playwright = sync_playwright().start()
        browser_type = getattr(self._playwright, self.config.browser_family, None)
        if browser_type is None:
            raise DataValidationError(f"Unsupported Playwright browser family: {self.config.browser_family}")

        _report_progress(self.progress_callback, "Launching dedicated Yahoo browser profile...")
        launch_args = []
        if self.config.profile_directory:
            launch_args.append(f"--profile-directory={self.config.profile_directory}")
        try:
            self._context = browser_type.launch_persistent_context(
                user_data_dir=str(Path(self.config.user_data_dir).expanduser()),
                channel=self.config.browser_channel,
                headless=self.config.headless,
                args=launch_args,
            )
        except Exception as exc:
            if "ProcessSingleton" in str(exc) or "SingletonLock" in str(exc):
                raise YahooSessionError(_profile_in_use_message(self.config)) from exc
            raise
        self._context.set_default_timeout(self.config.startup_timeout_ms)
        self._page = self._context.new_page()
        _report_progress(self.progress_callback, "Opening Yahoo league page...")
        home_response = self._page.goto(build_league_home_url(self.config.league_id), wait_until="domcontentloaded")
        if home_response is None:
            raise YahooSessionError(_recovery_message("league home", self.config))
        if self.require_authenticated:
            self._ensure_authenticated()
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._context is not None:
            self._context.close()
        if self._playwright is not None:
            self._playwright.stop()

    def discover_league_key(self, league_id: str) -> str:
        response = self._page.goto(build_league_home_url(league_id), wait_until="domcontentloaded")
        if response is None or response.status >= 400:
            raise YahooSessionError(_recovery_message("league home", self.config))
        self._ensure_authenticated()
        html = self._page.content()
        league_key = discover_league_key_from_html(html, league_id)
        if not league_key:
            raise YahooSessionError(
                f"Could not discover Yahoo league key for league {league_id} using browser profile {self.config.user_data_dir}. "
                "Please confirm you are logged into Yahoo in this browser/profile and retry, or provide league_key explicitly."
            )
        return league_key

    def open_login_ready_page(self) -> None:
        self._page.goto(build_league_home_url(self.config.league_id), wait_until="domcontentloaded")
        self._page.bring_to_front()

    def fetch_text(self, url: str, *, headers: dict[str, str] | None = None) -> str:
        result = self._fetch(url, headers=headers)
        if result.status >= 400:
            raise YahooSessionError(_recovery_message(url, self.config, status=result.status))
        return result.body

    def fetch_json_text(self, url: str, headers: dict[str, str], *, verify_ssl: bool = True) -> str:
        del verify_ssl
        return self.fetch_text(url, headers=headers)

    def _fetch(self, url: str, *, headers: dict[str, str] | None = None) -> FetchResult:
        response = self._context.request.get(url, headers=headers or {})
        body = response.text()
        status = response.status
        response_url = response.url
        if status in {401, 403} or _looks_like_login_page(body, url=response_url):
            raise YahooSessionError(_recovery_message(url, self.config, status=status))
        return FetchResult(status=status, body=body)

    def _ensure_authenticated(self) -> None:
        if not _looks_like_login_page(self._page.content(), url=self._page.url):
            return
        raise YahooSessionError(_recovery_message("Yahoo login", self.config))


def _nested_dict(value) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _optional_text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _recovery_message(step: str, config: YahooBrowserConfig, *, status: int | None = None) -> str:
    status_text = f" (HTTP {status})" if status is not None else ""
    return (
        f"Yahoo browser-session fetch failed during {step}{status_text} using dedicated browser profile {config.user_data_dir}"
        f"{f' [{config.profile_directory}]' if config.profile_directory else ''}. "
        "Please run the Yahoo profile bootstrap/login step for this dedicated profile and retry."
    )


def _profile_in_use_message(config: YahooBrowserConfig) -> str:
    return (
        f"The dedicated Yahoo browser profile is already in use: {config.user_data_dir}. "
        "Close any Chrome windows using the optimizer's Yahoo profile, then retry. "
        "If no such window is visible, quit Chrome completely once and try again."
    )


def _looks_like_login_page(body: str, *, url: str | None = None) -> bool:
    lowered_url = (url or "").lower()
    if "login.yahoo.com" in lowered_url or "challenge.yahoo.com" in lowered_url:
        return True
    lowered = body.lower()
    return any(
        marker in lowered
        for marker in (
            "login.yahoo.com",
            "challenge.yahoo.com",
            "yahoo - login",
            'name="username"',
            'name="passwd"',
            "yid=\"login",
        )
    )


def _write_tsv(path: str, rows: list[list[str]]) -> None:
    output_path = Path(path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerows(rows)


def _report_progress(progress_callback, message: str) -> None:
    if progress_callback is not None:
        progress_callback(message)


def _build_session(session_factory, config: YahooBrowserConfig, progress_callback, require_authenticated: bool):
    try:
        return session_factory(
            config,
            progress_callback=progress_callback,
            require_authenticated=require_authenticated,
        )
    except TypeError:
        return session_factory(config)


def _launch_detached_browser_for_login(config: YahooBrowserConfig) -> None:
    executable = _browser_executable_path(config)
    if executable is None:
        raise YahooSessionError(
            "Could not locate a supported Chromium browser executable for Yahoo bootstrap. "
            "Please install Google Chrome or set browser.channel to a supported Chromium variant."
        )

    command = [
        str(executable),
        f"--user-data-dir={Path(config.user_data_dir).expanduser()}",
    ]
    if config.profile_directory:
        command.append(f"--profile-directory={config.profile_directory}")
    command.append(build_league_home_url(config.league_id))
    subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _browser_executable_path(config: YahooBrowserConfig) -> Path | None:
    channel = (config.browser_channel or "chrome").strip().lower()
    candidates: list[Path] = []
    if sys.platform == "darwin":
        if channel == "chrome":
            candidates.append(Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))
        elif channel == "chromium":
            candidates.append(Path("/Applications/Chromium.app/Contents/MacOS/Chromium"))
        elif channel == "chrome-beta":
            candidates.append(Path("/Applications/Google Chrome Beta.app/Contents/MacOS/Google Chrome Beta"))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None
