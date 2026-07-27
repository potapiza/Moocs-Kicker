"""Configuration workflows."""

from pathlib import Path

import questionary
from rich.console import Console
from rich.panel import Panel

from moocs_cli.config import load_config, reset_config, update_config

console = Console()


def show_config() -> None:
    """Show current config."""
    config = load_config()

    console.print(
        Panel(
            "\n".join(
                [
                    f"Download directory: {config.download_dir}",
                    f"Shell user: {config.shell_user}",
                    f"Theme: {config.theme}",
                ]
            ),
            title="Config",
        )
    )


def set_shell_user_interactive() -> None:
    """Set shell user."""
    value = questionary.text("Shell user name:").ask()

    if value is None:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    value = value.strip()

    if not value:
        console.print("[red]Shell user name cannot be empty.[/red]")
        return

    update_config(shell_user=value)
    console.print(f"[green]Shell user を {value} に変更しました。[/green]")


def set_download_dir_interactive() -> None:
    """Set download directory."""
    value = questionary.text("Download directory:").ask()

    if value is None:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    value = value.strip()

    if not value:
        console.print("[red]Download directory cannot be empty.[/red]")
        return

    update_config(download_dir=Path(value))
    console.print(f"[green]Download directory を {value} に変更しました。[/green]")


def reset_config_interactive() -> None:
    """Reset config."""
    confirmed = questionary.confirm("設定を初期化しますか?").ask()

    if not confirmed:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    reset_config()
    console.print("[green]設定を初期化しました。[/green]")
