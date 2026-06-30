"""Authentication and cookie storage."""

from dataclasses import dataclass
from datetime import UTC, datetime

from moocs_cli import store


@dataclass(frozen=True)
class AuthStatus:
    """Authentication status."""

    configured: bool
    message: str
    saved_at: str | None = None


def parse_cookie_header(cookie_header: str) -> dict[str, str]:
    """Parse a Cookie header string into a dictionary.

    Example:
        "session=abc; csrftoken=xyz"
        -> {"session": "abc", "csrftoken": "xyz"}
    """
    cookies: dict[str, str] = {}

    for part in cookie_header.split(";"):
        part = part.strip()

        if not part:
            continue

        if "=" not in part:
            continue

        name, value = part.split("=", 1)
        name = name.strip()
        value = value.strip()

        if name:
            cookies[name] = value

    return cookies


def save_cookies(cookies: dict[str, str]) -> None:
    """Save cookies without printing them."""
    data = {
        "cookies": cookies,
        "saved_at": datetime.now(UTC).isoformat(),
    }

    store.save_json(store.get_session_file(), data)


def import_cookie_header(cookie_header: str) -> AuthStatus:
    """Import cookies from a Cookie header string."""
    cookies = parse_cookie_header(cookie_header)

    if not cookies:
        return AuthStatus(
            configured=False,
            message="Cookieを読み取れませんでした。",
        )

    save_cookies(cookies)

    return AuthStatus(
        configured=True,
        message="Cookieを保存しました。",
    )


def load_cookies() -> dict[str, str]:
    """Load saved cookies."""
    data = store.load_json(store.get_session_file())
    cookies = data.get("cookies")

    if not isinstance(cookies, dict):
        return {}

    return {str(key): str(value) for key, value in cookies.items()}


def clear_auth() -> None:
    """Clear saved authentication data."""
    store.delete_file(store.get_session_file())


def get_auth_status() -> AuthStatus:
    """Return auth status without exposing cookie values."""
    data = store.load_json(store.get_session_file())

    cookies = data.get("cookies")
    saved_at = data.get("saved_at")

    if not isinstance(cookies, dict) or not cookies:
        return AuthStatus(
            configured=False,
            message="Cookieは未設定です。",
        )

    return AuthStatus(
        configured=True,
        message=f"Cookieは設定済みです。保存済みCookie数: {len(cookies)}",
        saved_at=str(saved_at) if saved_at else None,
    )


def has_cookies() -> bool:
    """Return True if cookies are configured."""
    return bool(load_cookies())