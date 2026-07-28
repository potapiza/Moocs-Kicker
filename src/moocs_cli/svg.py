"""Safe inline and JavaScript-escaped SVG extraction."""

import re
from xml.parsers import expat

from bs4 import BeautifulSoup

from moocs_cli.errors import (
    SvgDecodeError,
    SvgLimitError,
    SvgNotFoundError,
    SvgValidationError,
)

ESCAPED_SVG_PATTERN = re.compile(
    r"\\x3csvg.*?\\x3c\\/svg\\x3e",
    re.DOTALL,
)
ESCAPED_SVG_START_PATTERN = re.compile(r"\\x3csvg")
FORBIDDEN_DECLARATION_PATTERN = re.compile(
    r"<!\s*(?:DOCTYPE|ENTITY)\b",
    re.IGNORECASE,
)
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
MAX_SVG_CANDIDATES = 200
MAX_DECODED_SVG_SIZE = 10 * 1024 * 1024

SIMPLE_ESCAPES = {
    '"': '"',
    "'": "'",
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
}


class _UnsafeSvgError(Exception):
    """Internal parser stop signal that never contains SVG content."""


def extract_svgs(html: str) -> list[str]:
    """Extract validated SVG strings while preserving document order."""
    soup = BeautifulSoup(html, "html.parser")
    inline_svgs = [str(svg) for svg in soup.find_all("svg")]

    if inline_svgs:
        _require_candidate_count(len(inline_svgs))
        for index, svg in enumerate(inline_svgs, start=1):
            validate_svg(svg, candidate_index=index)
        return inline_svgs

    escaped_candidates = [
        match.group(0) for match in ESCAPED_SVG_PATTERN.finditer(html)
    ]
    if not escaped_candidates:
        if ESCAPED_SVG_START_PATTERN.search(html):
            raise SvgDecodeError(
                "エスケープSVG候補の閉じタグが見つかりませんでした。"
            )
        raise SvgNotFoundError(
            "Google Slidesのembed HTMLにinline SVGが見つかりませんでした。"
        )

    _require_candidate_count(len(escaped_candidates))
    decoded_svgs: list[str] = []
    for index, candidate in enumerate(escaped_candidates, start=1):
        decoded = decode_javascript_string(candidate, candidate_index=index)
        validate_svg(decoded, candidate_index=index)
        decoded_svgs.append(decoded)
    return decoded_svgs


def decode_javascript_string(value: str, *, candidate_index: int) -> str:
    """Decode only explicit JavaScript string escapes with a size limit."""
    decoded: list[str] = []
    decoded_size = 0
    position = 0

    while position < len(value):
        character = value[position]
        if character != "\\":
            decoded.append(character)
            decoded_size += 1
            position += 1
            _require_decoded_size(decoded_size, candidate_index)
            continue

        if position + 1 >= len(value):
            raise _decode_error(candidate_index)

        escape = value[position + 1]
        if escape in SIMPLE_ESCAPES:
            decoded_character = SIMPLE_ESCAPES[escape]
            position += 2
        elif escape == "x":
            decoded_character, position = _decode_hex_escape(
                value,
                position,
                digits=2,
                candidate_index=candidate_index,
            )
        elif escape == "u":
            decoded_character, position = _decode_unicode_escape(
                value,
                position,
                candidate_index=candidate_index,
            )
        elif escape == "\r":
            position += 2
            if position < len(value) and value[position] == "\n":
                position += 1
            continue
        elif escape in {"\n", "\u2028", "\u2029"}:
            position += 2
            continue
        else:
            raise _decode_error(candidate_index)

        decoded.append(decoded_character)
        decoded_size += len(decoded_character)
        _require_decoded_size(decoded_size, candidate_index)

    return "".join(decoded)


