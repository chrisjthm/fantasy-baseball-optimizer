from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _configure_import_path() -> None:
    helper_path = Path(__file__).resolve()
    candidates = [
        helper_path.parent / "src",
        helper_path.parent / "Frameworks",
        helper_path.parent / "Resources",
    ]
    for candidate in candidates:
        if candidate.exists():
            sys.path.insert(0, str(candidate))


def main(argv: list[str] | None = None) -> int:
    _configure_import_path()

    from fantasy_optimizer.services import RefreshRequest, bootstrap_yahoo_login

    parser = argparse.ArgumentParser(description="Internal Yahoo login helper.")
    parser.add_argument("--config", default=None, help="Optional Yahoo browser config path.")
    args = parser.parse_args(argv)

    bootstrap_yahoo_login(
        RefreshRequest(
            config_path=args.config,
            overrides={"wait_for_confirmation": True},
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
