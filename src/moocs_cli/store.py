"""Application storage paths and JSON helpers."""

import json
from pathlib import Path
from typing import Any

from platformdirs import PlatformDirs

APP_NAME = "moocs-cli"

_dirs = PlatformDirs(APP_NAME)


def get_data_dir() -> Path:
    """Return application data directory."""
    return Path(_dirs.user_data_dir)


def ensure_data_dir() -> Path:
    """Create application data directory if needed."""
    data_dir = get_data_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_config_file() -> Path:
    """Return config file path."""
    return ensure_data_dir() / "config.json"


def get_license_file() -> Path:
    """Return license file path."""
    return ensure_data_dir() / "license.json"


def get_session_file() -> Path:
    """Return session file path."""
    return ensure_data_dir() / "session.json"


def get_google_session_file() -> Path:
    """Return the Google-only session file path."""
    return ensure_data_dir() / "google" / "session.json"


def get_google_browser_profile_dir() -> Path:
    """Return the moocs-cli-only Google browser profile directory."""
    return ensure_data_dir() / "google" / "browser-profile"


def load_json(path: Path) -> dict[str, Any]:
    """Load JSON data from a file.

    If the file does not exist, return an empty dict.
    """
    if not path.exists():
        return {}

    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError("JSON file must contain an object.")

    return data


def save_json(path: Path, data: dict[str, Any]) -> None:
    """Save JSON data to a file."""
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
        file.write("\n")


def delete_file(path: Path) -> None:
    """Delete a file if it exists."""
    if path.exists():
        path.unlink()
