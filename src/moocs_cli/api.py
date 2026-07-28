"""MOOCs API client.

Real endpoint URLs are intentionally not guessed.
Fill TODO endpoint paths only after confirming them in DevTools Network tab.
"""

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from moocs_cli.auth import has_cookies, load_moocs_cookies
from moocs_cli.errors import (
    AuthenticationRequiredError,
    GoogleSlidesAuthenticationRequiredError,
    GoogleSlidesError,
    MoocsCliError,
    NetworkError,
)
from moocs_cli.google_auth import load_google_cookies
from moocs_cli.image_embed import ExternalImageEmbedder
from moocs_cli.models import Course, Lecture, Page, Slide
from moocs_cli.pdf_export import PdfConversionResult, SvgPdfConverter
from moocs_cli.svg import extract_svgs
from moocs_cli.text_embed import TransparentTextEmbedder

BASE_URL = "https://moocs.iniad.org"
GOOGLE_SLIDES_EMBED_PATH = re.compile(
    r"^/presentation/(?:u/[0-9]+/)?d/(?:e/)?"
    r"[A-Za-z0-9_-]+/(?:embed|pubembed)/?$"
)


class MoocsApiError(MoocsCliError):
    """MOOCs API error."""


class MoocsApiClient:
    """INIAD MOOCs API client."""

    def __init__(self, base_url: str = BASE_URL, timeout: float = 20.0) -> None:
        """Create API client with saved cookies."""
        if not base_url:
            raise MoocsApiError("MOOCs API base URL is not configured.")

        if not has_cookies():
            raise AuthenticationRequiredError(
                "MOOCsにログインしていません。先に `moocs auth login` を実行してください。"
            )

        self.base_url = base_url.rstrip("/")
        self.base_host = urlparse(self.base_url).hostname

        self.client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            follow_redirects=True,
            headers={
                "User-Agent": "Mozilla/5.0 moocs-cli/0.1.0",
                "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
            },
            cookies=load_moocs_cookies(),
        )

    def close(self) -> None:
        """Close HTTP client."""
        self.client.close()

    def __enter__(self) -> "MoocsApiClient":
        """Enter context manager."""
        return self

    def __exit__(self, *_: object) -> None:
        """Exit context manager."""
        self.close()

    def _get_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET JSON from API."""
        response = self._request(path, params=params)

        try:
            data = response.json()
        except ValueError as error:
            raise MoocsApiError("MOOCsから不正なJSON応答を受信しました。") from error

        if not isinstance(data, dict):
            raise MoocsApiError("API response must be a JSON object.")

        return data

    def get_years(self) -> list[int]:
        """Get available years.

        TODO: Parse available years from /courses if needed.
        """
        return [2026, 2025]

    def get_slides(self, page: Page) -> list[Slide]:
        """Get Google Slides embedded in a page."""
        if page.slug is None:
            raise MoocsApiError("Page URL is missing.")

        html = self._get_html(page.slug)
        soup = BeautifulSoup(html, "html.parser")

        slides: list[Slide] = []

        for iframe in soup.select('iframe[src*="docs.google.com/presentation"]'):
            src = iframe.get("src")

            if not isinstance(src, str):
                continue

            if not is_google_slides_embed_url(src):
                continue

            slides.append(
                Slide(
                    id=_slide_id_from_url(src),
                    title=page.title,
                    page_id=page.id,
                    url=src,
                    content_type="text/html",
                )
            )

        return slides

    def download_slide(self, slide: Slide, destination: Path) -> Path:
        """Download a selected slide with an isolated Google client."""
        with GoogleSlidesClient() as google_client:
            return google_client.download_slide(slide, destination)

    def _request(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> httpx.Response:
        """Request a MOOCs resource and convert expected failures."""
        try:
            response = self.client.get(path, params=params)
        except httpx.TimeoutException as error:
            raise NetworkError("MOOCsへの接続がタイムアウトしました。") from error
        except httpx.RequestError as error:
            raise NetworkError("MOOCsとの通信に失敗しました。接続を確認してください。") from error

        if response.status_code in {401, 403}:
            raise AuthenticationRequiredError(
                "MOOCsの認証が切れています。"
                "`moocs auth login` で再ログインしてください。"
            )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise MoocsApiError(
                f"MOOCsからエラー応答を受信しました（HTTP {response.status_code}）。"
            ) from error

        if self._is_login_response(response):
            raise AuthenticationRequiredError(
                "MOOCsの認証が切れています。"
                "`moocs auth login` で再ログインしてください。"
            )

        return response

    def _is_login_response(self, response: httpx.Response) -> bool:
        """Return whether a protected request ended at a login page."""
        response_host = response.url.host
        response_path = response.url.path.lower()

        if response_host != self.base_host:
            return True

        if response_path.startswith("/auth/"):
            return True

        content_type = response.headers.get("content-type", "").lower()
        if "html" not in content_type:
            return False

        soup = BeautifulSoup(response.text, "html.parser")
        return soup.select_one("form.form-signin") is not None

    def _get_html(self, path: str) -> str:
        response = self._request(path)
        return response.text

    def get_courses(self, year: int) -> list[Course]:
        html = self._get_html(f"/courses/{year}")
        soup = BeautifulSoup(html, "html.parser")

        courses: list[Course] = []

        for well in soup.select("div.well"):
            title_element = well.select_one("h4.media-heading")
            link_element = well.select_one('a.btn[href^="/courses/"]')

            if title_element is None or link_element is None:
                continue

            title = title_element.get_text(strip=True)
            href = link_element.get("href")

            if not isinstance(href, str):
                continue

            course_id = href.rstrip("/").split("/")[-1]

            courses.append(
                Course(
                    id=course_id,
                    title=title,
                    year=year,
                    slug=href,
                )
            )

        return courses

    def get_lectures(self, year: int, course_id: str) -> list[Lecture]:
        html = self._get_html(f"/courses/{year}/{course_id}")
        soup = BeautifulSoup(html, "html.parser")

        lectures: list[Lecture] = []

        for link in soup.select(f'a[href^="/courses/{year}/{course_id}/"]'):
            href = link.get("href")
            text_element = link.select_one(".sidebar-menu-text")

            if not isinstance(href, str) or text_element is None:
                continue

            lecture_id = href.rstrip("/").split("/")[-1]
            title = text_element.get_text(strip=True)

            if not lecture_id.isdigit():
                continue

            lectures.append(
                Lecture(
                    id=lecture_id,
                    title=title,
                    course_id=course_id,
                    order=int(lecture_id),
                    slug=href,
                )
            )

        return lectures

    def get_pages(self, year: int, course_id: str, lecture_id: str) -> list[Page]:
        """Get pages for a lecture."""
        html = self._get_html(f"/courses/{year}/{course_id}/{lecture_id}")
        soup = BeautifulSoup(html, "html.parser")

        pages: list[Page] = []

        prefix = f"/courses/{year}/{course_id}/{lecture_id}/"

        for link in soup.select(f'a[href^="{prefix}"]'):
            href = link.get("href")
            text_element = link.select_one(".sidebar-menu-text")

            if not isinstance(href, str) or text_element is None:
                continue

            page_id = href.rstrip("/").split("/")[-1]
            title = text_element.get_text(strip=True)

            if not title:
                continue

            pages.append(
                Page(
                    id=page_id,
                    title=title,
                    lecture_id=lecture_id,
                    order=_page_order(page_id),
                    slug=href,
                )
            )

        return _unique_pages(pages)


class GoogleSlidesClient:
    """Google Slides client that never receives MOOCs cookies."""

    def __init__(self, timeout: float = 20.0) -> None:
        self.client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 moocs-cli/0.1.0"},
            cookies=load_google_cookies(),
        )

    def close(self) -> None:
        """Close HTTP client."""
        self.client.close()

    def __enter__(self) -> "GoogleSlidesClient":
        """Enter context manager."""
        return self

    def __exit__(self, *_: object) -> None:
        """Exit context manager."""
        self.close()

    def download_slide(self, slide: Slide, destination: Path) -> Path:
        """Download an authorized Google Slides resource without MOOCs cookies."""
        embed_url = _require_google_slides_embed_url(slide)

        destination.parent.mkdir(parents=True, exist_ok=True)

        try:
            with self.client.stream("GET", embed_url) as response:
                _raise_for_google_status(response)

                with destination.open("wb") as file:
                    for chunk in response.iter_bytes():
                        if chunk:
                            file.write(chunk)
        except httpx.TimeoutException as error:
            raise NetworkError("Google Slidesへの接続がタイムアウトしました。") from error
        except httpx.RequestError as error:
            raise NetworkError("Google Slidesとの通信に失敗しました。") from error

        return destination

    def get_embed_html(self, slide: Slide) -> str:
        """Get HTML from an authorized, canonical Google Slides embed URL."""
        embed_url = _require_google_slides_embed_url(slide)

        try:
            response = self.client.get(embed_url)
        except httpx.TimeoutException as error:
            raise NetworkError("Google Slidesへの接続がタイムアウトしました。") from error
        except httpx.RequestError as error:
            raise NetworkError("Google Slidesとの通信に失敗しました。") from error

        _raise_for_google_status(response)

        if not is_google_slides_embed_url(str(response.url)):
            if response.url.host == "accounts.google.com":
                raise GoogleSlidesAuthenticationRequiredError(
                    "Google Slidesの認証が切れています。"
                    "`moocs auth login` で再ログインしてください。"
                )
            raise GoogleSlidesError(
                "Google Slides embed URL以外へリダイレクトされたため取得を中止しました。"
            )

        content_type = response.headers.get("content-type", "").lower()
        if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
            raise GoogleSlidesError("Google SlidesからHTML以外の応答を受信しました。")

        return response.text

    def extract_inline_svgs(self, html: str) -> list[str]:
        """Extract validated inline or JavaScript-escaped SVG markup."""
        return extract_svgs(html)

    def get_inline_svgs(self, slide: Slide) -> list[str]:
        """Get embed HTML and extract its inline SVG elements."""
        return self.extract_inline_svgs(self.get_embed_html(slide))

    def embed_external_images(self, svgs: list[str]) -> list[str]:
        """Return validated SVGs with safe external raster images embedded."""
        with ExternalImageEmbedder(
            google_cookies=self.client.cookies,
        ) as embedder:
            return embedder.embed_svgs(svgs).svgs

    def embed_transparent_text(self, svgs: list[str]) -> list[str]:
        """Return validated SVGs with searchable transparent text embedded."""
        return TransparentTextEmbedder().embed_svgs(svgs).svgs

    def write_pdf(
        self,
        svgs: list[str],
        destination: Path,
    ) -> PdfConversionResult:
        """Convert preprocessed SVGs into one ordered PDF."""
        return SvgPdfConverter().write(svgs, destination)


def _page_order(page_id: str) -> int | None:
    """Return page order if page id is numeric."""
    if page_id.isdigit():
        return int(page_id)

    return None


def _unique_pages(pages: list[Page]) -> list[Page]:
    """Remove duplicate pages by slug."""
    seen: set[str] = set()
    unique: list[Page] = []

    for page in pages:
        key = page.slug or page.id

        if key in seen:
            continue

        seen.add(key)
        unique.append(page)

    return unique


def _slide_id_from_url(url: str) -> str:
    """Return stable slide id from Google Slides URL."""
    parts = [part for part in url.split("/") if part]

    if len(parts) >= 2:
        return parts[-2]

    return "google-slide"


def is_google_slides_embed_url(url: str) -> bool:
    """Return whether a URL is a canonical Google Slides embed URL."""
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return False

    return (
        parsed.scheme == "https"
        and parsed.hostname == "docs.google.com"
        and port is None
        and parsed.username is None
        and parsed.password is None
        and not parsed.fragment
        and "%" not in parsed.path
        and GOOGLE_SLIDES_EMBED_PATH.fullmatch(parsed.path) is not None
    )


def _require_google_slides_embed_url(slide: Slide) -> str:
    """Return a validated embed URL from a slide."""
    if slide.url is None:
        raise GoogleSlidesError("Google Slides embed URLがありません。")

    if not is_google_slides_embed_url(slide.url):
        raise GoogleSlidesError("許可されていないGoogle Slides embed URLです。")

    return slide.url


def _raise_for_google_status(response: httpx.Response) -> None:
    """Convert Google HTTP errors before response content is inspected."""
    if response.status_code == 401:
        raise GoogleSlidesAuthenticationRequiredError(
            "Google Slidesの認証が必要です。`moocs auth login` を再実行してください。"
        )

    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        raise GoogleSlidesError(
            f"Google Slidesからエラー応答を受信しました（HTTP {response.status_code}）。"
        ) from error
