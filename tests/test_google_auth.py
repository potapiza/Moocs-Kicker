import json
import time
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from moocs_cli import auth, google_auth, store
from moocs_cli.api import GoogleSlidesClient
from moocs_cli.errors import GoogleSessionFormatError
from moocs_cli.google_auth import (
    GoogleCookieRecord,
    clear_google_auth,
    get_google_auth_status,
    import_google_cookie_file,
    load_google_cookies,
    save_google_cookie_records,
)
from moocs_cli.main import app


@pytest.fixture(autouse=True)
def isolated_sessions(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    moocs_session = tmp_path / "session.json"
    google_session = tmp_path / "google" / "session.json"
    monkeypatch.setattr(store, "get_session_file", lambda: moocs_session)
    monkeypatch.setattr(store, "get_google_session_file", lambda: google_session)
    return moocs_session, google_session


def google_record(
    *,
    domain: str = ".google.com",
    expires_at: float | None = None,
    name: str = "google_session",
    value: str = "google_secret_value",
) -> GoogleCookieRecord:
    return GoogleCookieRecord(
        name=name,
        value=value,
        domain=domain,
        path="/",
        expires_at=expires_at,
        secure=True,
        http_only=True,
    )


def google_json(records: list[GoogleCookieRecord]) -> str:
    return json.dumps(
        {
            "schema_version": 1,
            "provider": "google",
            "saved_at": "2026-01-01T00:00:00+00:00",
            "cookies": [
                {
                    "name": record.name,
                    "value": record.value,
                    "domain": record.domain,
                    "path": record.path,
                    "expires_at": record.expires_at,
                    "secure": record.secure,
                    "http_only": record.http_only,
                }
                for record in records
            ],
        }
    )


def test_moocs_and_google_sessions_are_separate(
    isolated_sessions: tuple[Path, Path],
) -> None:
    moocs_session, google_session = isolated_sessions

    auth.save_cookies({"moocs_session": "moocs_secret_value"})
    save_google_cookie_records([google_record()])

    assert moocs_session.is_file()
    assert google_session.is_file()
    assert moocs_session != google_session
    assert auth.load_moocs_cookies()
    assert load_google_cookies()


def test_non_google_domain_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "cookies.json"
    source.write_text(
        google_json([google_record(domain=".example.com")]),
        encoding="utf-8",
    )

    with pytest.raises(GoogleSessionFormatError, match="Google以外のドメイン"):
        import_google_cookie_file(source)

    assert not store.get_google_session_file().exists()


def test_expired_cookies_are_excluded() -> None:
    now = time.time()
    save_google_cookie_records(
        [
            google_record(name="expired", value="expired_value", expires_at=now - 60),
            google_record(name="valid", value="valid_value", expires_at=now + 3600),
            google_record(name="session", value="session_value"),
        ]
    )

    cookies = load_google_cookies()
    request = httpx.Client(cookies=cookies).build_request(
        "GET",
        "https://docs.google.com/presentation/d/example/embed",
    )
    status = get_google_auth_status()

    assert "expired_value" not in request.headers.get("cookie", "")
    assert status.valid_cookie_count == 2
    assert status.nearest_expiry is not None


def test_status_does_not_display_secrets() -> None:
    save_google_cookie_records(
        [
            google_record(
                name="private_cookie_name",
                value="private_cookie_value",
            )
        ]
    )

    result = CliRunner().invoke(app, ["google-auth", "status"])

    assert result.exit_code == 0
    assert "設定済み" in result.stdout
    assert "有効なCookie件数" in result.stdout
    assert "private_cookie_name" not in result.stdout
    assert "private_cookie_value" not in result.stdout


def test_json_import_succeeds_without_displaying_cookie(tmp_path: Path) -> None:
    source = tmp_path / "cookies.json"
    source.write_text(google_json([google_record()]), encoding="utf-8")

    result = CliRunner().invoke(app, ["google-auth", "import", str(source)])

    assert result.exit_code == 0
    assert "Googleセッションを保存しました" in result.stdout
    assert "google_session" not in result.stdout
    assert "google_secret_value" not in result.stdout
    assert source.exists()
    assert get_google_auth_status().valid_cookie_count == 1


def test_saved_google_session_has_canonical_schema() -> None:
    save_google_cookie_records([google_record()])

    data = json.loads(store.get_google_session_file().read_text(encoding="utf-8"))
    record = data["cookies"][0]

    assert data["schema_version"] == 1
    assert data["provider"] == "google"
    assert isinstance(data["saved_at"], str)
    assert set(record) == {
        "name",
        "value",
        "domain",
        "path",
        "expires_at",
        "secure",
        "http_only",
    }


def test_netscape_import_succeeds(tmp_path: Path) -> None:
    source = tmp_path / "cookies.txt"
    source.write_text(
        "\n".join(
            [
                "# Netscape HTTP Cookie File",
                "#HttpOnly_.google.com\tTRUE\t/\tTRUE\t0\tgoogle_session\tsecret_value",
            ]
        ),
        encoding="utf-8",
    )

    status = import_google_cookie_file(source)

    assert status.valid_cookie_count == 1
    assert source.exists()


@pytest.mark.parametrize(
    "content",
    [
        "google_session=secret_value",
        json.dumps(
            {
                "schema_version": 1,
                "provider": "google",
                "cookies": [
                    {
                        "name": "missing_domain",
                        "value": "secret_value",
                    }
                ],
            }
        ),
    ],
)
def test_invalid_import_is_user_facing_and_not_saved(
    tmp_path: Path,
    content: str,
) -> None:
    source = tmp_path / "invalid.txt"
    source.write_text(content, encoding="utf-8")

    result = CliRunner().invoke(app, ["google-auth", "import", str(source)])

    assert result.exit_code == 0
    assert "Cookie" in result.stdout
    assert "secret_value" not in result.stdout
    assert not store.get_google_session_file().exists()


def test_clear_does_not_change_moocs_session(
    isolated_sessions: tuple[Path, Path],
) -> None:
    moocs_session, google_session = isolated_sessions
    auth.save_cookies({"moocs_session": "moocs_secret_value"})
    save_google_cookie_records([google_record()])
    moocs_before = moocs_session.read_bytes()

    clear_google_auth()

    assert not google_session.exists()
    assert moocs_session.read_bytes() == moocs_before
    assert auth.has_cookies()


def test_clear_is_safe_when_google_session_is_missing() -> None:
    clear_google_auth()
    clear_google_auth()

    assert not store.get_google_session_file().exists()


def test_google_slides_client_never_receives_moocs_cookie() -> None:
    auth.save_cookies({"moocs_session": "moocs_secret_value"})
    save_google_cookie_records([google_record()])

    with GoogleSlidesClient() as client:
        request = client.client.build_request(
            "GET",
            "https://docs.google.com/presentation/d/example/embed",
        )

    cookie_header = request.headers.get("cookie", "")
    assert "google_secret_value" in cookie_header
    assert "moocs_secret_value" not in cookie_header


def test_moocs_client_cookie_jar_never_receives_google_cookie() -> None:
    auth.save_cookies({"moocs_session": "moocs_secret_value"})
    save_google_cookie_records([google_record()])

    with httpx.Client(cookies=auth.load_moocs_cookies()) as client:
        request = client.build_request("GET", "https://moocs.iniad.org/courses/2026")

    cookie_header = request.headers.get("cookie", "")
    assert "moocs_secret_value" in cookie_header
    assert "google_secret_value" not in cookie_header


def test_permission_failure_does_not_save_session(monkeypatch) -> None:
    def deny_permissions(*_: object) -> None:
        raise PermissionError

    monkeypatch.setattr(google_auth.os, "chmod", deny_permissions)

    with pytest.raises(google_auth.GoogleSessionPermissionError):
        save_google_cookie_records([google_record()])

    google_session = store.get_google_session_file()
    assert not google_session.exists()
    assert not list(google_session.parent.glob(".session.*.tmp"))


def test_google_session_paths_are_explicitly_ignored() -> None:
    gitignore = (Path(__file__).parents[1] / ".gitignore").read_text(encoding="utf-8")

    assert "google/session.json" in gitignore
    assert "google/.session.*.tmp" in gitignore
