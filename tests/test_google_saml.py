from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from moocs_cli import auth, store
from moocs_cli.google_auth import get_google_auth_status, load_google_cookies
from moocs_cli.google_saml import (
    GOOGLE_SAML_START_URL,
    GoogleSamlAuthenticationError,
    authenticate_google_saml,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "google_saml"


@pytest.fixture
def saml_pages() -> dict[str, str]:
    return {
        path.stem: path.read_text(encoding="utf-8")
        for path in FIXTURE_DIR.glob("*.html")
    }


@pytest.fixture
def isolated_sessions(monkeypatch, tmp_path: Path) -> tuple[Path, Path]:
    moocs_session = tmp_path / "session.json"
    google_session = tmp_path / "google" / "session.json"
    monkeypatch.setattr(store, "get_session_file", lambda: moocs_session)
    monkeypatch.setattr(store, "get_google_session_file", lambda: google_session)
    return moocs_session, google_session


def _saml_handler(
    pages: dict[str, str],
    requests: list[httpx.Request],
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        url = str(request.url)

        if url == GOOGLE_SAML_START_URL:
            return httpx.Response(
                302,
                request=request,
                headers={"location": "https://idp.iniad.org/auth/start"},
            )
        if url == "https://idp.iniad.org/auth/start":
            return httpx.Response(200, request=request, text=pages["signin"])
        if url == "https://idp.iniad.org/login":
            return httpx.Response(
                200,
                request=request,
                text=pages["saml_post_binding"],
            )
        if url == "https://idp.iniad.org/saml/submit":
            return httpx.Response(200, request=request, text=pages["hiddenpost"])
        if url == "https://accounts.google.com/saml/acs":
            return httpx.Response(
                200,
                request=request,
                text=pages["continue"],
                headers={
                    "set-cookie": (
                        "google_session=google-secret; Domain=.google.com; "
                        "Path=/; Secure; HttpOnly"
                    )
                },
            )
        if url == "https://accounts.google.com/continue?step=1&source=saml":
            return httpx.Response(200, request=request, text=pages["refresh"])
        if url == "https://accounts.google.com/finish":
            return httpx.Response(200, request=request, text="<html></html>")
        if url == "https://myaccount.google.com/":
            return httpx.Response(
                200,
                request=request,
                headers={"content-type": "text/html"},
                text="<html></html>",
            )

        raise AssertionError(f"unexpected test request: {request.method}")

    return httpx.MockTransport(handler)


def test_google_saml_processes_fixture_forms_in_order(
    saml_pages: dict[str, str],
) -> None:
    requests: list[httpx.Request] = []
    transport = _saml_handler(saml_pages, requests)

    with httpx.Client(
        transport=transport,
        follow_redirects=True,
    ) as client:
        authenticate_google_saml(client, "student-id", "student-password")

    assert [(request.method, str(request.url)) for request in requests] == [
        ("GET", GOOGLE_SAML_START_URL),
        ("GET", "https://idp.iniad.org/auth/start"),
        ("POST", "https://idp.iniad.org/login"),
        ("POST", "https://idp.iniad.org/saml/submit"),
        ("POST", "https://accounts.google.com/saml/acs"),
        ("GET", "https://accounts.google.com/continue?step=1&source=saml"),
        ("GET", "https://accounts.google.com/finish"),
        ("GET", "https://myaccount.google.com/"),
    ]

    signin_data = parse_qs(requests[2].content.decode())
    first_saml_data = parse_qs(requests[3].content.decode())
    hiddenpost_data = parse_qs(requests[4].content.decode())
    assert signin_data == {
        "username": ["student-id"],
        "password": ["student-password"],
    }
    assert set(first_saml_data) == {"SAMLResponse", "RelayState"}
    assert set(hiddenpost_data) == {
        "RelayState",
        "SAMLResponse",
        "trampoline",
    }


def test_google_saml_errors_do_not_expose_secrets() -> None:
    secret_password = "do-not-display-password"
    secret_saml = "do-not-display-saml"

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == GOOGLE_SAML_START_URL:
            return httpx.Response(
                200,
                request=request,
                text=(
                    '<form name="saml-post-binding" action="/saml">'
                    f'<input name="SAMLResponse" value="{secret_saml}">'
                    "</form>"
                ),
            )
        raise AssertionError("unexpected test request")

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(GoogleSamlAuthenticationError) as error_info,
    ):
        authenticate_google_saml(client, "student-id", secret_password)

    message = str(error_info.value)
    assert secret_password not in message
    assert secret_saml not in message
    assert "RelayState" not in message


def test_google_saml_rejects_non_iniad_credential_target() -> None:
    posted = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal posted
        if request.method == "POST":
            posted = True
        return httpx.Response(
            200,
            request=request,
            text='<form class="form-signin" action="https://example.com/login"></form>',
        )

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(GoogleSamlAuthenticationError, match="許可されていない"),
    ):
        authenticate_google_saml(client, "student-id", "student-password")

    assert not posted


def test_login_uses_one_cookie_jar_and_saves_scoped_sessions(
    saml_pages: dict[str, str],
    isolated_sessions: tuple[Path, Path],
) -> None:
    requests: list[httpx.Request] = []
    saml_transport = _saml_handler(saml_pages, requests)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://moocs.iniad.org/auth/iniad":
            return httpx.Response(
                200,
                request=request,
                text=(
                    '<form class="form-signin" '
                    'action="https://idp.iniad.org/moocs-login"></form>'
                ),
            )
        if url == "https://idp.iniad.org/moocs-login":
            return httpx.Response(
                200,
                request=request,
                headers={
                    "set-cookie": (
                        "moocs_session=moocs-secret; Domain=.iniad.org; Path=/; "
                        "Secure; HttpOnly"
                    )
                },
                text="<html></html>",
            )
        if url == "https://moocs.iniad.org/account":
            return httpx.Response(200, request=request, text="<html>account</html>")
        if url == "https://moocs.iniad.org/courses/2026":
            return httpx.Response(200, request=request, text="<html>courses</html>")
        return saml_transport.handle_request(request)

    status = auth.login_with_password(
        "student-id",
        "student-password",
        transport=httpx.MockTransport(handler),
    )

    assert status.configured
    moocs_session, google_session = isolated_sessions
    assert moocs_session.is_file()
    assert google_session.is_file()
    assert get_google_auth_status().last_validation == "valid"

    moocs_request = httpx.Client(cookies=auth.load_moocs_cookies()).build_request(
        "GET",
        "https://moocs.iniad.org/courses/2026",
    )
    google_request = httpx.Client(cookies=load_google_cookies()).build_request(
        "GET",
        "https://docs.google.com/presentation/d/example/embed",
    )
    assert "moocs-secret" in moocs_request.headers.get("cookie", "")
    assert "google-secret" not in moocs_request.headers.get("cookie", "")
    assert "google-secret" in google_request.headers.get("cookie", "")
    assert "moocs-secret" not in google_request.headers.get("cookie", "")

    idp_request = next(
        request
        for request in requests
        if str(request.url) == "https://idp.iniad.org/auth/start"
    )
    assert "moocs-secret" in idp_request.headers.get("cookie", "")
