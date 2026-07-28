from pathlib import Path

import httpx
import pytest

from moocs_cli import download_workflow, store
from moocs_cli import svg as svg_module
from moocs_cli.api import GoogleSlidesClient, is_google_slides_embed_url
from moocs_cli.errors import (
    GoogleSlidesAuthenticationRequiredError,
    GoogleSlidesError,
    SvgDecodeError,
    SvgLimitError,
    SvgNotFoundError,
    SvgValidationError,
)
from moocs_cli.models import Slide
from moocs_cli.svg import validate_svg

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
        "https://docs.google.com/presentation/d/e/presentation_id-123/pubembed",
        "https://docs.google.com/presentation/u/0/d/presentation_id-123/embed",
        (
            "https://docs.google.com/presentation/u/12/d/e/"
            "presentation_id-123/embed?start=false"
        ),
    ],
)
def test_accepts_canonical_google_slides_embed_urls(url: str) -> None:
    assert is_google_slides_embed_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.google.com/presentation/d/example/embed",
        "https://evil.example/presentation/d/example/embed",
        "https://docs.google.com.evil.example/presentation/d/example/embed",
        "//evil.example/presentation/d/example/embed",
        "https://docs.google.com/presentation/d/example/edit",
        "https://docs.google.com/presentation/d/example/embed#fragment",
        "https://docs.google.com:443/presentation/d/example/embed",
        "https://user@docs.google.com/presentation/d/example/embed",
        "https://user:password@docs.google.com/presentation/d/example/embed",
        "https://docs.google.com/presentation/u/not-number/d/example/embed",
        "https://docs.google.com/presentation/d/example/%65mbed",
        "https://docs.google.com/presentation/d/example%2Fother/embed",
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


def test_inline_svg_is_preferred_over_malformed_escaped_svg() -> None:
    html = (
        '<svg xmlns="http://www.w3.org/2000/svg" id="inline"></svg>'
        r"\x3csvg\x3e\q\x3c\/svg\x3e"
    )

    with GoogleSlidesClient() as client:
        result = client.extract_inline_svgs(html)

    assert len(result) == 1
    assert 'id="inline"' in result[0]


def test_extracts_escaped_svgs_in_original_order_without_deduplication() -> None:
    first = (
        r"\x3csvg xmlns=\"http:\/\/www.w3.org\/2000\/svg\" id=\"first\"\x3e"
        r"\x3ctext\x3eone\x3c\/text\x3e\x3c\/svg\x3e"
    )
    second = (
        r"\x3csvg xmlns=\"http:\/\/www.w3.org\/2000\/svg\" id=\"second\"\x3e"
        r"\x3ctext\x3etwo\x3c\/text\x3e\x3c\/svg\x3e"
    )
    html = f"<script>const slides = ['{first}', '{second}', '{second}'];</script>"

    with GoogleSlidesClient() as client:
        result = client.extract_inline_svgs(html)

    assert len(result) == 3
    assert 'id="first"' in result[0]
    assert 'id="second"' in result[1]
    assert result[1] == result[2]


def test_decodes_required_and_general_javascript_escapes() -> None:
    escaped = (
        r"\x3csvg xmlns=\"http:\/\/www.w3.org\/2000\/svg\"\x3e"
        r"\x3ctext data-value=\"line\n\u0031\"\x3evalue\x3c\/text\x3e"
        r"\x3c\/svg\x3e"
    )

    with GoogleSlidesClient() as client:
        result = client.extract_inline_svgs(escaped)

    assert result == [
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<text data-value="line\n1">value</text></svg>'
    ]


def test_malformed_javascript_escape_is_a_dedicated_error() -> None:
    escaped = r"\x3csvg\x3eprivate-marker\q\x3c\/svg\x3e"

    with (
        GoogleSlidesClient() as client,
        pytest.raises(SvgDecodeError, match="候補1") as error_info,
    ):
        client.extract_inline_svgs(escaped)

    assert "private-marker" not in str(error_info.value)


def test_missing_escaped_svg_closing_tag_is_a_dedicated_error() -> None:
    with (
        GoogleSlidesClient() as client,
        pytest.raises(SvgDecodeError, match="閉じタグ"),
    ):
        client.extract_inline_svgs(r"\x3csvg\x3e")


def test_non_svg_xml_is_rejected() -> None:
    with pytest.raises(SvgValidationError, match="ルート要素"):
        validate_svg("<root></root>", candidate_index=1)


def test_doctype_is_rejected() -> None:
    svg = (
        '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///not-read">]>'
        '<svg xmlns="http://www.w3.org/2000/svg">&xxe;</svg>'
    )

    with pytest.raises(SvgValidationError, match="DOCTYPE"):
        validate_svg(svg, candidate_index=1)


@pytest.mark.parametrize(
    "unsafe_svg",
    [
        '<svg xmlns="http://www.w3.org/2000/svg"><script /></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg"><foreignObject /></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" onload="run()" />',
        (
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<a href="java&#x73;cript:run()" /></svg>'
        ),
    ],
)
def test_unsafe_svg_content_is_rejected(unsafe_svg: str) -> None:
    with pytest.raises(SvgValidationError, match="安全ではありません"):
        validate_svg(unsafe_svg, candidate_index=1)


def test_escaped_svg_candidate_count_is_limited(monkeypatch) -> None:
    candidate = r"\x3csvg\x3e\x3c\/svg\x3e"
    monkeypatch.setattr(svg_module, "MAX_SVG_CANDIDATES", 1)

    with (
        GoogleSlidesClient() as client,
        pytest.raises(SvgLimitError, match="候補数"),
    ):
        client.extract_inline_svgs(candidate + candidate)


def test_decoded_svg_size_is_limited(monkeypatch) -> None:
    candidate = r"\x3csvg\x3e0123456789\x3c\/svg\x3e"
    monkeypatch.setattr(svg_module, "MAX_DECODED_SVG_SIZE", 10)

    with (
        GoogleSlidesClient() as client,
        pytest.raises(SvgLimitError, match="候補1"),
    ):
        client.extract_inline_svgs(candidate)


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


def test_google_login_redirect_requests_reauthentication() -> None:
    def login_redirect(request: httpx.Request) -> httpx.Response:
        if request.url.host == "docs.google.com":
            return httpx.Response(
                302,
                request=request,
                headers={
                    "location": "https://accounts.google.com/signin",
                },
            )
        return httpx.Response(
            200,
            request=request,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<html>login</html>",
        )

    client = GoogleSlidesClient()
    client.client.close()
    client.client = httpx.Client(
        follow_redirects=True,
        transport=httpx.MockTransport(login_redirect),
    )

    try:
        with pytest.raises(
            GoogleSlidesAuthenticationRequiredError,
            match="moocs auth login",
        ):
            client.get_embed_html(make_slide())
    finally:
        client.close()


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
