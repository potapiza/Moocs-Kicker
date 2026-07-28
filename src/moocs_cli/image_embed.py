"""Safely fetch and embed external raster images referenced by SVG."""

import base64
import io
import ipaddress
import re
import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx

from moocs_cli.errors import (
    ExternalImageLimitError,
    ExternalImageNetworkError,
    ExternalImageResponseError,
    ExternalImageUrlError,
)
from moocs_cli.svg import validate_svg

XLINK_NAMESPACE = "http://www.w3.org/1999/xlink"
XLINK_HREF = f"{{{XLINK_NAMESPACE}}}href"
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
ALLOWED_IMAGE_HOST_SUFFIXES = (
    ".googleusercontent.com",
    ".usercontent.google.com",
    ".gstatic.com",
    ".ggpht.com",
)
ALLOWED_IMAGE_HOSTS = {
    "googleusercontent.com",
    "usercontent.google.com",
    "gstatic.com",
    "ggpht.com",
    "docs.google.com",
}
MIME_TYPE_PATTERN = re.compile(r"^image/[a-z0-9!#$&^_.+-]+$")
MAX_EXTERNAL_IMAGES = 200
MAX_IMAGE_RESPONSE_SIZE = 20 * 1024 * 1024
MAX_IMAGE_REDIRECTS = 5
DEFAULT_IMAGE_TIMEOUT = 15.0

Resolver = Callable[[str, int], Sequence[str]]


@dataclass(frozen=True)
class ImageEmbeddingStats:
    """Secret-free counters for an image embedding operation."""

    svg_count: int
    external_reference_count: int
    unique_url_count: int
    replacement_count: int


@dataclass(frozen=True)
class ImageEmbeddingResult:
    """Embedded SVG strings and their non-sensitive counters."""

    svgs: list[str]
    stats: ImageEmbeddingStats


@dataclass(frozen=True)
class _ImageReference:
    element: ElementTree.Element
    attribute_name: str
    url: str
    image_index: int


