"""User-operated Google login in an isolated moocs-cli browser profile."""

import os
import stat
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from moocs_cli import store
from moocs_cli.api import (
    GoogleSlidesClient,
    MoocsApiClient,
    is_google_slides_embed_url,
)
from moocs_cli.errors import (
    GoogleBrowserAuthenticationIncompleteError,
    GoogleBrowserAuthError,
    GoogleBrowserClosedError,
    GoogleBrowserTimeoutError,
    GoogleBrowserUnavailableError,
    GoogleSlidesAuthenticationRequiredError,
)
from moocs_cli.google_auth import (
    GoogleAuthStatus,
    GoogleCookieRecord,
    build_google_cookie_jar,
    get_google_auth_status,
    is_google_cookie_domain,
    save_google_cookie_records,
    validate_google_cookie_records,
)
from moocs_cli.models import Slide

DEFAULT_BROWSER_TIMEOUT_SECONDS = 300.0
DEFAULT_POLL_INTERVAL_MILLISECONDS = 1_000
GOOGLE_LOGIN_URL = "https://accounts.google.com/"

RawBrowserCookie = Mapping[str, object]
CookieSnapshotCallback = Callable[[list[RawBrowserCookie]], bool]
EmbedValidator = Callable[[str, list[GoogleCookieRecord]], None]
EmbedUrlResolver = Callable[[], str]


class BrowserAutomation(Protocol):
    """Abstraction for a visible, isolated browser authentication session."""

    def run(
        self,
        *,
        embed_url: str,
        profile_dir: Path,
        timeout_seconds: float,
        on_cookie_snapshot: CookieSnapshotCallback,
    ) -> list[RawBrowserCookie]:
        """Run until a cookie snapshot validates or authentication stops."""


class PlaywrightBrowserAutomation:
    """Visible Playwright browser using only the moocs-cli profile directory."""

    def __init__(
        self,
        *,
        poll_interval_milliseconds: int = DEFAULT_POLL_INTERVAL_MILLISECONDS,
    ) -> None:
        self.poll_interval_milliseconds = poll_interval_milliseconds

    def run(
        self,
        *,
        embed_url: str,
        profile_dir: Path,
        timeout_seconds: float,
        on_cookie_snapshot: CookieSnapshotCallback,
    ) -> list[RawBrowserCookie]:
        """Open the embed URL and wait for user-operated Google login."""
        try:
            from playwright.sync_api import Error as PlaywrightError
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise GoogleBrowserUnavailableError(
                "Playwrightが利用できません。依存関係とChromiumをセットアップしてください。"
            ) from error

        _ensure_private_profile_directory(profile_dir)
        deadline = time.monotonic() + timeout_seconds

        try:
            with sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=False,
                )
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    response = page.goto(
                        embed_url,
                        wait_until="domcontentloaded",
                        timeout=30_000,
                    )
                    if response is not None and response.status == 401:
                        page.goto(
                            GOOGLE_LOGIN_URL,
                            wait_until="domcontentloaded",
                            timeout=30_000,
                        )

                    while time.monotonic() < deadline:
                        if page.is_closed():
                            raise GoogleBrowserClosedError(
                                "Google認証ブラウザが閉じられました。"
                            )

                        snapshot = context.cookies([embed_url])
                        if on_cookie_snapshot(snapshot):
                            return snapshot

                        page.wait_for_timeout(self.poll_interval_milliseconds)
                except GoogleBrowserAuthError:
                    raise
                except PlaywrightError as error:
                    raise GoogleBrowserClosedError(
                        "Google認証ブラウザが閉じられたか、操作を継続できませんでした。"
                    ) from error
                finally:
                    with suppress(PlaywrightError):
                        context.close()
        except GoogleBrowserAuthError:
            raise
        except PlaywrightError as error:
            raise GoogleBrowserUnavailableError(
                "Google認証ブラウザを起動できませんでした。"
            ) from error

        raise GoogleBrowserTimeoutError(
            "Googleログイン完了を確認できないままタイムアウトしました。"
        )


