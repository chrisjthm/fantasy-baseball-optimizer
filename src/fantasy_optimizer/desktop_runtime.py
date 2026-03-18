from __future__ import annotations

import atexit
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path

import yaml
from streamlit import config as streamlit_config
from streamlit.web import bootstrap


APP_NAME = "Fantasy Baseball Optimizer"
DEFAULT_STREAMLIT_PORT = 8503


@dataclass(frozen=True)
class DesktopPaths:
    runtime_root: Path
    config_dir: Path
    output_dir: Path
    logs_dir: Path
    profiles_dir: Path
    browsers_dir: Path
    pid_file: Path
    bootstrap_marker: Path
    browser_config_path: Path
    lineup_config_path: Path
    objective_config_path: Path
    league_settings_path: Path
    hitter_projections_path: Path
    pitcher_projections_path: Path
    app_script_path: Path
    launcher_script_path: Path


def build_desktop_paths(runtime_root: str | Path | None = None) -> DesktopPaths:
    root = Path(runtime_root).expanduser() if runtime_root else _default_runtime_root()
    source_root = _source_root()
    return DesktopPaths(
        runtime_root=root,
        config_dir=root / "config",
        output_dir=root / "output",
        logs_dir=root / "logs",
        profiles_dir=root / "profiles",
        browsers_dir=root / "playwright-browsers",
        pid_file=root / "optimizer.pid.json",
        bootstrap_marker=root / ".playwright-bootstrap-complete",
        browser_config_path=root / "config" / "yahoo_browser.yaml",
        lineup_config_path=root / "config" / "current_lineup.yaml",
        objective_config_path=root / "config" / "objective.yaml",
        league_settings_path=root / "league_settings.tsv",
        hitter_projections_path=root / "hitter_projections_thebatx.tsv",
        pitcher_projections_path=root / "pitcher_projections_atc.tsv",
        app_script_path=source_root / "app.py",
        launcher_script_path=source_root / "desktop_app.py",
    )


def ensure_runtime_layout(paths: DesktopPaths) -> None:
    for directory in (paths.runtime_root, paths.config_dir, paths.output_dir, paths.logs_dir, paths.profiles_dir, paths.browsers_dir):
        directory.mkdir(parents=True, exist_ok=True)


def seed_runtime_files(paths: DesktopPaths) -> None:
    ensure_runtime_layout(paths)
    source_root = _source_root()
    _copy_if_missing(source_root / "config" / "current_lineup.yaml", paths.lineup_config_path)
    _copy_if_missing(source_root / "config" / "objective.yaml", paths.objective_config_path)
    _copy_if_missing(source_root / "league_settings.tsv", paths.league_settings_path)

    if not paths.browser_config_path.exists():
        config = yaml.safe_load((source_root / "config" / "yahoo_browser.yaml").read_text(encoding="utf-8")) or {}
        browser = config.setdefault("browser", {})
        paths_config = config.setdefault("paths", {})
        browser["user_data_dir"] = str(paths.profiles_dir / "yahoo-chrome-profile")
        paths_config["eligibility_output"] = "yahoo_position_eligibility.tsv"
        paths_config["taken_batters_output"] = "all_taken_batters.tsv"
        paths_config["taken_pitchers_output"] = "all_taken_pitchers.tsv"
        paths_config["lineup_output"] = "config/current_lineup.yaml"
        paths_config["league_settings"] = "league_settings.tsv"
        paths_config["objective"] = "config/objective.yaml"
        paths_config["hitters"] = "hitter_projections_thebatx.tsv"
        paths_config["pitchers"] = "pitcher_projections_atc.tsv"
        paths_config.pop("aliases", None)
        paths.browser_config_path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")


def playwright_chromium_installed(paths: DesktopPaths | None = None) -> bool:
    if paths is None:
        return False
    return any(paths.browsers_dir.glob("chromium-*"))


def install_playwright_chromium(paths: DesktopPaths, log_path: str | Path | None = None) -> None:
    cli_path = _bundled_playwright_cli_path()
    node_path = _bundled_playwright_node_path()
    if cli_path is None or node_path is None:
        raise RuntimeError("Could not locate the bundled Playwright CLI assets inside the app.")

    env = os.environ.copy()
    _configure_playwright_environment(paths, env)
    command = [str(node_path), str(cli_path), "install", "chromium"]
    completed = subprocess.run(command, capture_output=True, text=True, env=env)

    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text(
            "\n".join(
                [
                    f"command: {' '.join(command)}",
                    f"returncode: {completed.returncode}",
                    "",
                    "[stdout]",
                    completed.stdout,
                    "",
                    "[stderr]",
                    completed.stderr,
                ]
            ),
            encoding="utf-8",
        )

    if completed.returncode != 0:
        raise RuntimeError(f"Playwright Chromium install failed with exit code {completed.returncode}.")
    if not playwright_chromium_installed(paths):
        raise RuntimeError("Playwright Chromium install completed but no browser bundle was found in the runtime directory.")


def mark_bootstrap_complete(paths: DesktopPaths) -> None:
    paths.bootstrap_marker.write_text("chromium-installed\n", encoding="utf-8")


def streamlit_url(port: int = DEFAULT_STREAMLIT_PORT) -> str:
    return f"http://127.0.0.1:{port}"


def streamlit_health_url(port: int = DEFAULT_STREAMLIT_PORT) -> str:
    return f"{streamlit_url(port)}/_stcore/health"