class ExternalImageEmbedder:
    """Embed external raster images using a cookie-free HTTP client."""

    def __init__(
        self,
        *,
        timeout: float = DEFAULT_IMAGE_TIMEOUT,
        max_images: int = MAX_EXTERNAL_IMAGES,
        max_response_size: int = MAX_IMAGE_RESPONSE_SIZE,
        max_redirects: int = MAX_IMAGE_REDIRECTS,
        resolver: Resolver | None = None,
        transport: httpx.BaseTransport | None = None,
        pin_resolved_ip: bool = True,
        google_cookies: httpx.Cookies | None = None,
    ) -> None:
        self.timeout = timeout
        self.max_images = max_images
        self.max_response_size = max_response_size
        self.max_redirects = max_redirects
        self.resolver = resolver or _resolve_host
        self.pin_resolved_ip = pin_resolved_ip
        self.google_cookies = httpx.Cookies(google_cookies)
        self.client = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
            limits=httpx.Limits(max_keepalive_connections=0),
            headers={
                "Accept": "image/*",
                "User-Agent": "Mozilla/5.0 moocs-cli/0.1.0",
            },
        )
        self._data_uri_cache: dict[str, str] = {}

    def close(self) -> None:
        """Close the isolated image HTTP client."""
        self.client.close()

    def __enter__(self) -> "ExternalImageEmbedder":
        """Enter context manager."""
        return self

    def __exit__(self, *_: object) -> None:
        """Exit context manager."""
        self.close()

    def embed_svgs(self, svgs: list[str]) -> ImageEmbeddingResult:
        """Embed all eligible external images, stopping on the first failure."""
        parsed_svgs: list[ElementTree.Element] = []
        references_by_svg: list[list[_ImageReference]] = []
        external_reference_count = 0

        for svg_index, svg in enumerate(svgs, start=1):
            validate_svg(svg, candidate_index=svg_index)
            root = _parse_validated_svg(svg)
            references = _collect_image_references(root)
            external_reference_count += len(references)
            if external_reference_count > self.max_images:
                raise ExternalImageLimitError(
                    "SVG内の外部画像参照数が上限を超えています。"
                )
            parsed_svgs.append(root)
            references_by_svg.append(references)

        replacement_count = 0
        unique_urls: set[str] = set()
        for svg_index, references in enumerate(references_by_svg, start=1):
            for reference in references:
                unique_urls.add(reference.url)
                data_uri = self._data_uri_cache.get(reference.url)
                if data_uri is None:
                    data_uri = self._fetch_as_data_uri(
                        reference.url,
                        svg_index=svg_index,
                        image_index=reference.image_index,
                    )
                    self._data_uri_cache[reference.url] = data_uri
                reference.element.set(reference.attribute_name, data_uri)
                replacement_count += 1

        embedded_svgs = [
            ElementTree.tostring(root, encoding="unicode")
            for root in parsed_svgs
        ]
        return ImageEmbeddingResult(
            svgs=embedded_svgs,
            stats=ImageEmbeddingStats(
                svg_count=len(svgs),
                external_reference_count=external_reference_count,
                unique_url_count=len(unique_urls),
                replacement_count=replacement_count,
            ),
        )

    def fetch_url_as_data_uri(
        self,
        url: str,
        *,
        svg_index: int,
        image_index: int,
    ) -> str:
        """Fetch one image URL, using the same cache as SVG embedding."""
        data_uri = self._data_uri_cache.get(url)
        if data_uri is None:
            data_uri = self._fetch_as_data_uri(
                url,
                svg_index=svg_index,
                image_index=image_index,
            )
            self._data_uri_cache[url] = data_uri
        return data_uri

    def _fetch_as_data_uri(
        self,
        url: str,
        *,
        svg_index: int,
        image_index: int,
    ) -> str:
        current_url = url

        try:
            for redirect_count in range(self.max_redirects + 1):
                target = _validate_and_resolve_url(
                    current_url,
                    resolver=self.resolver,
                    svg_index=svg_index,
                    image_index=image_index,
                )
                response = self._send_request(target)

                if response.status_code in REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    response.close()
                    if not location:
                        raise _response_error(
                            svg_index,
                            image_index,
                            target.host,
                            "リダイレクト先がありません。",
                        )
                    if redirect_count >= self.max_redirects:
                        raise ExternalImageLimitError(
                            _error_prefix(svg_index, image_index, target.host)
                            + "リダイレクト回数が上限を超えています。"
                        )
                    current_url = urljoin(current_url, location)
                    continue

                try:
                    if not 200 <= response.status_code < 300:
                        raise _response_error(
                            svg_index,
                            image_index,
                            target.host,
                            f"HTTP {response.status_code}を受信しました。",
                        )
                    mime_type = _require_image_content_type(
                        response,
                        svg_index=svg_index,
                        image_index=image_index,
                        host=target.host,
                    )
                    image_bytes = self._read_limited_response(
                        response,
                        svg_index=svg_index,
                        image_index=image_index,
                        host=target.host,
                    )
                finally:
                    response.close()

                encoded = base64.b64encode(image_bytes).decode("ascii")
                return f"data:{mime_type};base64,{encoded}"
        except (
            ExternalImageLimitError,
            ExternalImageResponseError,
            ExternalImageUrlError,
        ):
            raise
        except httpx.TimeoutException as error:
            host = _safe_host(current_url)
            raise ExternalImageNetworkError(
                _error_prefix(svg_index, image_index, host)
                + "画像取得がタイムアウトしました。"
            ) from error
        except httpx.RequestError as error:
            host = _safe_host(current_url)
            raise ExternalImageNetworkError(
                _error_prefix(svg_index, image_index, host)
                + "画像取得に失敗しました。"
            ) from error

        raise ExternalImageLimitError(
            _error_prefix(svg_index, image_index, _safe_host(current_url))
            + "リダイレクト回数が上限を超えています。"
        )

    def _send_request(self, target: "_ResolvedTarget") -> httpx.Response:
        request_url = target.url
        headers = {"Host": target.host}
        logical_request = httpx.Request("GET", target.url)
        self.google_cookies.set_cookie_header(logical_request)
        cookie_header = logical_request.headers.get("cookie")
        if cookie_header is not None:
            headers["Cookie"] = cookie_header
        if self.pin_resolved_ip:
            request_url = _url_with_ip(target.url, target.ip)

        request = self.client.build_request("GET", request_url, headers=headers)
        request.headers.pop("cookie", None)
        if cookie_header is not None:
            request.headers["Cookie"] = cookie_header
        request.headers.pop("authorization", None)
        if self.pin_resolved_ip:
            request.extensions["sni_hostname"] = target.host
        return self.client.send(request, stream=True)

    def _read_limited_response(
        self,
        response: httpx.Response,
        *,
        svg_index: int,
        image_index: int,
        host: str,
    ) -> bytes:
        content_length = response.headers.get("content-length")
        if content_length is not None:
            try:
                declared_size = int(content_length)
            except ValueError as error:
                raise _response_error(
                    svg_index,
                    image_index,
                    host,
                    "Content-Lengthが不正です。",
                ) from error
            if declared_size < 0 or declared_size > self.max_response_size:
                raise ExternalImageLimitError(
                    _error_prefix(svg_index, image_index, host)
                    + "画像サイズが上限を超えています。"
                )

        chunks: list[bytes] = []
        received_size = 0
        for chunk in response.iter_bytes():
            received_size += len(chunk)
            if received_size > self.max_response_size:
                raise ExternalImageLimitError(
                    _error_prefix(svg_index, image_index, host)
                    + "画像サイズが上限を超えています。"
                )
            chunks.append(chunk)
        return b"".join(chunks)


