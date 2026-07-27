"""Utility functions."""

from pathlib import Path

INVALID_FILENAME_CHARS = '<>:"/\\|?*'


def safe_filename(name: str) -> str:
    """Return a filename safe for Windows/macOS/Linux."""
    cleaned = name

    for char in INVALID_FILENAME_CHARS:
        cleaned = cleaned.replace(char, "_")

    cleaned = cleaned.strip(" .")

    if not cleaned:
        return "untitled"

    return cleaned


def ensure_unique_path(path: Path) -> Path:
    """Return a unique path by adding a numeric suffix if needed."""
    if not path.exists():
        return path

    parent = path.parent
    stem = path.stem
    suffix = path.suffix

    index = 2
    while True:
        candidate = parent / f"{stem} ({index}){suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def slugify_for_path(value: str) -> str:
    """Return a safe directory name."""
    return safe_filename(value).replace(" ", "_")
