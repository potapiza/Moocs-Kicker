"""Application configuration."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from moocs_cli import store


class AppConfig(BaseModel):
    """Application config."""

    model_config = ConfigDict(frozen=True)

    download_dir: Path = Field(default_factory=lambda: Path("downloads"))
    shell_user: str = "TA PO"
    theme: str = "default"
    license_manifest_url: str = ""


def load_config() -> AppConfig:
    """Load application config."""
    data = store.load_json(store.get_config_file())

    if not data:
        return AppConfig()

    return AppConfig.model_validate(data)


def save_config(config: AppConfig) -> None:
    """Save application config."""
    data: dict[str, Any] = config.model_dump(mode="json")
    store.save_json(store.get_config_file(), data)


def reset_config() -> None:
    """Reset application config."""
    store.delete_file(store.get_config_file())


def update_config(**changes: Any) -> AppConfig:
    """Update application config."""
    current = load_config()
    updated = current.model_copy(update=changes)
    save_config(updated)
    return updated
