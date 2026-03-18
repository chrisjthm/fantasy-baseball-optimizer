import json
from pathlib import Path

from fantasy_optimizer.desktop_runtime import (
    DEFAULT_STREAMLIT_PORT,
    _bundled_playwright_node_path,
    _configure_playwright_environment,
    build_desktop_paths,
    build_server_command,
    clear_pid_metadata,
    install_playwright_chromium,
    read_pid_metadata,
    seed_runtime_files,
    stop_managed_instance,
    streamlit_health_url,
    streamlit_url,
    write_pid_metadata,
)


def test_build_desktop_paths_uses_application_support_root(tmp_path):
    paths = build_desktop_paths(tmp_path)

    assert paths.runtime_root == tmp_path
    assert paths.browsers_dir == tmp_path / "playwright-browsers"
    assert paths.browser_config_path == tmp_path / "config" / "yahoo_browser.yaml"
    assert paths.lineup_config_path == tmp_path / "config" / "current_lineup.yaml"
    assert paths.objective_config_path == tmp_path / "config" / "objective.yaml"


def test_seed_runtime_files_copies_templates_and_rewrites_browser_profile(tmp_path):
    paths = build_desktop_paths(tmp_path)

    seed_runtime_files(paths)

    browser_config = paths.browser_config_path.read_text(encoding="utf-8")
    lineup_config = paths.lineup_config_path.read_text(encoding="utf-8")
    objective_config = paths.objective_config_path.read_text(encoding="utf-8")
    league_settings = paths.league_settings_path.read_text(encoding="utf-8")

    assert "yahoo-chrome-profile" in browser_config
    assert "current_lineup.yaml" in browser_config
    assert "Iván Herrera" in lineup_config
    assert "raw_gain" in objective_config
    assert "Roster Positions" in league_settings


def test_pid_metadata_round_trip(tmp_path):
    paths = build_desktop_paths(tmp_path)
    paths.runtime_root.mkdir(parents=True, exist_ok=True)

    write_pid_metadata(paths, pid=12345, port=8765)
    metadata = read_pid_metadata(paths)

    assert metadata == {"pid": 12345, "port": 8765, "url": "http://127.0.0.1:8765"}

    clear_pid_metadata(paths)
    assert read_pid_metadata(paths) is None


def test_stop_managed_instance_terminates_pid_and_clears_metadata(tmp_path, monkeypatch):
    paths = build_desktop_paths(tmp_path)
    paths.runtime_root.mkdir(parents=True, exist_ok=True)
    write_pid_metadata(paths, pid=4321, port=8765)
    calls = []

    monkeypatch.setattr("fantasy_optimizer.desktop_runtime.terminate_managed_process", lambda pid: calls.append(pid))

    stop_managed_instance(paths)

    assert calls == [4321]
    assert read_pid_metadata(paths) is None


def test_server_command_uses_desktop_entrypoint_in_dev(tmp_path):
    paths = build_desktop_paths(tmp_path)

    command = build_server_command(paths, port=DEFAULT_STREAMLIT_PORT)

    assert command[0]
    assert command[1].endswith("desktop_app.py")
    assert "--desktop-server" in command
    assert str(DEFAULT_STREAMLIT_PORT) in command


def test_streamlit_urls_are_stable():
    assert streamlit_url(8503) == "http://127.0.0.1:8503"
    assert streamlit_health_url(8503) == "http://127.0.0.1:8503/_stcore/health"


def test_install_playwright_chromium_treats_system_exit_zero_as_success(tmp_path, monkeypatch):
    paths = build_desktop_paths(tmp_path)
    paths.browsers_dir.mkdir(parents=True, exist_ok=True)
    (paths.browsers_dir / "chromium-1234").mkdir()

    class FakeCompletedProcess:
        returncode = 0
        stdout = "installed"
        stderr = ""

    monkeypatch.setattr("fantasy_optimizer.desktop_runtime._bundled_playwright_node_path", lambda: Path("/tmp/node"))
    monkeypatch.setattr("fantasy_optimizer.desktop_runtime._bundled_playwright_cli_path", lambda: Path("/tmp/cli.js"))
    monkeypatch.setattr("fantasy_optimizer.desktop_runtime.subprocess.run", lambda *args, **kwargs: FakeCompletedProcess())

    install_playwright_chromium(paths, tmp_path / "playwright-install.log")
    assert (tmp_path / "playwright-install.log").exists()


def test_configure_playwright_environment_sets_override_when_node_is_found(monkeypatch):
    paths = build_desktop_paths("/tmp/fbb-runtime")
    monkeypatch.setattr("fantasy_optimizer.desktop_runtime._bundled_playwright_node_path", lambda: Path("/tmp/fake-node"))
    env = {}

    _configure_playwright_environment(paths, env)

    assert env["PLAYWRIGHT_NODEJS_PATH"] == "/tmp/fake-node"
    assert env["PLAYWRIGHT_BROWSERS_PATH"] == "/tmp/fbb-runtime/playwright-browsers"


def test_bundled_playwright_node_path_prefers_source_root_candidate(tmp_path, monkeypatch):
    node_path = tmp_path / "playwright" / "driver" / "node"
    node_path.parent.mkdir(parents=True, exist_ok=True)
    node_path.write_text("", encoding="utf-8")
    monkeypatch.setattr("fantasy_optimizer.desktop_runtime._source_root", lambda: tmp_path)

    detected = _bundled_playwright_node_path()

    assert detected == node_path
