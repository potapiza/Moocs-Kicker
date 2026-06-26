"""Download workflows."""

from pathlib import Path

from rich.console import Console
from moocs_cli.license import require_valid_license
from moocs_cli import browser, downloader, mock_data

console = Console()


def run_mock_download(base_dir: Path = Path("downloads")) -> Path:
    """Run mock download workflow."""
    year = browser.select_year(mock_data.get_years())
    course = browser.select_course(mock_data.get_courses(year))
    lecture = browser.select_lecture(mock_data.get_lectures(course.id))
    page = browser.select_page(mock_data.get_pages(lecture.id))
    slide = browser.select_slide(mock_data.get_slides(page.id))

    saved_path = downloader.save_mock_slide(
        base_dir=base_dir,
        course=course,
        lecture=lecture,
        slide=slide,
    )

    console.print()
    console.print(f"[bold]保存先:[/bold] {saved_path}")
    console.print("[green]Mockモードのため、実ネットワーク通信は行わずダミーファイルを作成しました。[/green]")

    return saved_path