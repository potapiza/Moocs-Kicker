from pathlib import Path

import httpx
import pytest

from moocs_cli import auth, browser, download_workflow, store
from moocs_cli.api import GoogleSlidesClient, MoocsApiClient
from moocs_cli.errors import AuthenticationRequiredError, EmptySelectionError, NetworkError


@pytest.fixture
def session_file(monkeypatch, tmp_path: Path) -> Path:
    path = tmp_path / "session.json"
    monkeypatch.setattr(store, "get_session_file", lambda: path)
    return path


def test_save_cookies_uses_canonical_records(session_file: Path) -> None:
    auth.save_cookies({"session": "dummy"})

    data = store.load_json(session_file)

    assert "cookie_header" not in data
    assert data["cookies"] == [
        {
            "name": "session",
            "value": "dummy",
            "domain": "moocs.iniad.org",
            "path": "/",
        }
    ]


@pytest.mark.parametrize(
    "saved_data",
    [
        {"cookies": {"session": "dummy"}},
        {"cookie_header": "session=dummy"},
    ],
)
def test_load_cookie_records_accepts_legacy_formats(
    session_file: Path,
    saved_data: dict[str, object],
) -> None:
    store.save_json(session_file, saved_data)

    assert auth.load_cookie_records() == [
        {
            "name": "session",
            "value": "dummy",
            "domain": "moocs.iniad.org",
            "path": "/",
        }
    ]


def test_moocs_cookies_are_domain_scoped(session_file: Path) -> None:
    auth.save_cookies({"session": "dummy"})

    with httpx.Client(cookies=auth.load_httpx_cookies()) as client:
        moocs_request = client.build_request("GET", "https://moocs.iniad.org/courses/2026")
        google_request = client.build_request(
            "GET",
            "https://docs.google.com/presentation/d/example/embed",
        )

    assert "cookie" in moocs_request.headers
    assert "cookie" not in google_request.headers


def test_google_client_starts_without_moocs_cookies(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        store,
        "get_google_session_file",
        lambda: tmp_path / "google" / "session.json",
    )
    with GoogleSlidesClient() as client:
        request = client.client.build_request(
            "GET",
            "https://docs.google.com/presentation/d/example/embed",
        )

    assert "cookie" not in request.headers


def test_moocs_client_requires_login(session_file: Path) -> None:
    assert not session_file.exists()

    with pytest.raises(AuthenticationRequiredError, match="ログインしていません"):
        MoocsApiClient()


def test_moocs_client_converts_network_failure(session_file: Path) -> None:
    auth.save_cookies({"session": "dummy"})
    client = MoocsApiClient()

    def fail_request(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection failed", request=request)

    client.client.close()
    client.client = httpx.Client(
        base_url=client.base_url,
        transport=httpx.MockTransport(fail_request),
    )

    try:
        with pytest.raises(NetworkError, match="通信に失敗"):
            client.get_courses(2026)
    finally:
        client.close()


def test_moocs_client_detects_login_page(session_file: Path) -> None:
    auth.save_cookies({"session": "dummy"})
    client = MoocsApiClient()

    def login_page(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            request=request,
            headers={"content-type": "text/html"},
            text='<form class="form-signin"></form>',
        )

    client.client.close()
    client.client = httpx.Client(
        base_url=client.base_url,
        transport=httpx.MockTransport(login_page),
    )

    try:
        with pytest.raises(AuthenticationRequiredError, match="再ログイン"):
            client.get_courses(2026)
    finally:
        client.close()


@pytest.mark.parametrize(
    ("selector", "message"),
    [
        (browser.select_year, "年度"),
        (browser.select_course, "授業"),
        (browser.select_lecture, "講義"),
        (browser.select_page, "ページ"),
        (browser.select_slide, "Google Slides"),
    ],
)
def test_empty_selection_is_user_facing(selector, message: str) -> None:
    with pytest.raises(EmptySelectionError, match=message):
        selector([])


def test_api_workflow_prints_user_facing_error_without_traceback(monkeypatch, capsys) -> None:
    def fail_workflow() -> None:
        raise NetworkError("通信に失敗しました。")

    monkeypatch.setattr(download_workflow, "_run_api_download", fail_workflow)

    assert download_workflow.run_api_download() is None

    output = capsys.readouterr().out
    assert "通信に失敗しました。" in output
    assert "Traceback" not in output
