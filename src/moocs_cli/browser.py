"""Interactive selection UI."""

import questionary

from moocs_cli.models import Course, Lecture, Page, Slide


def select_year(years: list[int]) -> int:
    """Select a year."""
    selected = questionary.select(
        "年度を選択してください:",
        choices=[str(year) for year in years],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    return int(selected)


def select_course(courses: list[Course]) -> Course:
    """Select a course."""
    selected = questionary.select(
        "授業を選択してください:",
        choices=[course.title for course in courses],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for course in courses:
        if course.title == selected:
            return course

    raise ValueError("選択された授業が見つかりません。")


def select_lecture(lectures: list[Lecture]) -> Lecture:
    """Select a lecture."""
    selected = questionary.select(
        "講義を選択してください:",
        choices=[lecture.title for lecture in lectures],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for lecture in lectures:
        if lecture.title == selected:
            return lecture

    raise ValueError("選択された講義が見つかりません。")


def select_page(pages: list[Page]) -> Page:
    """Select a page."""
    selected = questionary.select(
        "ページを選択してください:",
        choices=[page.title for page in pages],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for page in pages:
        if page.title == selected:
            return page

    raise ValueError("選択されたページが見つかりません。")


def select_slide(slides: list[Slide]) -> Slide:
    """Select a slide."""
    selected = questionary.select(
        "スライドを選択してください:",
        choices=[slide.filename or slide.title for slide in slides],
    ).ask()

    if selected is None:
        raise KeyboardInterrupt

    for slide in slides:
        label = slide.filename or slide.title
        if label == selected:
            return slide

    raise ValueError("選択されたスライドが見つかりません。")