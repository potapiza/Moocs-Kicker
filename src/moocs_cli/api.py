"""MOOCs API client interface.

This module is intentionally not connected to the real INIAD MOOCs API yet.
Do not guess URLs, endpoints, request headers, response formats, or download rules.
"""

from pathlib import Path

from moocs_cli.models import Course, Lecture, Page, Slide


class MoocsApiClient:
    """Future INIAD MOOCs API client."""

    def get_years(self) -> list[int]:
        """Get available years.

        TODO:
        - Confirm Request URL from DevTools Network tab.
        - Confirm HTTP method.
        - Confirm response JSON shape.
        """
        raise NotImplementedError("Real MOOCs API is not implemented yet.")

    def get_courses(self, year: int) -> list[Course]:
        """Get courses for a year.

        TODO:
        - Confirm Request URL.
        - Confirm query parameters.
        - Confirm course_id / slug mapping.
        """
        raise NotImplementedError("Real MOOCs API is not implemented yet.")

    def get_lectures(self, year: int, course_id: str) -> list[Lecture]:
        """Get lectures for a course.

        TODO:
        - Confirm Request URL.
        - Confirm course_id usage.
        - Confirm lecture_id / order mapping.
        """
        raise NotImplementedError("Real MOOCs API is not implemented yet.")

    def get_pages(self, year: int, course_id: str, lecture_id: str) -> list[Page]:
        """Get pages for a lecture.

        TODO:
        - Confirm Request URL.
        - Confirm page_id mapping.
        - Confirm whether pages are API objects or HTML sections.
        """
        raise NotImplementedError("Real MOOCs API is not implemented yet.")

    def get_slides(self, page_id: str) -> list[Slide]:
        """Get slides for a page.

        TODO:
        - Confirm Request URL.
        - Confirm whether slides are PDF, HTML, SVG, images, or other formats.
        - Confirm official download/save permission.
        """
        raise NotImplementedError("Real MOOCs API is not implemented yet.")

    def download_slide(self, slide: Slide, destination: Path) -> Path:
        """Download a slide to destination.

        TODO:
        - Use httpx streaming after API and auth rules are confirmed.
        - Do not bypass access restrictions.
        - Do not print Cookie or session data.
        """
        raise NotImplementedError("Real MOOCs API is not implemented yet.")