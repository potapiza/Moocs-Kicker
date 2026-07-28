from pathlib import Path
from types import SimpleNamespace

import pytest

from moocs_cli import browser, download_workflow, downloader
from moocs_cli.errors import (
    AuthenticationRequiredError,
    PdfPageConversionError,
)
from moocs_cli.models import Course, Lecture, Page, Slide
from moocs_cli.utils import safe_filename


class FakeMoocsClient:
    def __init__(
        self,
        course: Course,
        lecture: Lecture,
        page: Page,
        slide: Slide,
    ) -> None:
        self.course = course
        self.lecture = lecture
        self.page = page
        self.slide = slide

    def __enter__(self) -> "FakeMoocsClient":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def get_years(self) -> list[int]:
        return [self.course.year]

    def get_courses(self, year: int) -> list[Course]:
        assert year == self.course.year
        return [self.course]

    def get_lectures(self, year: int, course_id: str) -> list[Lecture]:
        assert year == self.course.year
        assert course_id == self.course.id
        return [self.lecture]

    def get_pages(
        self,
        year: int,
        course_id: str,
        lecture_id: str,
    ) -> list[Page]:
        assert year == self.course.year
        assert course_id == self.course.id
        assert lecture_id == self.lecture.id
        return [self.page]

    def get_slides(self, page: Page) -> list[Slide]:
        assert page == self.page
        return [self.slide]


class FakeGoogleClient:
    def __init__(self, *, fail_page: int | None = None) -> None:
        self.fail_page = fail_page
        self.calls: list[str] = []

    def __enter__(self) -> "FakeGoogleClient":
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def get_inline_svgs(self, slide: Slide) -> list[str]:
        self.calls.append("extract")
        return ["raw-1", "raw-2"]

    def embed_external_images(self, svgs: list[str]) -> list[str]:
        assert svgs == ["raw-1", "raw-2"]
        self.calls.append("images")
        return ["images-1", "images-2"]

    def embed_transparent_text(self, svgs: list[str]) -> list[str]:
        assert svgs == ["images-1", "images-2"]
        self.calls.append("text")
        return ["ready-1", "ready-2"]

    def write_pdf(
        self,
        svgs: list[str],
        destination: Path,
    ) -> SimpleNamespace:
        assert svgs == ["ready-1", "ready-2"]
        self.calls.append("pdf")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if self.fail_page is not None:
            destination.write_bytes(b"incomplete")
            raise PdfPageConversionError(self.fail_page)
        destination.write_bytes(b"complete-pdf")
        return SimpleNamespace(page_count=2)


@pytest.fixture
def selected_material() -> tuple[Course, Lecture, Page, Slide]:
    course = Course(
        id="course",
        title="Course: A/Intro",
        year=2026,
    )
    lecture = Lecture(
        id="1",
        title="Lecture*1?",
        course_id=course.id,
    )
    page = Page(
        id="page",
        title="Page <Start>|",
        lecture_id=lecture.id,
    )
    slide = Slide(
        id="slide",
        title=page.title,
        page_id=page.id,
        url="https://docs.google.com/presentation/d/example/embed",
    )
    return course, lecture, page, slide


def configure_workflow(
    monkeypatch,
    tmp_path: Path,
    selected_material: tuple[Course, Lecture, Page, Slide],
    google_client: FakeGoogleClient,
) -> None:
    course, lecture, page, slide = selected_material
    moocs_client = FakeMoocsClient(course, lecture, page, slide)
    monkeypatch.setattr(download_workflow, "require_valid_license", lambda: None)
    monkeypatch.setattr(
        download_workflow,
        "MoocsApiClient",
        lambda: moocs_client,
    )
    monkeypatch.setattr(
        download_workflow,
        "GoogleSlidesClient",
        lambda: google_client,
    )
    monkeypatch.setattr(
        download_workflow,
        "PDF_OUTPUT_DIR",
        tmp_path / "output" / "pdf",
    )
    monkeypatch.setattr(browser, "select_year", lambda values: values[0])
    monkeypatch.setattr(browser, "select_course", lambda values: values[0])
    monkeypatch.setattr(browser, "select_lecture", lambda values: values[0])
    monkeypatch.setattr(browser, "select_page", lambda values: values[0])
    monkeypatch.setattr(browser, "select_slide", lambda values: values[0])


def test_normal_download_builds_pdf_and_prints_metadata(
    monkeypatch,
    tmp_path: Path,
    selected_material: tuple[Course, Lecture, Page, Slide],
    capsys,
) -> None:
    google_client = FakeGoogleClient()
    configure_workflow(
        monkeypatch,
        tmp_path,
        selected_material,
        google_client,
    )

    destination = download_workflow._run_api_download()

    assert destination is not None
    assert destination.parent == tmp_path / "output" / "pdf"
    assert destination.read_bytes() == b"complete-pdf"
    assert google_client.calls == ["extract", "images", "text", "pdf"]
    assert destination.name == (
        "Course_ A_Intro - Lecture_1_ - Page _Start__.pdf"
    )
    output = capsys.readouterr().out
    assert "出力先:" in output
    assert "Course_ A_Intro" in output
    assert "Page _Start__.pdf" in output
    assert "ページ数: 2" in output
    assert f"ファイルサイズ: {destination.stat().st_size} bytes" in output


def test_existing_pdf_gets_numbered_name(
    monkeypatch,
    tmp_path: Path,
    selected_material: tuple[Course, Lecture, Page, Slide],
) -> None:
    course, lecture, page, _ = selected_material
    google_client = FakeGoogleClient()
    configure_workflow(
        monkeypatch,
        tmp_path,
        selected_material,
        google_client,
    )
    existing = downloader.build_pdf_path(
        tmp_path / "output" / "pdf",
        course,
        lecture,
        page,
    )
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"existing")

    destination = download_workflow._run_api_download()

    assert destination is not None
    assert destination.name.endswith(" (2).pdf")
    assert existing.read_bytes() == b"existing"


def test_failed_page_removes_incomplete_final_pdf(
    monkeypatch,
    tmp_path: Path,
    selected_material: tuple[Course, Lecture, Page, Slide],
) -> None:
    google_client = FakeGoogleClient(fail_page=2)
    configure_workflow(
        monkeypatch,
        tmp_path,
        selected_material,
        google_client,
    )

    with pytest.raises(PdfPageConversionError) as error_info:
        download_workflow._run_api_download()

    assert error_info.value.page_number == 2
    assert list((tmp_path / "output" / "pdf").glob("*.pdf")) == []


def test_authentication_expiry_prints_relogin_without_traceback(
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(
        download_workflow,
        "_run_api_download",
        lambda: (_ for _ in ()).throw(
            AuthenticationRequiredError(
                "認証が切れています。"
                "`moocs auth login` で再ログインしてください。"
            )
        ),
    )

    assert download_workflow.run_api_download() is None

    output = capsys.readouterr().out
    assert "moocs auth login" in output
    assert "Traceback" not in output


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ('a<b>c:d"e/f\\g|h?i*j', "a_b_c_d_e_f_g_h_i_j"),
        ("bad\x00name", "bad_name"),
        ("CON", "_CON"),
        ("name. ", "name"),
    ],
)
def test_safe_filename_handles_windows_restrictions(
    name: str,
    expected: str,
) -> None:
    assert safe_filename(name) == expected
