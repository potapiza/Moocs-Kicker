"""License workflows."""

import questionary
from rich.console import Console
from rich.panel import Panel

from moocs_cli import license

console = Console()


def activate_license_interactive() -> None:
    """Activate license by asking user for a key."""
    key = questionary.password("ライセンスキーを入力してください:").ask()

    if key is None:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    status = license.activate_license(key)

    if status.active:
        console.print(f"[green]{status.message}[/green]")
        show_license_status()
        return

    console.print(f"[red]{status.message}[/red]")


def show_license_status() -> None:
    """Show saved license status."""
    status = license.get_license_status()

    expires_text = "無期限"
    if status.expires_at is not None:
        expires_text = status.expires_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")

    panel_text = "\n".join(
        [
            f"Status: {'Active' if status.active else 'Inactive'}",
            f"Plan: {status.plan or '-'}",
            f"Expires: {expires_text}",
            f"Message: {status.message}",
        ]
    )

    title = "License Status"

    console.print(
        Panel(
            panel_text,
            title=title,
        )
    )


def clear_license_interactive() -> None:
    """Clear saved license."""
    confirmed = questionary.confirm("保存済みライセンスを削除しますか?").ask()

    if not confirmed:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    license.clear_license()
    console.print("[green]保存済みライセンスを削除しました。[/green]")
