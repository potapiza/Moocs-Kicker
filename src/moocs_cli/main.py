"""CLI entrypoint."""

import typer

from moocs_cli import __version__

app = typer.Typer(help="INIAD MOOCs CLI")
auth_app = typer.Typer(help="Authentication commands")
app.add_typer(auth_app, name="auth")


@app.callback()
def callback(
    version: bool = typer.Option(False, "--version", help="Show version and exit."),
) -> None:
    if version:
        typer.echo(__version__)
        raise typer.Exit


@app.command()
def shell() -> None:
    """Start the dedicated moocs shell/TUI.

    TODO: Implement Ubuntu-like custom prompt / TUI here.
    Candidate libraries:
    - rich only: simple styled REPL
    - prompt_toolkit: shell-like prompt, history, completion
    - textual: full terminal UI app
    """
    typer.echo("TODO: start moocs shell")


@app.command()
def download(mock: bool = typer.Option(False, "--mock", help="Use mock data.")) -> None:
    """Download selected material."""
    if not mock:
        typer.echo("TODO: real API mode is not implemented yet. Use --mock for now.")
        raise typer.Exit(code=1)
    typer.echo("TODO: implement mock download flow")


@app.command()
def courses(mock: bool = typer.Option(False, "--mock", help="Use mock data.")) -> None:
    """List courses."""
    if not mock:
        typer.echo("TODO: real API mode is not implemented yet. Use --mock for now.")
        raise typer.Exit(code=1)
    typer.echo("TODO: list mock courses")


@auth_app.command("status")
def auth_status() -> None:
    """Show authentication status without printing secrets."""
    typer.echo("TODO: auth status. Real API is not connected. Cookie is not configured.")
