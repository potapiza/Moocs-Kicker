import base64
from xml.etree import ElementTree

import httpx
import pytest

from moocs_cli.errors import (
    ExternalImageLimitError,
    ExternalImageNetworkError,
    ExternalImageResponseError,
    ExternalImageUrlError,
)
from moocs_cli.image_embed import ExternalImageEmbedder

IMAGE_URL = "https://lh3.googleusercontent.com/image.png"
SECOND_IMAGE_URL = "https://www.gstatic.com/image-two.jpg"
PUBLIC_IP = "8.8.8.8"
SVG_NAMESPACE = "http://www.w3.org/2000/svg"
XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"


def svg_with_images(images: str) -> str:
    return (
        f'<svg xmlns="{SVG_NAMESPACE}" xmlns:xlink="{XLINK_NAMESPACE}">'
        f"{images}</svg>"
    )


def make_embedder(
    handler,
    *,
    resolver=None,
    pin_resolved_ip: bool = False,
    **kwargs,
) -> ExternalImageEmbedder:
    return ExternalImageEmbedder(
        transport=httpx.MockTransport(handler),
        resolver=resolver or (lambda _host, _port: [PUBLIC_IP]),
        pin_resolved_ip=pin_resolved_ip,
        **kwargs,
    )


def image_response(
    request: httpx.Request,
    content: bytes = b"png-bytes",
    content_type: str = "image/png",
) -> httpx.Response:
    return httpx.Response(
        200,
        request=request,
        headers={"content-type": content_type},
        content=content,
    )


def test_embeds_href_external_image() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return image_response(request)

    with make_embedder(handler) as embedder:
        result = embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )

    expected = base64.b64encode(b"png-bytes").decode("ascii")
    root = ElementTree.fromstring(result.svgs[0])
    image = next(iter(root))
    assert image.get("href") == f"data:image/png;base64,{expected}"
    assert result.stats.replacement_count == 1


def test_embeds_xlink_href_external_image_and_preserves_namespace() -> None:
    with make_embedder(image_response) as embedder:
        result = embedder.embed_svgs(
            [svg_with_images(f'<image xlink:href="{IMAGE_URL}" />')]
        )

    assert f'xmlns:xlink="{XLINK_NAMESPACE}"' in result.svgs[0]
    root = ElementTree.fromstring(result.svgs[0])
    image = next(iter(root))
    assert image.get(f"{{{XLINK_NAMESPACE}}}href", "").startswith(
        "data:image/png;base64,"
    )


def test_data_fragment_and_relative_references_are_not_fetched() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        raise AssertionError("no request expected")

    svg = svg_with_images(
        '<image href="data:image/png;base64,AA==" />'
        '<image href="#existing-image" />'
        '<image href="../relative.png" />'
    )
    with make_embedder(handler) as embedder:
        result = embedder.embed_svgs([svg])

    assert request_count == 0
    assert result.stats.external_reference_count == 0
    assert result.stats.replacement_count == 0


def test_same_url_is_fetched_once_and_reused() -> None:
    request_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return image_response(request)

    svg = svg_with_images(
        f'<image href="{IMAGE_URL}" /><image href="{IMAGE_URL}" />'
    )
    with make_embedder(handler) as embedder:
        result = embedder.embed_svgs([svg])

    assert request_count == 1
    assert result.stats.external_reference_count == 2
    assert result.stats.unique_url_count == 1
    assert result.stats.replacement_count == 2


@pytest.mark.parametrize("content_type", ["text/html", "image/svg+xml"])
def test_rejects_non_raster_response(content_type: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return image_response(request, content_type=content_type)

    with (
        make_embedder(handler) as embedder,
        pytest.raises(ExternalImageResponseError, match="Content-Type"),
    ):
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )


def test_response_size_is_checked_while_reading() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return image_response(request, content=b"123456")

    with (
        make_embedder(handler, max_response_size=5) as embedder,
        pytest.raises(ExternalImageLimitError, match="サイズ"),
    ):
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )


def test_timeout_is_converted_to_dedicated_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with (
        make_embedder(handler) as embedder,
        pytest.raises(ExternalImageNetworkError, match="タイムアウト"),
    ):
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )


def test_redirect_destination_is_resolved_and_revalidated() -> None:
    request_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(
            302,
            request=request,
            headers={
                "location": "https://redirect.googleusercontent.com/private.png"
            },
        )

    def resolver(host: str, _port: int) -> list[str]:
        if host == "redirect.googleusercontent.com":
            return ["10.0.0.1"]
        return [PUBLIC_IP]

    with (
        make_embedder(handler, resolver=resolver) as embedder,
        pytest.raises(ExternalImageUrlError, match="接続先IP"),
    ):
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )

    assert request_count == 1


