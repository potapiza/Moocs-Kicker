"""Dedicated interactive shell for Moocs CLI."""

from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from rich.console import Console
from rich.panel import Panel

from moocs_cli import __version__, store
from moocs_cli.auth_workflow import show_auth_status
from moocs_cli.courses_workflow import show_mock_courses
from moocs_cli.download_workflow import run_mock_download
from moocs_cli.license import get_license_status
from moocs_cli.license_workflow import show_license_status

console = Console()

COMMANDS = [
    "help",
    "version",
    "courses",
    "download",
    "auth status",
    "license status",
    "store path",
    "clear",
    "exit",
    "quit",
]


def get_shell_user() -> str:
    """Return shell display user."""
    return "TA PO"


def get_prompt_dir() -> Path:
    """Return directory shown in prompt."""
    return Path.home() / "Downloads"


def get_short_path(path: Path) -> str:
    """Return short path for prompt."""
    home = Path.home()
    path_text = str(path)
    home_text = str(home)

    if path_text.startswith(home_text):
        return "~" + path_text[len(home_text) :]

    return path_text


def build_prompt() -> HTML:
    """Build shell prompt."""
    user = get_shell_user()
    current_dir = get_short_path(get_prompt_dir())

    return HTML(
        f"<ansigreen>{user}@moocs</ansigreen> "
        f"<ansiblue>{current_dir}</ansiblue>\n"
        f"<ansiyellow>$</ansiyellow> "
    )


def create_key_bindings() -> KeyBindings:
    """Create shell key bindings."""
    bindings = KeyBindings()

    @bindings.add("c-l")
    def _(event) -> None:  # noqa: ANN001
        console.clear()

    return bindings


def get_history_file() -> Path:
    """Return shell history file path."""
    return store.ensure_data_dir() / "shell_history.txt"


def print_banner() -> None:
    """Print shell banner."""
    status = get_license_status()
    license_text = "Active" if status.active else "Inactive"

    console.print(
        Panel(
            "\n".join(
                [
                    f"[bold cyan]MOOCS CLI[/bold cyan] [dim]v{__version__}[/dim]",
                    "",
                    f"License : {license_text}",
                    "Mode    : Mock",
                    "",
                    "Type [bold]help[/bold] to show commands.",
                    "Type [bold]exit[/bold] to quit.",
                ]
            ),
            title="MOOCS SHELL",
        )
    )


def print_help() -> None:
    """Print shell help."""
    console.print(
        """
[bold]Commands[/bold]

  [cyan]help[/cyan]             Show this help
  [cyan]version[/cyan]          Show version
  [cyan]courses[/cyan]          Show mock courses
  [cyan]download[/cyan]         Run mock download flow
  [cyan]auth status[/cyan]      Show auth status
  [cyan]license status[/cyan]   Show license status
  [cyan]store path[/cyan]       Show app storage directory
  [cyan]clear[/cyan]            Clear screen
  [cyan]exit[/cyan]             Exit shell
"""
    )


def handle_command(command: str) -> bool:
    """Handle a shell command.

    Returns False when shell should exit.
    """
    normalized = command.strip().lower()

    if not normalized:
        return True

    if normalized in {"exit", "quit"}:
        console.print("[yellow]Bye.[/yellow]")
        return False

    if normalized == "help":
        print_help()
        return True

    if normalized == "version":
        console.print(f"moocs-cli {__version__}")
        return True

    if normalized == "courses":
        show_mock_courses()
        return True

    if normalized == "download":
        run_mock_download()
        return True

    if normalized == "auth status":
        show_auth_status()
        return True

    if normalized == "license status":
        show_license_status()
        return True

    if normalized == "store path":
        console.print(store.get_data_dir())
        return True

    if normalized == "clear":
        console.clear()
        return True

    console.print(f"[red]Unknown command:[/red] {command}")
    console.print("Type [bold]help[/bold] to show available commands.")
    return True


def start_shell() -> None:
    """Start interactive shell."""
    completer = WordCompleter(COMMANDS, ignore_case=True)
    history = FileHistory(str(get_history_file()))
    key_bindings = create_key_bindings()

    session = PromptSession(
        completer=completer,
        history=history,
        key_bindings=key_bindings,
    )

    print_banner()

    while True:
        try:
            command = session.prompt(build_prompt())
        except (KeyboardInterrupt, EOFError):
            console.print()
            console.print("[yellow]Bye.[/yellow]")
            break

        should_continue = handle_command(command)

        if not should_continue:
            break