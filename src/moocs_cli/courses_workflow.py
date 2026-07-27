"""Course workflows."""

from rich.console import Console
from rich.table import Table

from moocs_cli import mock_data

console = Console()


def show_mock_courses() -> None:
    """Show mock courses."""
    table = Table(title="Mock Courses")
    table.add_column("Year")
    table.add_column("Course ID")
    table.add_column("Title")

    for year in mock_data.get_years():
        for course in mock_data.get_courses(year):
            table.add_row(str(course.year), course.id, course.title)

    console.print(table)