def is_streamlit_healthy(port: int = DEFAULT_STREAMLIT_PORT, timeout_s: float = 1.0) -> bool:
    request = urllib.request.Request(streamlit_health_url(port), headers={"Accept": "text/plain"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError):
        return False


def wait_for_streamlit(port: int = DEFAULT_STREAMLIT_PORT, timeout_s: float = 30.0, interval_s: float = 0.5) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if is_streamlit_healthy(port):
            return True
        time.sleep(interval_s)
    return False


def open_browser(url: str) -> None:
    webbrowser.open(url)


def read_pid_metadata(paths: DesktopPaths) -> dict[str, object] | None:
    if not paths.pid_file.exists():
        return None
    return json.loads(paths.pid_file.read_text(encoding="utf-8"))


def write_pid_metadata(paths: DesktopPaths, *, pid: int, port: int) -> None:
    payload = {"pid": pid, "port": port, "url": streamlit_url(port)}
    paths.pid_file.write_text(json.dumps(payload), encoding="utf-8")


def clear_pid_metadata(paths: DesktopPaths) -> None:
    if paths.pid_file.exists():
        paths.pid_file.unlink()


def is_pid_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def terminate_managed_process(pid: int, *, timeout_s: float = 5.0) -> None:
    if not is_pid_running(pid):
        return
    os.kill(pid, signal.SIGTERM)
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if not is_pid_running(pid):
            return
        time.sleep(0.2)
    os.kill(pid, signal.SIGKILL)


def stop_managed_instance(paths: DesktopPaths) -> None:
    metadata = read_pid_metadata(paths)
    if not metadata:
        return
    pid = int(metadata.get("pid", 0))
    if pid:
        terminate_managed_process(pid)
    clear_pid_metadata(paths)


def cleanup_stale_instance(paths: DesktopPaths) -> None:
    metadata = read_pid_metadata(paths)
    if not metadata:
        return
    pid = int(metadata.get("pid", 0))
    port = int(metadata.get("port", DEFAULT_STREAMLIT_PORT))
    if is_streamlit_healthy(port):
        return
    if pid and is_pid_running(pid):
        terminate_managed_process(pid)
    clear_pid_metadata(paths)


def build_server_command(paths: DesktopPaths, *, port: int) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--desktop-server", "--runtime-root", str(paths.runtime_root), "--port", str(port)]
    return [
        sys.executable,
        str(paths.launcher_script_path),
        "--desktop-server",
        "--runtime-root",
        str(paths.runtime_root),
        "--port",
        str(port),
    ]


def start_managed_server(paths: DesktopPaths, *, port: int = DEFAULT_STREAMLIT_PORT) -> subprocess.Popen:
    log_path = paths.logs_dir / "streamlit.log"
    log_handle = log_path.open("a", encoding="utf-8")
    env = os.environ.copy()
    _configure_playwright_environment(paths, env)
    if not getattr(sys, "frozen", False):
        source_path = str(_source_root() / "src")
        env["PYTHONPATH"] = source_path if not env.get("PYTHONPATH") else f"{source_path}{os.pathsep}{env['PYTHONPATH']}"
    command = build_server_command(paths, port=port)
    process = subprocess.Popen(
        command,
        cwd=str(paths.runtime_root),
        env=env,
        stdout=log_handle,
        stderr=log_handle,
        start_new_session=True,
    )
    atexit.register(log_handle.close)
    return process


def serve_streamlit_app(paths: DesktopPaths, *, port: int = DEFAULT_STREAMLIT_PORT) -> None:
    os.chdir(paths.runtime_root)
    streamlit_config.set_option("global.developmentMode", False)
    streamlit_config.set_option("server.port", port)
    streamlit_config.set_option("browser.serverPort", port)
    streamlit_config.set_option("server.address", "127.0.0.1")
    streamlit_config.set_option("browser.serverAddress", "127.0.0.1")
    streamlit_config.set_option("server.headless", True)
    streamlit_config.set_option("browser.gatherUsageStats", False)
    flag_options = {
        "server.port": port,
        "server.address": "127.0.0.1",
        "server.headless": True,
        "browser.serverPort": port,
        "browser.serverAddress": "127.0.0.1",
        "browser.gatherUsageStats": False,
    }
    bootstrap.run(str(paths.app_script_path), False, [], flag_options)


def _default_runtime_root() -> Path:
    return Path.home() / "Library" / "Application Support" / APP_NAME


def _source_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[2]


def _configure_playwright_environment(paths: DesktopPaths | None = None, env: dict[str, str] | None = None) -> None:
    target = env if env is not None else os.environ
    if target.get("PLAYWRIGHT_NODEJS_PATH"):
        if paths is not None:
            target.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(paths.browsers_dir))
        return
    bundled_node = _bundled_playwright_node_path()
    if bundled_node:
        target["PLAYWRIGHT_NODEJS_PATH"] = str(bundled_node)
    if paths is not None:
        target["PLAYWRIGHT_BROWSERS_PATH"] = str(paths.browsers_dir)


def _bundled_playwright_node_path() -> Path | None:
    candidates: list[Path] = []
    source_root = _source_root()
    candidates.append(source_root / "playwright" / "driver" / "node")

    executable_path = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        contents_dir = executable_path.parents[1]
        candidates.append(contents_dir / "Frameworks" / "playwright" / "driver" / "node")
        candidates.append(contents_dir / "Resources" / "playwright" / "driver" / "node")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _bundled_playwright_cli_path() -> Path | None:
    candidates: list[Path] = []
    source_root = _source_root()
    candidates.append(source_root / "playwright" / "driver" / "package" / "cli.js")

    executable_path = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        contents_dir = executable_path.parents[1]
        candidates.append(contents_dir / "Frameworks" / "playwright" / "driver" / "package" / "cli.js")
        candidates.append(contents_dir / "Resources" / "playwright" / "driver" / "package" / "cli.js")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _copy_if_missing(source: Path, destination: Path) -> None:
    if destination.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
