"""Secret-free Google session CLI workflows."""

from pathlib import Path

from rich.console import Console
from rich.panel import Panel

from moocs_cli.errors import GoogleSessionError
from moocs_cli.google_auth import (
    clear_google_auth,
    get_google_auth_status,
    import_google_cookie_file,
)

console = Console()

VALIDATION_LABELS = {
    "not_checked": "未検証",
    "valid": "有効",
    "authentication_required": "認証が必要",
    "error": "エラー",
}


def show_google_auth_status() -> None:
    """Show Google session status without identifiers or cookie details."""
    try:
        status = get_google_auth_status()
    except GoogleSessionError as error:
        console.print(f"[red]{error}[/red]")
        return

    expiry = status.nearest_expiry or "期限情報なし"
    validation = (
        VALIDATION_LABELS.get(status.last_validation, "保存なし")
        if status.last_validation is not None
        else "保存なし"
    )

    console.print(
        Panel(
            "\n".join(
                [
                    f"設定済み: {'はい' if status.configured else 'いいえ'}",
                    f"有効なCookie件数: {status.valid_cookie_count}",
                    f"最も近い期限: {expiry}",
                    f"最終検証結果: {validation}",
                ]
            ),
            title="Google Auth Status",
        )
    )


def import_google_auth_file(cookie_file: Path) -> None:
    """Import Google cookies from a file without displaying their contents."""
    try:
        status = import_google_cookie_file(cookie_file)
    except GoogleSessionError as error:
        console.print(f"[red]{error}[/red]")
        return

    console.print(
        f"[green]Googleセッションを保存しました。有効なCookie件数: "
        f"{status.valid_cookie_count}[/green]"
    )
    console.print("[dim]読み込み元ファイルは削除していません。[/dim]")


def clear_google_auth_file() -> None:
    """Clear only the Google session."""
    try:
        clear_google_auth()
    except GoogleSessionError as error:
        console.print(f"[red]{error}[/red]")
        return

    console.print("[green]Googleセッションを削除しました。[/green]")