@dataclass(frozen=True)
class _ResolvedTarget:
    url: str
    host: str
    ip: str


def _validate_and_resolve_url(
    url: str,
    *,
    resolver: Resolver,
    svg_index: int,
    image_index: int,
) -> _ResolvedTarget:
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError as error:
        raise ExternalImageUrlError(
            _error_prefix(svg_index, image_index, None)
            + "画像URLが不正です。"
        ) from error

    host = parsed.hostname
    if (
        parsed.scheme != "https"
        or host is None
        or parsed.username is not None
        or parsed.password is not None
        or port not in {None, 443}
        or parsed.fragment
        or not _is_allowed_image_host(host)
    ):
        raise ExternalImageUrlError(
            _error_prefix(svg_index, image_index, host)
            + "許可されていない画像URLです。"
        )

    try:
        resolved_ips = list(dict.fromkeys(resolver(host, 443)))
    except OSError as error:
        raise ExternalImageNetworkError(
            _error_prefix(svg_index, image_index, host)
            + "画像ホストを解決できませんでした。"
        ) from error
    if not resolved_ips:
        raise ExternalImageNetworkError(
            _error_prefix(svg_index, image_index, host)
            + "画像ホストを解決できませんでした。"
        )

    for resolved_ip in resolved_ips:
        try:
            address = ipaddress.ip_address(resolved_ip)
        except ValueError as error:
            raise ExternalImageUrlError(
                _error_prefix(svg_index, image_index, host)
                + "接続先IPが不正です。"
            ) from error
        if not address.is_global:
            raise ExternalImageUrlError(
                _error_prefix(svg_index, image_index, host)
                + "接続先IPが許可されていません。"
            )

    return _ResolvedTarget(url=url, host=host.lower(), ip=resolved_ips[0])


def _collect_image_references(
    root: ElementTree.Element,
) -> list[_ImageReference]:
    references: list[_ImageReference] = []
    image_index = 0

    for element in root.iter():
        if _local_name(element.tag).lower() != "image":
            continue
        image_index += 1
        for attribute_name in ("href", XLINK_HREF):
            value = element.get(attribute_name)
            if value is None or not _is_external_image_reference(value):
                continue
            references.append(
                _ImageReference(
                    element=element,
                    attribute_name=attribute_name,
                    url=value,
                    image_index=image_index,
                )
            )
    return references


def _is_external_image_reference(value: str) -> bool:
    try:
        scheme = urlsplit(value).scheme.lower()
    except ValueError:
        return False
    return scheme in {"http", "https"}


def _parse_validated_svg(svg: str) -> ElementTree.Element:
    for _, namespace in ElementTree.iterparse(
        io.StringIO(svg),
        events=("start-ns",),
    ):
        prefix, uri = namespace
        ElementTree.register_namespace(prefix or "", uri)
    return ElementTree.fromstring(svg)


def _require_image_content_type(
    response: httpx.Response,
    *,
    svg_index: int,
    image_index: int,
    host: str,
) -> str:
    mime_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if (
        MIME_TYPE_PATTERN.fullmatch(mime_type) is None
        or "svg" in mime_type
    ):
        raise _response_error(
            svg_index,
            image_index,
            host,
            "画像以外のContent-Typeを受信しました。",
        )
    return mime_type


def _resolve_host(host: str, port: int) -> Sequence[str]:
    return [
        address[4][0]
        for address in socket.getaddrinfo(
            host,
            port,
            type=socket.SOCK_STREAM,
            proto=socket.IPPROTO_TCP,
        )
    ]


def _is_allowed_image_host(host: str) -> bool:
    normalized = host.rstrip(".").lower()
    return normalized in ALLOWED_IMAGE_HOSTS or normalized.endswith(
        ALLOWED_IMAGE_HOST_SUFFIXES
    )


def _url_with_ip(url: str, ip: str) -> str:
    parsed = urlsplit(url)
    address = ipaddress.ip_address(ip)
    netloc = f"[{address}]" if address.version == 6 else str(address)
    return urlunsplit(
        (
            parsed.scheme,
            netloc,
            parsed.path,
            parsed.query,
            "",
        )
    )


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _safe_host(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _error_prefix(
    svg_index: int,
    image_index: int,
    host: str | None,
) -> str:
    host_label = host if host is not None else "不明"
    return f"SVG {svg_index}の画像 {image_index}（ホスト: {host_label}）: "


def _response_error(
    svg_index: int,
    image_index: int,
    host: str,
    message: str,
) -> ExternalImageResponseError:
    return ExternalImageResponseError(
        _error_prefix(svg_index, image_index, host) + message
    )
