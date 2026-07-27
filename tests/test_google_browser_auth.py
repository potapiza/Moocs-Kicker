import json
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from moocs_cli import google_auth_workflow, store
from moocs_cli.api import GoogleSlidesClient
from moocs_cli.errors import (
    GoogleBrowserAuthenticationIncompleteError,
    GoogleBrowserClosedError,
    GoogleBrowserTimeoutError,
    GoogleSessionFormatError,
    GoogleSlidesAuthenticationRequiredError,
)
from moocs_cli.google_auth import GoogleAuthStatus
from moocs_cli.google_browser_auth import (
    BrowserAutomation,
    CookieSnapshotCallback,
    RawBrowserCookie,
    authenticate_google_with_browser,
)
from moocs_cli.main import app

EMBED_URL = "https://docs.google.com/presentation/d/e/2PACX-browser/embed"


@pytest.fixture(autouse=True)
def isolated_google_storage(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    session_file = tmp_path / "google" / "session.json"
    profile_dir = tmp_path / "google" / "browser-profile"
    monkeypatch.setattr(store, "get_google_session_file", lambda: session_file)
    monkeypatch.setattr(store, "get_google_browser_profile_dir", lambda: profile_dir)
    return session_file, profile_dir


class FakeBrowserAutomation(BrowserAutomation):
    def __init__(self, snapshots: list[list[RawBrowserCookie]]) -> None:
        self.snapshots = snapshots
        self.embed_url: str | None = None
        self.profile_dir: Path | None = None
        self.timeout_seconds: float | None = None

    def run(
        self,
        *,
        embed_url: str,
        profile_dir: Path,
        timeout_seconds: float,
        on_cookie_snapshot: CookieSnapshotCallback,
    ) -> list[RawBrowserCookie]:
        self.embed_url = embed_url
        self.profile_dir = profile_dir
        self.timeout_seconds = timeout_seconds

        for snapshot in self.snapshots:
            if on_cookie_snapshot(snapshot):
                return snapshot

        return self.snapshots[-1] if self.snapshots else []


def browser_cookie(
    *,
    domain: str = ".google.com",
    name: str = "browser_session",
    value: str = "browser_secret_value",
) -> RawBrowserCookie:
    return {
        "name": name,
        "value": value,
        "domain": domain,
        "path": "/",
        "expires": -1,
        "secure": True,
        "httpOnly": True,
    }


def test_success_uses_only_dedicated_profile_and_google_cookies(
    isolated_google_storage: tuple[Path, Path],
) -> None:
    session_file, profile_dir = isolated_google_storage
    automation = FakeBrowserAutomation(
        [
            [
                browser_cookie(),
                browser_cookie(
                    domain=".example.com",
                    name="other_session",
                    value="other_secret_value",
                ),
            ]
        ]
    )
    validated_domains: list[str] = []

    def successful_validation(url: str, records) -> None:
        assert url == EMBED_URL
        validated_domains.extend(record.domain for record in records)

    status = authenticate_google_with_browser(
        EMBED_URL,
        timeout_seconds=30,
        automation=automation,
        validator=successful_validation,
    )

    assert automation.profile_dir == profile_dir
    assert automation.embed_url == EMBED_URL
    assert validated_domains == [".google.com"]
    assert status.valid_cookie_count == 1
    assert session_file.is_file()

    saved = json.loads(session_file.read_text(encoding="utf-8"))
    assert saved["last_validation"]["status"] == "valid"
    assert isinstance(saved["last_validation"]["checked_at"], str)
    assert all(record["domain"].endswith("google.com") for record in saved["cookies"])


def test_url_resolver_is_used_when_embed_url_is_omitted() -> None:
    automation = FakeBrowserAutomation([[browser_cookie()]])

    authenticate_google_with_browser(
        automation=automation,
        validator=lambda _url, _records: None,
        resolver=lambda: EMBED_URL,
    )

    assert automation.embed_url == EMBED_URL


def test_401_does_not_save_or_replace_session(
    isolated_google_storage: tuple[Path, Path],
) -> None:
    session_file, _ = isolated_google_storage
    automation = FakeBrowserAutomation([[browser_cookie()]])

    def unauthorized_validation(_url: str, _records) -> None:
        raise GoogleSlidesAuthenticationRequiredError(
            "Google Slidesの認証が必要です。"
        )

    with pytest.raises(GoogleBrowserAuthenticationIncompleteError):
        authenticate_google_with_browser(
            EMBED_URL,
            automation=automation,
            validator=unauthorized_validation,
        )

    assert not session_file.exists()


def test_google_slides_client_rejects_non_google_cookie_jar() -> None:
    cookies = httpx.Cookies()
    cookies.set(
        "moocs_session",
        "moocs_secret_value",
        domain="moocs.iniad.org",
        path="/",
    )

    with pytest.raises(GoogleSessionFormatError, match="Google以外のCookie"):
        GoogleSlidesClient(google_cookies=cookies)


@pytest.mark.parametrize(
    "error",
    [
        GoogleBrowserClosedError("Google認証ブラウザが閉じられました。"),
        GoogleBrowserTimeoutError("Googleログインがタイムアウトしました。"),
    ],
)
def test_browser_failures_are_user_facing_without_traceback(
    monkeypatch,
    capsys,
    error: Exception,
) -> None:
    def fail_authentication(*_args, **_kwargs) -> GoogleAuthStatus:
        raise error

    monkeypatch.setattr(
        google_auth_workflow,
        "authenticate_google_with_browser",
        fail_authentication,
    )

    result = CliRunner().invoke(
        app,
        ["google-auth", "browser", "--embed-url", EMBED_URL],
    )

    assert result.exit_code == 0
    output = capsys.readouterr().out + result.stdout
    assert str(error) in output
    assert "Traceback" not in output


def test_success_output_does_not_contain_cookie_value(monkeypatch, capsys) -> None:
    def successful_authentication(*_args, **_kwargs) -> GoogleAuthStatus:
        return GoogleAuthStatus(
            configured=True,
            valid_cookie_count=1,
            nearest_expiry=None,
            last_validation="valid",
        )

    monkeypatch.setattr(
        google_auth_workflow,
        "authenticate_google_with_browser",
        successful_authentication,
    )

    result = CliRunner().invoke(
        app,
        ["google-auth", "browser", "--embed-url", EMBED_URL],
    )

    assert result.exit_code == 0
    output = capsys.readouterr().out + result.stdout
    assert "Google Slidesの認証を確認しました" in output
    assert "browser_secret_value" not in output


def test_browser_profile_is_ignored_by_git() -> None:
    gitignore = (Path(__file__).parents[1] / ".gitignore").read_text(encoding="utf-8")

    assert "google/browser-profile/" in gitignore
