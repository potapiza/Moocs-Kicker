from pathlib import Path

import httpx
import pytest

from moocs_cli import download_workflow, store
from moocs_cli.api import GoogleSlidesClient, is_google_slides_embed_url
from moocs_cli.errors import (
    GoogleSlidesAuthenticationRequiredError,
    GoogleSlidesError,
    SvgNotFoundError,
)
from moocs_cli.models import Slide

FIXTURES_DIR = Path(__file__).parent / "fixtures"
EMBED_URL = "https://docs.google.com/presentation/d/e/2PACX-fixture/embed?start=false"


@pytest.fixture(autouse=True)
def isolated_google_session(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        store,
        "get_google_session_file",
        lambda: tmp_path / "google" / "session.json",
    )


def make_slide(url: str = EMBED_URL) -> Slide:
    return Slide(
        id="fixture",
        title="Fixture",
        page_id="page",
        url=url,
        content_type="text/html",
    )


@pytest.mark.parametrize(
    "url",
    [
        EMBED_URL,
        "https://docs.google.com/presentation/d/presentation_id-123/embed",
        "https://docs.google.com/presentation/d/presentation_id-123/embed/",
    ],
)
def test_accepts_canonical_google_slides_embed_urls(url: str) -> None:
    assert is_google_slides_embed_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.google.com/presentation/d/example/embed",
        "https://evil.example/presentation/d/example/embed",
        "https://docs.google.com/presentation/d/example/edit",
        "https://docs.google.com/presentation/d/example/embed#fragment",
        "https://docs.google.com:443/presentation/d/example/embed",
        "https://user@docs.google.com/presentation/d/example/embed",
    ],
)
def test_rejects_noncanonical_google_slides_embed_urls(url: str) -> None:
    assert not is_google_slides_embed_url(url)


def test_get_embed_html_uses_cookie_free_google_client() -> None:
    fixture_html = (FIXTURES_DIR / "google_slides_embed.html").read_text(encoding="utf-8")

    def embed_response(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == EMBED_URL
        assert "cookie" not in request.headers
        return httpx.Response(
            200,
            request=request,
            headers={"content-type": "text/html; charset=utf-8"},
            text=fixture_html,
        )

    client = GoogleSlidesClient()
    client.client.close()
    client.client = httpx.Client(
        follow_redirects=False,
        transport=httpx.MockTransport(embed_response),
    )

    try:
        assert client.get_embed_html(make_slide()) == fixture_html
    finally:
        client.close()


def test_extracts_inline_svg_without_fetching_external_images() -> None:
    fixture_html = (FIXTURES_DIR / "google_slides_embed.html").read_text(encoding="utf-8")

    with GoogleSlidesClient() as client:
        svg_elements = client.extract_inline_svgs(fixture_html)

    assert len(svg_elements) == 2
    assert 'id="slide-1"' in svg_elements[0]
    assert "https://example.invalid/image.png" in svg_elements[0]
    assert 'id="slide-2"' in svg_elements[1]


def test_inline_svg_zero_is_user_facing_error() -> None:
    fixture_html = (FIXTURES_DIR / "google_slides_embed_without_svg.html").read_text(
        encoding="utf-8"
    )

    with (
        GoogleSlidesClient() as client,
        pytest.raises(SvgNotFoundError, match="inline SVGが見つかりません"),
    ):
        client.extract_inline_svgs(fixture_html)


def test_get_embed_html_rejects_non_embed_url_before_request() -> None:
    with (
        GoogleSlidesClient() as client,
        pytest.raises(GoogleSlidesError, match="許可されていない"),
    ):
        client.get_embed_html(make_slide("https://docs.google.com/presentation/d/example/edit"))


def test_google_401_stops_before_svg_parsing(monkeypatch) -> None:
    svg_parser_called = False

    def unauthorized_response(request: httpx.Request) -> httpx.Response:
        assert "cookie" not in request.headers
        return httpx.Response(
            401,
            request=request,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<svg>This body must not be parsed.</svg>",
        )

    def record_svg_parser_call(_: str) -> list[str]:
        nonlocal svg_parser_called
        svg_parser_called = True
        return []

    client = GoogleSlidesClient()
    client.client.close()
    client.client = httpx.Client(
        follow_redirects=False,
        transport=httpx.MockTransport(unauthorized_response),
    )
    monkeypatch.setattr(client, "extract_inline_svgs", record_svg_parser_call)

    try:
        with pytest.raises(
            GoogleSlidesAuthenticationRequiredError,
            match="Google Slidesの認証が必要です",
        ):
            client.get_inline_svgs(make_slide())
    finally:
        client.close()

    assert not svg_parser_called


def test_google_authentication_error_is_user_facing(monkeypatch, capsys) -> None:
    def fail_workflow() -> None:
        raise GoogleSlidesAuthenticationRequiredError(
            "Google Slidesの認証が必要です。Googleログイン対応はまだ未実装です。"
        )

    monkeypatch.setattr(download_workflow, "_run_api_download", fail_workflow)

    assert download_workflow.run_api_download() is None

    output = capsys.readouterr().out
    assert "Google Slidesの認証が必要です" in output
    assert "Traceback" not in output
