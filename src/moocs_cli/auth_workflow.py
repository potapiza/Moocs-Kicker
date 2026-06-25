"""Authentication workflows."""

from rich.console import Console
from rich.panel import Panel

console = Console()


def show_auth_status() -> None:
    """Show authentication status."""
    console.print(
        Panel(
            "\n".join(
                [
                    "[yellow]実API未接続[/yellow]",
                    "Cookie: 未設定",
                    "Password: 保存しません",
                    "Secrets: 表示しません",
                ]
            ),
            title="Auth Status",
        )
    )