def validate_svg(svg: str, *, candidate_index: int) -> None:
    """Validate SVG XML without resolving entities or building a DOM."""
    if len(svg) > MAX_DECODED_SVG_SIZE:
        raise SvgLimitError(
            f"SVG候補{candidate_index}がサイズ上限を超えています。"
        )
    if FORBIDDEN_DECLARATION_PATTERN.search(svg):
        raise SvgValidationError(
            f"SVG候補{candidate_index}にDOCTYPEまたはエンティティ宣言があります。"
        )

    root_local_name: str | None = None

    def reject_declaration(*_: object) -> None:
        raise _UnsafeSvgError

    def validate_element(name: str, attributes: dict[str, str]) -> None:
        nonlocal root_local_name
        local_name = _local_name(name).lower()
        if root_local_name is None:
            root_local_name = local_name
        if local_name in {"script", "foreignobject"}:
            raise _UnsafeSvgError

        for attribute_name, attribute_value in attributes.items():
            attribute_local_name = _local_name(attribute_name).lower()
            if attribute_local_name.startswith("on"):
                raise _UnsafeSvgError
            normalized_value = "".join(
                character
                for character in attribute_value
                if ord(character) > 0x20 and ord(character) != 0x7F
            ).lower()
            if "javascript:" in normalized_value:
                raise _UnsafeSvgError

    parser = expat.ParserCreate(namespace_separator="}")
    parser.StartDoctypeDeclHandler = reject_declaration
    parser.EntityDeclHandler = reject_declaration
    parser.ExternalEntityRefHandler = reject_declaration
    parser.StartElementHandler = validate_element
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    try:
        parser.Parse(svg, True)
    except (_UnsafeSvgError, expat.ExpatError) as error:
        raise SvgValidationError(
            f"SVG候補{candidate_index}が不正または安全ではありません。"
        ) from error

    if root_local_name != "svg":
        raise SvgValidationError(
            f"SVG候補{candidate_index}のルート要素がsvgではありません。"
        )


def _decode_hex_escape(
    value: str,
    position: int,
    *,
    digits: int,
    candidate_index: int,
) -> tuple[str, int]:
    start = position + 2
    end = start + digits
    if end > len(value) or any(
        character not in HEX_DIGITS for character in value[start:end]
    ):
        raise _decode_error(candidate_index)
    return chr(int(value[start:end], 16)), end


def _decode_unicode_escape(
    value: str,
    position: int,
    *,
    candidate_index: int,
) -> tuple[str, int]:
    character, next_position = _decode_hex_escape(
        value,
        position,
        digits=4,
        candidate_index=candidate_index,
    )
    code_point = ord(character)

    if 0xD800 <= code_point <= 0xDBFF:
        if value[next_position : next_position + 2] != "\\u":
            raise _decode_error(candidate_index)
        low_character, final_position = _decode_hex_escape(
            value,
            next_position,
            digits=4,
            candidate_index=candidate_index,
        )
        low_code_point = ord(low_character)
        if not 0xDC00 <= low_code_point <= 0xDFFF:
            raise _decode_error(candidate_index)
        combined = (
            0x10000
            + ((code_point - 0xD800) << 10)
            + (low_code_point - 0xDC00)
        )
        return chr(combined), final_position

    if 0xDC00 <= code_point <= 0xDFFF:
        raise _decode_error(candidate_index)
    return character, next_position


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _require_candidate_count(candidate_count: int) -> None:
    if candidate_count > MAX_SVG_CANDIDATES:
        raise SvgLimitError("SVG候補数が上限を超えています。")


def _require_decoded_size(decoded_size: int, candidate_index: int) -> None:
    if decoded_size > MAX_DECODED_SVG_SIZE:
        raise SvgLimitError(
            f"SVG候補{candidate_index}がサイズ上限を超えています。"
        )


def _decode_error(candidate_index: int) -> SvgDecodeError:
    return SvgDecodeError(
        f"SVG候補{candidate_index}のJavaScriptエスケープが不正です。"
    )
