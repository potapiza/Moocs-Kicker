"""Download workflows."""

from contextlib import suppress
from pathlib import Path

from rich.console import Console

from moocs_cli import browser, downloader, mock_data
from moocs_cli.api import GoogleSlidesClient, MoocsApiClient
from moocs_cli.config import load_config
from moocs_cli.errors import MoocsCliError
from moocs_cli.license import require_valid_license
from moocs_cli.utils import ensure_unique_path

console = Console()
PDF_OUTPUT_DIR = Path("output/pdf")


def run_mock_download() -> Path:
    """Run mock download workflow."""
    require_valid_license()
    config = load_config()
    year = browser.select_year(mock_data.get_years())
    course = browser.select_course(mock_data.get_courses(year))
    lecture = browser.select_lecture(mock_data.get_lectures(course.id))
    page = browser.select_page(mock_data.get_pages(lecture.id))
    slide = browser.select_slide(mock_data.get_slides(page.id))

    saved_path = downloader.save_mock_slide(
        base_dir=config.download_dir,
        course=course,
        lecture=lecture,
        slide=slide,
    )

    console.print()
    console.print(f"[bold]保存先:[/bold] {saved_path}")
    console.print(
        "[green]Mockモードのため、実ネットワーク通信は行わずダミーファイルを作成しました。[/green]"
    )

    return saved_path


def run_api_download() -> Path | None:
    """Run the real MOOCs-to-PDF download workflow."""
    try:
        return _run_api_download()
    except MoocsCliError as error:
        console.print(f"[red]{error}[/red]")
        return None


def _run_api_download() -> Path | None:
    """Run the API workflow, allowing user-facing errors to bubble up."""
    require_valid_license()

    with MoocsApiClient() as client:
        year = browser.select_year(client.get_years())
        course = browser.select_course(client.get_courses(year))
        lecture = browser.select_lecture(client.get_lectures(year, course.id))
        page = browser.select_page(client.get_pages(year, course.id, lecture.id))
        slides = client.get_slides(page)

    if not slides:
        console.print("[yellow]このページにGoogle Slidesは見つかりませんでした。[/yellow]")
        return None

    slide = browser.select_slide(slides)
    destination = downloader.build_pdf_path(
        base_dir=PDF_OUTPUT_DIR,
        course=course,
        lecture=lecture,
        page=page,
    )
    destination = ensure_unique_path(destination)

    try:
        with GoogleSlidesClient() as google_client:
            svg_elements = google_client.get_inline_svgs(slide)
            svg_elements = google_client.embed_external_images(svg_elements)
            svg_elements = google_client.embed_transparent_text(svg_elements)
            result = google_client.write_pdf(svg_elements, destination)
    except Exception:
        with suppress(OSError):
            destination.unlink(missing_ok=True)
        raise

    console.print()
    console.print("[green]PDFを保存しました。[/green]")
    console.print(f"[bold]出力先:[/bold] {destination.resolve()}")
    console.print(f"[bold]ページ数:[/bold] {result.page_count}")
    console.print(
        f"[bold]ファイルサイズ:[/bold] {destination.stat().st_size} bytes"
    )

    return destination
