from __future__ import annotations

import argparse
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
import sys

SOURCE_PATH = Path(__file__).resolve().parent / "src"
if SOURCE_PATH.exists():
    sys.path.insert(0, str(SOURCE_PATH))

from fantasy_optimizer.desktop_runtime import (
    DEFAULT_STREAMLIT_PORT,
    build_desktop_paths,
    clear_pid_metadata,
    cleanup_stale_instance,
    install_playwright_chromium,
    is_streamlit_healthy,
    mark_bootstrap_complete,
    open_browser,
    playwright_chromium_installed,
    read_pid_metadata,
    seed_runtime_files,
    serve_streamlit_app,
    stop_managed_instance,
    start_managed_server,
    streamlit_url,
    terminate_managed_process,
    wait_for_streamlit,
    write_pid_metadata,
)


class DesktopLauncher:
    def __init__(self, runtime_root: str | None = None, port: int = DEFAULT_STREAMLIT_PORT) -> None:
        self.paths = build_desktop_paths(runtime_root)
        self.port = port
        self.process = None
        self.started_process = False
        self.url = streamlit_url(port)

        self.root = tk.Tk()
        self.root.title("Fantasy Baseball Optimizer")
        self.root.geometry("460x190")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        container = ttk.Frame(self.root, padding=18)
        container.pack(fill="both", expand=True)

        self.status_var = tk.StringVar(value="Preparing local app runtime...")
        title = ttk.Label(container, text="Fantasy Baseball Optimizer", font=("Helvetica", 17, "bold"))
        title.pack(anchor="w")
        self.status_label = ttk.Label(container, textvariable=self.status_var, wraplength=410, justify="left")
        self.status_label.pack(anchor="w", pady=(10, 12))

        button_row = ttk.Frame(container)
        button_row.pack(fill="x", pady=(6, 0))
        self.open_button = ttk.Button(button_row, text="Open In Browser", command=self._open_browser, state="disabled")
        self.open_button.pack(side="left")
        self.quit_button = ttk.Button(button_row, text="Quit", command=self._on_close)
        self.quit_button.pack(side="right")

        self.root.after(50, self._startup)

    def run(self) -> None:
        self.root.mainloop()

    def _startup(self) -> None:
        try:
            seed_runtime_files(self.paths)
            cleanup_stale_instance(self.paths)
            if not playwright_chromium_installed(self.paths):
                self._bootstrap_playwright()

            metadata = read_pid_metadata(self.paths)
            if metadata and is_streamlit_healthy(int(metadata.get("port", self.port))):
                self.url = str(metadata.get("url", self.url))
                self.status_var.set("App is already running. Opening the existing browser session.")
                self.open_button.config(state="normal")
                self._open_browser()
                return

            self.status_var.set("Starting local optimizer UI...")
            self.process = start_managed_server(self.paths, port=self.port)
            self.started_process = True
            if not wait_for_streamlit(self.port, timeout_s=45.0):
                raise RuntimeError("Timed out waiting for the local optimizer UI to start.")
            write_pid_metadata(self.paths, pid=self.process.pid, port=self.port)
            self.status_var.set("App is running locally. Opening the browser now.")
            self.open_button.config(state="normal")
            self._open_browser()
        except Exception as exc:
            if self.started_process and self.process is not None:
                terminate_managed_process(self.process.pid)
                clear_pid_metadata(self.paths)
            self.status_var.set("Desktop launch failed.")
            messagebox.showerror("Fantasy Baseball Optimizer", str(exc))

    def _bootstrap_playwright(self) -> None:
        install_requested = messagebox.askyesno(
            "Fantasy Baseball Optimizer",
            "This app needs Playwright Chromium the first time it runs.\n\nInstall it now?",
        )
        if not install_requested:
            raise RuntimeError("Playwright Chromium install was cancelled.")
        self.status_var.set("Installing Playwright Chromium for first-run setup...")
        self.root.update_idletasks()
        install_playwright_chromium(self.paths, self.paths.logs_dir / "playwright-install.log")
        if not playwright_chromium_installed(self.paths):
            raise RuntimeError("Playwright Chromium install did not complete successfully.")
        mark_bootstrap_complete(self.paths)

    def _open_browser(self) -> None:
        open_browser(self.url)

    def _on_close(self) -> None:
        stop_managed_instance(self.paths)
        self.root.destroy()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fantasy Baseball Optimizer macOS desktop launcher.")
    parser.add_argument("--desktop-server", action="store_true", help="Internal mode used by the desktop launcher to run the local Streamlit server.")
    parser.add_argument("--bootstrap-yahoo-login", action="store_true", help="Internal mode used by the app to open the dedicated Yahoo login browser.")
    parser.add_argument("--config", default=None, help="Optional Yahoo browser config path for internal bootstrap helpers.")
    parser.add_argument("--runtime-root", default=None, help="Optional override for the desktop runtime root.")
    parser.add_argument("--port", type=int, default=DEFAULT_STREAMLIT_PORT, help="Local port for the managed Streamlit server.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = build_desktop_paths(args.runtime_root)
    if args.bootstrap_yahoo_login:
        from fantasy_optimizer.services import RefreshRequest, bootstrap_yahoo_login as run_bootstrap_yahoo_login

        run_bootstrap_yahoo_login(
            RefreshRequest(
                config_path=args.config,
                overrides={"wait_for_confirmation": True},
            )
        )
        return 0
    if args.desktop_server:
        seed_runtime_files(paths)
        serve_streamlit_app(paths, port=args.port)
        return 0

    launcher = DesktopLauncher(runtime_root=args.runtime_root, port=args.port)
    launcher.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