def test_allows_validated_google_usercontent_redirect() -> None:
    redirect_url = "https://work.fife.usercontent.google.com/image.png"
    request_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if str(request.url) == IMAGE_URL:
            return httpx.Response(
                302,
                request=request,
                headers={"location": redirect_url},
            )
        assert str(request.url) == redirect_url
        return image_response(request)

    with make_embedder(handler) as embedder:
        result = embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )

    assert request_count == 2
    assert result.stats.replacement_count == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://localhost/image.png",
        "https://127.0.0.1/image.png",
        "https://user:password@lh3.googleusercontent.com/image.png",
        "http://lh3.googleusercontent.com/image.png",
    ],
)
def test_rejects_unsafe_image_urls(url: str) -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        raise AssertionError("no request expected")

    with (
        make_embedder(handler) as embedder,
        pytest.raises(ExternalImageUrlError, match="許可されていない"),
    ):
        embedder.embed_svgs([svg_with_images(f'<image href="{url}" />')])

    assert request_count == 0


def test_rejects_private_resolved_ip() -> None:
    with (
        make_embedder(
            image_response,
            resolver=lambda _host, _port: ["192.168.1.10"],
        ) as embedder,
        pytest.raises(ExternalImageUrlError, match="接続先IP"),
    ):
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )


def test_image_client_does_not_send_cookie_or_authorization() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "cookie" not in request.headers
        assert "authorization" not in request.headers
        return image_response(request)

    with make_embedder(handler) as embedder:
        embedder.client.cookies.set(
            "secret",
            "cookie-value",
            domain=".googleusercontent.com",
        )
        embedder.client.headers["Authorization"] = "Bearer secret"
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )


def test_only_domain_applicable_google_cookie_is_forwarded() -> None:
    google_cookies = httpx.Cookies()
    google_cookies.set(
        "google_session",
        "google-cookie",
        domain=".google.com",
        path="/",
    )
    google_cookies.set(
        "unrelated_session",
        "unrelated-cookie",
        domain=".example.com",
        path="/",
    )
    target_url = "https://work.fife.usercontent.google.com/image.png"

    def handler(request: httpx.Request) -> httpx.Response:
        cookie_header = request.headers.get("cookie", "")
        assert "google-cookie" in cookie_header
        assert "unrelated-cookie" not in cookie_header
        return image_response(request)

    with ExternalImageEmbedder(
        transport=httpx.MockTransport(handler),
        resolver=lambda _host, _port: [PUBLIC_IP],
        pin_resolved_ip=False,
        google_cookies=google_cookies,
    ) as embedder:
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{target_url}" />')]
        )


def test_multiple_images_keep_element_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == IMAGE_URL:
            return image_response(request, content=b"first")
        return image_response(
            request,
            content=b"second",
            content_type="image/jpeg",
        )

    svg = svg_with_images(
        f'<image id="first" href="{IMAGE_URL}" />'
        f'<image id="second" href="{SECOND_IMAGE_URL}" />'
    )
    with make_embedder(handler) as embedder:
        result = embedder.embed_svgs([svg])

    root = ElementTree.fromstring(result.svgs[0])
    images = list(root)
    assert [image.get("id") for image in images] == ["first", "second"]
    assert base64.b64encode(b"first").decode("ascii") in images[0].get(
        "href", ""
    )
    assert base64.b64encode(b"second").decode("ascii") in images[1].get(
        "href", ""
    )


def test_production_request_is_pinned_to_validated_ip() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == PUBLIC_IP
        assert request.headers["host"] == "lh3.googleusercontent.com"
        assert request.extensions["sni_hostname"] == "lh3.googleusercontent.com"
        return image_response(request)

    with make_embedder(handler, pin_resolved_ip=True) as embedder:
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{IMAGE_URL}" />')]
        )


def test_image_count_limit_is_enforced_before_requests() -> None:
    request_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        raise AssertionError("no request expected")

    svg = svg_with_images(
        f'<image href="{IMAGE_URL}" />'
        f'<image href="{SECOND_IMAGE_URL}" />'
    )
    with (
        make_embedder(handler, max_images=1) as embedder,
        pytest.raises(ExternalImageLimitError, match="参照数"),
    ):
        embedder.embed_svgs([svg])

    assert request_count == 0


def test_error_does_not_include_url_path_or_query() -> None:
    secret_url = (
        "https://lh3.googleusercontent.com/private-path.png?token=secret"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            request=request,
            headers={"content-type": "text/plain"},
        )

    with (
        make_embedder(handler) as embedder,
        pytest.raises(ExternalImageResponseError) as error_info,
    ):
        embedder.embed_svgs(
            [svg_with_images(f'<image href="{secret_url}" />')]
        )

    message = str(error_info.value)
    assert "lh3.googleusercontent.com" in message
    assert "private-path" not in message
    assert "secret" not in message
