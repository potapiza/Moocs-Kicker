"""CLI entrypoint."""

from pathlib import Path
from typing import Annotated

import typer

from moocs_cli import __version__
from moocs_cli.auth_workflow import (
    clear_auth_interactive,
    import_cookie_interactive,
    login_interactive,
    show_auth_status,
)
from moocs_cli.config_workflow import (
    reset_config_interactive,
    set_download_dir_interactive,
    set_shell_user_interactive,
    show_config,
)
from moocs_cli.courses_workflow import show_mock_courses
from moocs_cli.download_workflow import run_api_download, run_mock_download
from moocs_cli.google_auth_workflow import (
    clear_google_auth_file,
    import_google_auth_file,
    run_google_browser_auth,
    show_google_auth_status,
)
from moocs_cli.license_workflow import (
    activate_license_interactive,
    clear_license_interactive,
    show_license_status,
)
from moocs_cli.shell import start_shell

app = typer.Typer(help="INIAD MOOCs CLI")
auth_app = typer.Typer(help="Authentication commands")
app.add_typer(auth_app, name="auth")
license_app = typer.Typer(help="License commands")
app.add_typer(license_app, name="license")
config_app = typer.Typer(help="Config commands")
app.add_typer(config_app, name="config")
google_auth_app = typer.Typer(help="Google Slides authentication commands")
app.add_typer(google_auth_app, name="google-auth")


def version_callback(value: bool) -> None:
    """Print version and exit."""
    if value:
        typer.echo(f"moocs-cli {__version__}")
        raise typer.Exit()


@app.callback()
def callback(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            help="Show version and exit.",
            callback=version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Moocs CLI root command."""


@app.command()
def shell() -> None:
    """Start the dedicated moocs shell/TUI."""
    start_shell()


@app.command()
def download(
    mock: Annotated[bool, typer.Option("--mock", help="Use mock data.")] = False,
) -> None:
    """Download selected material."""
    if mock:
        run_mock_download()
        return

    run_api_download()


@app.command()
def courses(
    mock: Annotated[bool, typer.Option("--mock", help="Use mock data.")] = False,
) -> None:
    """List courses."""
    if not mock:
        typer.echo("TODO: real API mode is not implemented yet. Use --mock for now.")
        raise typer.Exit(code=1)

    show_mock_courses()


@auth_app.command("status")
def auth_status() -> None:
    """Show authentication status without printing secrets."""
    show_auth_status()


@license_app.command("activate")
def license_activate() -> None:
    """Activate license."""
    activate_license_interactive()


@license_app.command("status")
def license_status() -> None:
    """Show license status."""
    show_license_status()


@license_app.command("clear")
def license_clear() -> None:
    """Clear saved license."""
    clear_license_interactive()


@config_app.command("show")
def config_show() -> None:
    """Show config."""
    show_config()


@config_app.command("set-shell-user")
def config_set_shell_user() -> None:
    """Set shell user."""
    set_shell_user_interactive()


@config_app.command("set-download-dir")
def config_set_download_dir() -> None:
    """Set download directory."""
    set_download_dir_interactive()


@config_app.command("reset")
def config_reset() -> None:
    """Reset config."""
    reset_config_interactive()


@auth_app.command("import")
def auth_import() -> None:
    """Import Cookie header."""
    import_cookie_interactive()


@auth_app.command("clear")
def auth_clear() -> None:
    """Clear saved authentication data."""
    clear_auth_interactive()


@auth_app.command("login")
def auth_login() -> None:
    """Login to MOOCs with INIAD ID/password."""
    login_interactive()


@google_auth_app.command("status")
def google_auth_status() -> None:
    """Show Google session status without secrets."""
    show_google_auth_status()


@google_auth_app.command("import")
def google_auth_import(
    cookie_file: Annotated[
        Path,
        typer.Argument(help="JSON or Netscape Cookie file."),
    ],
) -> None:
    """Import a Google-only cookie file."""
    import_google_auth_file(cookie_file)


@google_auth_app.command("clear")
def google_auth_clear() -> None:
    """Clear only the saved Google session."""
    clear_google_auth_file()


@google_auth_app.command("browser")
def google_auth_browser(
    embed_url: Annotated[
        str | None,
        typer.Option(
            "--embed-url",
            help="Canonical Google Slides embed URL. Uses MOOCs when omitted.",
        ),
    ] = None,
    timeout_seconds: Annotated[
        float,
        typer.Option(
            "--timeout",
            min=1.0,
            help="Maximum browser login time in seconds.",
        ),
    ] = 300.0,
) -> None:
    """Authenticate Google Slides in a dedicated visible browser."""
    run_google_browser_auth(embed_url, timeout_seconds)


if __name__ == "__main__":
    app()
