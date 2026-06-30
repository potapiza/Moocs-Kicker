"""MOOCs API client.

Real endpoint URLs are intentionally not guessed.
Fill TODO endpoint paths only after confirming them in DevTools Network tab.
"""

from pathlib import Path
from typing import Any
import httpx
from bs4 import BeautifulSoup


from moocs_cli.auth import load_cookies
from moocs_cli.models import Course, Lecture, Page, Slide

BASE_URL = "https://moocs.iniad.org"


class MoocsApiError(RuntimeError):
    """MOOCs API error."""


class MoocsApiClient:
    """INIAD MOOCs API client."""

    def __init__(self, base_url: str = BASE_URL, timeout: float = 20.0) -> None:
        """Create API client with saved cookies."""
        if not base_url:
            raise MoocsApiError("MOOCs API base URL is not configured.")

        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            follow_redirects=True,
            headers={
                "User-Agent": "moocs-cli/0.1.0",
                "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
            },
        )

        cookies = load_cookies()
        if cookies:
            self.client.cookies.update(cookies)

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
        response = self.client.get(path, params=params)
        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict):
            raise MoocsApiError("API response must be a JSON object.")

        return data

    def _download_file(self, url: str, destination: Path) -> Path:
        """Download file with streaming."""
        destination.parent.mkdir(parents=True, exist_ok=True)

        with self.client.stream("GET", url) as response:
            response.raise_for_status()

            with destination.open("wb") as file:
                for chunk in response.iter_bytes():
                    if chunk:
                        file.write(chunk)

        return destination

    def get_years(self) -> list[int]:
        """Get available years."""
        raise NotImplementedError(
            "TODO: Confirm years endpoint URL, method, params, and response shape."
        )

    def get_pages(self, year: int, course_id: str, lecture_id: str) -> list[Page]:
        """Get pages for a lecture."""
        raise NotImplementedError(
            "TODO: Confirm pages endpoint URL, method, params, and response shape."
        )

    def get_slides(self, page: Page) -> list[Slide]:
        html = self._get_html(page.slug)
        soup = BeautifulSoup(html, "html.parser")

        slides: list[Slide] = []

        for iframe in soup.select('iframe[src*="docs.google.com/presentation"]'):
            src = iframe.get("src")

            if not isinstance(src, str):
                continue

            slides.append(
                Slide(
                    id=src.split("/")[-2],
                    title=page.title,
                    page_id=page.id,
                    url=src,
                )
            )

        return slides

    def download_slide(self, slide: Slide, destination: Path) -> Path:
        """Download a selected slide."""
        if slide.url is None:
            raise MoocsApiError("Slide URL is missing.")

        return self._download_file(slide.url, destination)
    
    def _get_html(self, path: str) -> str:
        response = self.client.get(path)
        response.raise_for_status()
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