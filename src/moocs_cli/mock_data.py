"""Mock data for local MVP development."""

from moocs_cli.models import Course, Lecture, Page, Slide

YEARS = [2026, 2025]

COURSES = {
    2026: [
        Course(id="course-iniad-basic", title="情報連携基礎", year=2026),
        Course(id="course-cs-basic", title="コンピュータ・サイエンス基礎", year=2026),
        Course(id="course-programming-basic", title="プログラミング基礎", year=2026),
    ],
    2025: [
        Course(id="course-iniad-basic-2025", title="情報連携基礎", year=2025),
    ],
}

LECTURES = {
    "course-iniad-basic": [
        Lecture(
            id="iniad-lecture-01",
            title="第01回 イントロダクション",
            course_id="course-iniad-basic",
            order=1,
        ),
        Lecture(
            id="iniad-lecture-02",
            title="第02回 ネットワーク",
            course_id="course-iniad-basic",
            order=2,
        ),
        Lecture(
            id="iniad-lecture-03",
            title="第03回 データベース",
            course_id="course-iniad-basic",
            order=3,
        ),
    ],
    "course-cs-basic": [
        Lecture(
            id="cs-lecture-01",
            title="第01回 コンピュータとは",
            course_id="course-cs-basic",
            order=1,
        ),
        Lecture(
            id="cs-lecture-02",
            title="第02回 アルゴリズム",
            course_id="course-cs-basic",
            order=2,
        ),
    ],
    "course-programming-basic": [
        Lecture(
            id="prog-lecture-01",
            title="第01回 Python入門",
            course_id="course-programming-basic",
            order=1,
        ),
        Lecture(
            id="prog-lecture-02",
            title="第02回 条件分岐",
            course_id="course-programming-basic",
            order=2,
        ),
    ],
    "course-iniad-basic-2025": [
        Lecture(
            id="iniad-2025-lecture-01",
            title="第01回 イントロダクション",
            course_id="course-iniad-basic-2025",
            order=1,
        ),
    ],
}

PAGES = {
    "lecture-01": [
        Page(id="page-slide", title="スライド", lecture_id="lecture-01", order=1),
        Page(id="page-appendix", title="補足資料", lecture_id="lecture-01", order=2),
        Page(id="page-exercise", title="演習資料", lecture_id="lecture-01", order=3),
    ],
}

SLIDES = {
    "page-slide": [
        Slide(
            id="slide-main",
            title="lecture-slide.pdf",
            page_id="page-slide",
            url="mock://lecture-slide.pdf",
            filename="lecture-slide.pdf",
            content_type="application/pdf",
        ),
        Slide(
            id="slide-appendix",
            title="appendix.pdf",
            page_id="page-slide",
            url="mock://appendix.pdf",
            filename="appendix.pdf",
            content_type="application/pdf",
        ),
    ],
}


def get_years() -> list[int]:
    """Return mock years."""
    return YEARS


def get_courses(year: int) -> list[Course]:
    """Return mock courses for a year."""
    return COURSES.get(year, [])


def get_lectures(course_id: str) -> list[Lecture]:
    """Return mock lectures for a course."""
    return LECTURES.get(course_id, [])


def get_pages(lecture_id: str) -> list[Page]:
    """Return mock pages for a lecture."""
    return [
        Page(id=f"{lecture_id}-page-slide", title="スライド", lecture_id=lecture_id, order=1),
        Page(id=f"{lecture_id}-page-appendix", title="補足資料", lecture_id=lecture_id, order=2),
        Page(id=f"{lecture_id}-page-exercise", title="演習資料", lecture_id=lecture_id, order=3),
    ]


def get_slides(page_id: str) -> list[Slide]:
    """Return mock slides for a page."""
    return [
        Slide(
            id=f"{page_id}-slide-main",
            title="lecture-slide.pdf",
            page_id=page_id,
            url="mock://lecture-slide.pdf",
            filename="lecture-slide.pdf",
            content_type="application/pdf",
        ),
        Slide(
            id=f"{page_id}-slide-appendix",
            title="appendix.pdf",
            page_id=page_id,
            url="mock://appendix.pdf",
            filename="appendix.pdf",
            content_type="application/pdf",
        ),
    ]
