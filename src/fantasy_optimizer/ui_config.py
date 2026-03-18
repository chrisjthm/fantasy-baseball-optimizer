from __future__ import annotations

from pathlib import Path

import yaml

from fantasy_optimizer.load_data import DataValidationError


def load_yaml_mapping(path: str | Path) -> dict:
    file_path = Path(path)
    if not file_path.exists():
        return {}
    with file_path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise DataValidationError(f"Expected a mapping in {path}.")
    return data


def save_yaml_mapping(path: str | Path, data: dict) -> None:
    if not isinstance(data, dict):
        raise DataValidationError("Expected a mapping to save as YAML.")
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with file_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)


def load_text_file(path: str | Path) -> str:
    file_path = Path(path)
    if not file_path.exists():
        return ""
    return file_path.read_text(encoding="utf-8")


def save_text_file(path: str | Path, value: str) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(value, encoding="utf-8")
