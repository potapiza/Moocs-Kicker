"""Embed searchable transparent text from SVG aria-label attributes."""

import io
import unicodedata
from dataclasses import dataclass
from xml.etree import ElementTree

from moocs_cli.errors import (
    TransparentTextLimitError,
    TransparentTextValidationError,
)
from moocs_cli.svg import validate_svg

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
TRANSPARENT_TEXT_MARKER = "data-moocs-cli-transparent-text"
MAX_ARIA_LABEL_LENGTH = 10_000
MAX_ARIA_LABEL_ITEMS_PER_SVG = 1_000
MAX_TOTAL_ARIA_LABEL_CHARACTERS = 1_000_000


@dataclass(frozen=True)
class TransparentTextStats:
    """Secret-free counters for transparent text embedding."""

    svg_count: int
    candidate_count: int
    added_count: int
    skipped_count: int


@dataclass(frozen=True)
class TransparentTextResult:
    """SVG strings with transparent text and non-sensitive counters."""

    svgs: list[str]
    stats: TransparentTextStats


class TransparentTextEmbedder:
    """Append transparent SVG text to labelled image groups."""

    def embed_svgs(self, svgs: list[str]) -> TransparentTextResult:
        """Embed aria-label text in document order without duplicating markers."""
        output: list[str] = []
        candidate_count = 0
        added_count = 0
        skipped_count = 0
        total_characters = 0

        for svg_index, svg in enumerate(svgs, start=1):
            validate_svg(svg, candidate_index=svg_index)
            root = _parse_validated_svg(svg)
            candidates = [
                element
                for element in root.iter()
                if (
                    _local_name(element.tag).lower() == "g"
                    and element.get("role") == "img"
                    and "aria-label" in element.attrib
                )
            ]
            if len(candidates) > MAX_ARIA_LABEL_ITEMS_PER_SVG:
                raise TransparentTextLimitError(
                    f"SVG {svg_index}のaria-label項目数が上限を超えています。"
                )

            candidate_count += len(candidates)
            for item_index, element in enumerate(candidates, start=1):
                label = element.get("aria-label", "")
                if len(label) > MAX_ARIA_LABEL_LENGTH:
                    raise TransparentTextLimitError(
                        _error_prefix(svg_index, item_index)
                        + "aria-labelの文字数が上限を超えています。"
                    )
                safe_label = _remove_control_characters(
                    label,
                    svg_index=svg_index,
                    item_index=item_index,
                )
                if not safe_label.strip() or _has_transparent_text(element):
                    skipped_count += 1
                    continue

                total_characters += len(safe_label)
                if total_characters > MAX_TOTAL_ARIA_LABEL_CHARACTERS:
                    raise TransparentTextLimitError(
                        "透明テキストの総文字数が上限を超えています。"
                    )

                text_element = ElementTree.Element(
                    f"{{{SVG_NAMESPACE}}}text",
                    {
                        "stroke": "none",
                        "fill": "#000000",
                        "fill-opacity": "0.01",
                        "transform": "scale(0.01)",
                        TRANSPARENT_TEXT_MARKER: "1",
                    },
                )
                text_element.text = safe_label
                element.append(text_element)
                added_count += 1

            serialized = ElementTree.tostring(root, encoding="unicode")
            validate_svg(serialized, candidate_index=svg_index)
            output.append(serialized)

        return TransparentTextResult(
            svgs=output,
            stats=TransparentTextStats(
                svg_count=len(svgs),
                candidate_count=candidate_count,
                added_count=added_count,
                skipped_count=skipped_count,
            ),
        )


def _parse_validated_svg(svg: str) -> ElementTree.Element:
    for _, namespace in ElementTree.iterparse(
        io.StringIO(svg),
        events=("start-ns",),
    ):
        prefix, uri = namespace
        ElementTree.register_namespace(prefix or "", uri)
    return ElementTree.fromstring(svg)


def _remove_control_characters(
    value: str,
    *,
    svg_index: int,
    item_index: int,
) -> str:
    characters: list[str] = []
    for character in value:
        code_point = ord(character)
        if not _is_xml_character(code_point):
            raise TransparentTextValidationError(
                _error_prefix(svg_index, item_index)
                + "XMLで使用できない文字が含まれています。"
            )
        if unicodedata.category(character) == "Cc" and character not in {
            "\t",
            "\n",
            "\r",
        }:
            continue
        characters.append(character)
    return "".join(characters)


def _has_transparent_text(element: ElementTree.Element) -> bool:
    return any(
        child.get(TRANSPARENT_TEXT_MARKER) == "1"
        for child in element
        if _local_name(child.tag).lower() == "text"
    )


def _is_xml_character(code_point: int) -> bool:
    return (
        code_point in {0x09, 0x0A, 0x0D}
        or 0x20 <= code_point <= 0xD7FF
        or 0xE000 <= code_point <= 0xFFFD
        or 0x10000 <= code_point <= 0x10FFFF
    )


def _local_name(name: str) -> str:
    return name.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _error_prefix(svg_index: int, item_index: int) -> str:
    return f"SVG {svg_index}のaria-label項目 {item_index}: "
