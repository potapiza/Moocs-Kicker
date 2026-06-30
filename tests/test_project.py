from typer.testing import CliRunner

from moocs_cli.main import app


def test_version() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "0.1.0" in result.stdout


def test_auth_status_placeholder() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["auth", "status"])

    assert result.exit_code == 0
    assert "Auth Status" in result.stdout
    assert "Status:" in result.stdout
    assert "Cookie values: hidden" in result.stdout
