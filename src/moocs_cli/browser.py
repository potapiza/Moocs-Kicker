"""Interactive selection UI."""

import questionary

from moocs_cli.errors import EmptySelectionError
from moocs_cli.models import Course, Lecture, Page, Slide


def format_course(course: Course) -> str:
    """Return display label for a course."""
    return f"{course.title}"


def format_lecture(lecture: Lecture) -> str:
    """Return display label for a lecture."""
    return f"{lecture.title}"


def format_page(page: Page) -> str:
    """Return display label for a page."""
    return f"{page.title}"


def format_slide(slide: Slide) -> str:
    """Return display label for a slide."""
    return slide.filename or slide.title


def select_year(years: list[int]) -> int:
    """Select a year."""
    if not years:
        raise EmptySelectionError("選択できる年度がありません。")

    selected = questionary.select(
        "年度を選択してください:",
        choices=[str(year) for year in years],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    return int(selected)


def select_course(courses: list[Course]) -> Course:
    """Select a course."""
    if not courses:
        raise EmptySelectionError("選択できる授業がありません。")

    selected = questionary.select(
        "授業を選択してください:",
        choices=[format_course(course) for course in courses],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for course in courses:
        if format_course(course) == selected:
            return course

    raise ValueError("選択された授業が見つかりません。")


def select_lecture(lectures: list[Lecture]) -> Lecture:
    """Select a lecture."""
    if not lectures:
        raise EmptySelectionError("選択できる講義がありません。")

    selected = questionary.select(
        "講義を選択してください:",
        choices=[format_lecture(lecture) for lecture in lectures],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for lecture in lectures:
        if format_lecture(lecture) == selected:
            return lecture

    raise ValueError("選択された講義が見つかりません。")


def select_page(pages: list[Page]) -> Page:
    """Select a page."""
    if not pages:
        raise EmptySelectionError("選択できるページがありません。")

    selected = questionary.select(
        "ページを選択してください:",
        choices=[format_page(page) for page in pages],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for page in pages:
        if format_page(page) == selected:
            return page

    raise ValueError("選択されたページが見つかりません。")


def select_slide(slides: list[Slide]) -> Slide:
    """Select a slide."""
    if not slides:
        raise EmptySelectionError("選択できるGoogle Slidesがありません。")

    selected = questionary.select(
        "スライドを選択してください:",
        choices=[format_slide(slide) for slide in slides],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for slide in slides:
        if format_slide(slide) == selected:
            return slide

    raise ValueError("選択されたスライドが見つかりません。")
