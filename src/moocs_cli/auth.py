"""Authentication and cookie storage."""

from dataclasses import dataclass
from datetime import UTC, datetime
from http.cookiejar import Cookie, CookieJar

import httpx
from bs4 import BeautifulSoup

from moocs_cli import store
from moocs_cli.errors import GoogleSessionError
from moocs_cli.google_auth import save_google_cookie_jar
from moocs_cli.google_saml import (
    GoogleSamlAuthenticationError,
    authenticate_google_saml,
)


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


def save_cookies(cookies: dict[str, str] | CookieJar) -> None:
    """Save cookies in the canonical domain/path-aware record format."""
    if isinstance(cookies, CookieJar):
        cookie_records = [
            {
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain,
                "path": cookie.path,
            }
            for cookie in cookies
            if isinstance(cookie.value, str)
        ]
    else:
        cookie_records = [
            {
                "name": name,
                "value": value,
                "domain": "moocs.iniad.org",
                "path": "/",
            }
            for name, value in cookies.items()
        ]

    data = {
        "cookies": cookie_records,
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
    """Load cookies as a name/value mapping for backwards compatibility."""
    return {record["name"]: record["value"] for record in load_cookie_records()}


def load_cookie_records() -> list[dict[str, str]]:
    """Load canonical records, accepting legacy mappings and raw headers."""
    data = store.load_json(store.get_session_file())
    cookies = data.get("cookies")

    records: list[dict[str, str]] = []

    if isinstance(cookies, list):
        for item in cookies:
            if not isinstance(item, dict):
                continue

            name = item.get("name")
            value = item.get("value")
            domain = item.get("domain")
            path = item.get("path", "/")

            if not all(isinstance(value, str) for value in [name, value, domain, path]):
                continue

            if not name or not domain or not path:
                continue

            records.append(
                {
                    "name": name,
                    "value": value,
                    "domain": domain,
                    "path": path,
                }
            )

        return records

    if isinstance(cookies, dict):
        return [
            {
                "name": str(name),
                "value": str(value),
                "domain": "moocs.iniad.org",
                "path": "/",
            }
            for name, value in cookies.items()
            if str(name)
        ]

    cookie_header = data.get("cookie_header")

    if isinstance(cookie_header, str):
        return [
            {
                "name": name,
                "value": value,
                "domain": "moocs.iniad.org",
                "path": "/",
            }
            for name, value in parse_cookie_header(cookie_header).items()
        ]

    return records


def load_moocs_cookies() -> httpx.Cookies:
    """Build a MOOCs-only domain-scoped HTTPX cookie jar."""
    cookies = httpx.Cookies()

    for record in load_cookie_records():
        cookies.set(
            record["name"],
            record["value"],
            domain=record["domain"],
            path=record["path"],
        )

    return cookies


def load_httpx_cookies() -> httpx.Cookies:
    """Return MOOCs cookies under the legacy helper name."""
    return load_moocs_cookies()


def clear_auth() -> None:
    """Clear saved authentication data."""
    store.delete_file(store.get_session_file())


def get_auth_status() -> AuthStatus:
    """Return auth status without exposing cookie values."""
    data = store.load_json(store.get_session_file())
    cookies = load_cookie_records()
    saved_at = data.get("saved_at")

    if cookies:
        return AuthStatus(
            configured=True,
            message=f"Cookieは設定済みです。保存済みCookie数: {len(cookies)}",
            saved_at=str(saved_at) if saved_at else None,
        )

    return AuthStatus(
        configured=False,
        message="Cookieは未設定です。",
    )


def has_cookies() -> bool:
    """Return True if cookies are configured."""
    return bool(load_cookie_records())


MOOCS_BASE_URL = "https://moocs.iniad.org"


class AuthError(RuntimeError):
    """Authentication error."""


def login_with_password(
    username: str,
    password: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> AuthStatus:
    """Login to MOOCs with INIAD ID/password.

    Password is never saved.
    """
    with httpx.Client(
        base_url=MOOCS_BASE_URL,
        follow_redirects=True,
        timeout=20.0,
        headers={
            "User-Agent": "Mozilla/5.0 moocs-cli/0.1.0",
        },
        transport=transport,
    ) as client:
        response = client.get("/auth/iniad")
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        form = soup.select_one("form.form-signin")

        if form is None:
            raise AuthError("ログインフォームが見つかりませんでした。")

        action = form.get("action")

        if not isinstance(action, str) or not action:
            raise AuthError("ログインフォームの送信先が見つかりませんでした。")

        login_response = client.post(
            action,
            data={
                "username": username,
                "password": password,
            },
        )
        login_response.raise_for_status()

        account_response = client.get("/account")
        account_response.raise_for_status()

        account_html = account_response.text.lower()

        if (
            "form-signin" in account_html
            or "/auth/iniad" in account_html
            or "signin" in account_html
        ):
            raise AuthError("ログインに失敗しました。MOOCs側で未ログイン扱いです。")

        if account_response.url.path != "/account":
            raise AuthError("ログインに失敗しました。IDまたはパスワードを確認してください。")

        courses_response = client.get("/courses/2026")
        courses_response.raise_for_status()

        moocs_cookies = [
            cookie
            for cookie in client.cookies.jar
            if _cookie_applies_to_host(cookie.domain, "moocs.iniad.org")
        ]

        if not moocs_cookies:
            raise AuthError("ログインCookieを取得できませんでした。")

        try:
            authenticate_google_saml(client, username, password)
            save_google_cookie_jar(
                client.cookies.jar,
                validation_status="valid",
            )
        except (GoogleSamlAuthenticationError, GoogleSessionError) as error:
            raise AuthError(str(error)) from error

        save_cookies(_cookie_jar_from_records(moocs_cookies))

        return AuthStatus(
            configured=True,
            message="MOOCsとGoogle SAMLのログインに成功しました。",
        )


def save_cookie_header(cookie_header: str) -> None:
    """Parse and save a raw header in the canonical record format."""
    save_cookies(parse_cookie_header(cookie_header))


def load_cookie_header() -> str | None:
    """Return a Cookie header assembled from any supported saved format."""
    records = load_cookie_records()

    if not records:
        return None

    return "; ".join(f"{record['name']}={record['value']}" for record in records)


def _cookie_applies_to_host(domain: str, host: str) -> bool:
    """Return whether a cookie domain applies to a host."""
    normalized_domain = domain.lstrip(".").lower()
    normalized_host = host.lower()
    return normalized_host == normalized_domain or normalized_host.endswith(
        f".{normalized_domain}"
    )


def _cookie_jar_from_records(cookies: list[Cookie]) -> CookieJar:
    """Copy selected Cookie objects into a CookieJar."""
    jar = CookieJar()

    for cookie in cookies:
        jar.set_cookie(cookie)

    return jar
