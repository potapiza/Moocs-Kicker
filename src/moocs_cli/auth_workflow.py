"""Authentication workflows."""

import questionary
from rich.console import Console
from rich.panel import Panel

from moocs_cli import auth

console = Console()


def import_cookie_interactive() -> None:
    """Import Cookie header interactively."""
    console.print(
        "[yellow]注意:[/yellow] Cookieはログイン状態を表す秘密情報です。"
        "共有したり、Gitに保存したりしないでください。"
    )

    cookie_header = questionary.password("Cookieヘッダーを貼り付けてください:").ask()

    if cookie_header is None:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    status = auth.import_cookie_header(cookie_header)

    if status.configured:
        console.print("[green]Cookieを保存しました。[/green]")
        console.print("[dim]Cookie本体は表示しません。[/dim]")
        return

    console.print(f"[red]{status.message}[/red]")


def show_auth_status() -> None:
    """Show authentication status without printing secrets."""
    status = auth.get_auth_status()

    panel_lines = [
        f"Status: {'Configured' if status.configured else 'Not configured'}",
        f"Message: {status.message}",
    ]

    if status.saved_at is not None:
        panel_lines.append(f"Saved at: {status.saved_at}")

    panel_lines.append("Cookie values: hidden")

    console.print(
        Panel(
            "\n".join(panel_lines),
            title="Auth Status",
        )
    )


def clear_auth_interactive() -> None:
    """Clear saved authentication data."""
    confirmed = questionary.confirm("保存済みCookieを削除しますか?").ask()

    if not confirmed:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    auth.clear_auth()
    console.print("[green]保存済みCookieを削除しました。[/green]")


def login_interactive() -> None:
    """Login to MOOCs interactively."""
    username = questionary.text("INIAD ID:").ask()

    if username is None:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    password = questionary.password("INIAD Password:").ask()

    if password is None:
        console.print("[yellow]キャンセルしました。[/yellow]")
        return

    try:
        status = auth.login_with_password(username.strip(), password)
    except auth.AuthError as error:
        console.print(f"[red]{error}[/red]")
        return
    except Exception:
        console.print("[red]ログイン中にエラーが発生しました。[/red]")
        return

    console.print(f"[green]{status.message}[/green]")
    console.print("[dim]パスワードは保存していません。Cookieのみ保存しました。[/dim]")