def authenticate_google_with_browser(
    embed_url: str | None = None,
    *,
    timeout_seconds: float = DEFAULT_BROWSER_TIMEOUT_SECONDS,
    automation: BrowserAutomation | None = None,
    validator: EmbedValidator | None = None,
    resolver: EmbedUrlResolver | None = None,
) -> GoogleAuthStatus:
    """Authenticate using a dedicated visible browser and save only on success."""
    if timeout_seconds <= 0:
        raise GoogleBrowserAuthError("ブラウザ認証のタイムアウト値が正しくありません。")

    resolved_url = embed_url or (resolver or find_first_google_slides_embed_url)()
    if not is_google_slides_embed_url(resolved_url):
        raise GoogleBrowserAuthError("正規のGoogle Slides embed URLを指定してください。")

    browser = automation or PlaywrightBrowserAutomation()
    validate_embed = validator or validate_embed_access
    validated_records: list[GoogleCookieRecord] | None = None
    previous_snapshot: list[GoogleCookieRecord] | None = None
    profile_dir = _get_browser_profile_directory()

    def inspect_snapshot(snapshot: list[RawBrowserCookie]) -> bool:
        nonlocal previous_snapshot, validated_records
        records = browser_cookie_records(snapshot)
        if not records or records == previous_snapshot:
            return False
        previous_snapshot = records

        try:
            validate_embed(resolved_url, records)
        except GoogleSlidesAuthenticationRequiredError:
            return False

        validated_records = records
        return True

    browser.run(
        embed_url=resolved_url,
        profile_dir=profile_dir,
        timeout_seconds=timeout_seconds,
        on_cookie_snapshot=inspect_snapshot,
    )

    if validated_records is None:
        raise GoogleBrowserAuthenticationIncompleteError(
            "Google Slidesへの認証が完了していません。"
        )

    checked_at = datetime.now(UTC).isoformat()
    save_google_cookie_records(
        validated_records,
        validation_status="valid",
        checked_at=checked_at,
    )
    return get_google_auth_status()


def browser_cookie_records(
    snapshot: list[RawBrowserCookie],
) -> list[GoogleCookieRecord]:
    """Filter a browser snapshot to valid, non-expired Google cookies."""
    records: list[GoogleCookieRecord] = []
    now = time.time()

    for item in snapshot:
        domain = item.get("domain")
        if not isinstance(domain, str) or not is_google_cookie_domain(domain):
            continue

        expiry_value = item.get("expires")
        expires_at: float | None
        if isinstance(expiry_value, int | float) and not isinstance(expiry_value, bool):
            expires_at = None if expiry_value <= 0 else float(expiry_value)
        else:
            expires_at = None

        if expires_at is not None and expires_at <= now:
            continue

        records.append(
            GoogleCookieRecord(
                name=item.get("name") if isinstance(item.get("name"), str) else "",
                value=item.get("value") if isinstance(item.get("value"), str) else "",
                domain=domain,
                path=item.get("path") if isinstance(item.get("path"), str) else "",
                expires_at=expires_at,
                secure=item.get("secure") if isinstance(item.get("secure"), bool) else False,
                http_only=(
                    item.get("httpOnly")
                    if isinstance(item.get("httpOnly"), bool)
                    else False
                ),
            )
        )

    return validate_google_cookie_records(records)


def validate_embed_access(
    embed_url: str,
    records: list[GoogleCookieRecord],
) -> None:
    """Require a successful HTML response using only the candidate Google cookies."""
    cookies = build_google_cookie_jar(records)
    slide = Slide(
        id="browser-auth-validation",
        title="Google Slides",
        page_id="browser-auth",
        url=embed_url,
        content_type="text/html",
    )

    with GoogleSlidesClient(google_cookies=cookies) as client:
        client.get_embed_html(slide)


def find_first_google_slides_embed_url() -> str:
    """Find the first authorized embed URL through the existing MOOCs flow."""
    with MoocsApiClient() as client:
        for year in client.get_years():
            for course in client.get_courses(year):
                for lecture in client.get_lectures(year, course.id):
                    pages = client.get_pages(year, course.id, lecture.id)
                    for page in pages:
                        for slide in client.get_slides(page):
                            if slide.url and is_google_slides_embed_url(slide.url):
                                return slide.url

    raise GoogleBrowserAuthError(
        "閲覧可能なMOOCsページにGoogle Slides embed URLが見つかりませんでした。"
    )


def _ensure_private_profile_directory(profile_dir: Path) -> None:
    try:
        profile_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(profile_dir, stat.S_IRWXU)
    except OSError as error:
        raise GoogleBrowserUnavailableError(
            "Google認証用ブラウザプロファイルを安全に作成できませんでした。"
        ) from error


def _get_browser_profile_directory() -> Path:
    try:
        return store.get_google_browser_profile_dir()
    except OSError as error:
        raise GoogleBrowserUnavailableError(
            "Google認証用ブラウザプロファイルの保存先を利用できません。"
        ) from error
