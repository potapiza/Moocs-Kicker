from xml.etree import ElementTree

import pytest

from moocs_cli import text_embed as text_embed_module
from moocs_cli.errors import TransparentTextLimitError
from moocs_cli.svg import validate_svg
from moocs_cli.text_embed import (
    SVG_NAMESPACE,
    TRANSPARENT_TEXT_MARKER,
    TransparentTextEmbedder,
)


def make_svg(content: str) -> str:
    return f'<svg xmlns="{SVG_NAMESPACE}">{content}</svg>'


def transparent_texts(svg: str) -> list[ElementTree.Element]:
    root = ElementTree.fromstring(svg)
    return [
        element
        for element in root.iter()
        if (
            element.tag == f"{{{SVG_NAMESPACE}}}text"
            and element.get(TRANSPARENT_TEXT_MARKER) == "1"
        )
    ]


def test_adds_transparent_text_from_aria_label() -> None:
    svg = make_svg('<g role="img" aria-label="Visible text"><path /></g>')

    result = TransparentTextEmbedder().embed_svgs([svg])

    texts = transparent_texts(result.svgs[0])
    assert len(texts) == 1
    assert texts[0].text == "Visible text"
    assert texts[0].get("fill") == "#000000"
    assert texts[0].get("fill-opacity") == "0.01"
    assert texts[0].get("stroke") == "none"
    assert texts[0].get("transform") == "scale(0.01)"
    assert result.stats.added_count == 1


def test_multiple_labels_keep_document_order_and_duplicates() -> None:
    svg = make_svg(
        '<g role="img" aria-label="first" />'
        '<g role="img" aria-label="same" />'
        '<g role="img" aria-label="same" />'
    )

    result = TransparentTextEmbedder().embed_svgs([svg])

    assert [text.text for text in transparent_texts(result.svgs[0])] == [
        "first",
        "same",
        "same",
    ]


def test_empty_and_whitespace_labels_are_skipped() -> None:
    svg = make_svg(
        '<g role="img" aria-label="" />'
        '<g role="img" aria-label="   " />'
        '<g role="img" aria-label="kept" />'
    )

    result = TransparentTextEmbedder().embed_svgs([svg])

    assert [text.text for text in transparent_texts(result.svgs[0])] == [
        "kept"
    ]
    assert result.stats.candidate_count == 3
    assert result.stats.added_count == 1
    assert result.stats.skipped_count == 2


def test_xml_special_characters_are_preserved_as_text() -> None:
    svg = make_svg(
        '<g role="img" aria-label="A &amp; B &lt; C &gt; D &quot;Q&quot;" />'
    )

    result = TransparentTextEmbedder().embed_svgs([svg])

    assert transparent_texts(result.svgs[0])[0].text == 'A & B < C > D "Q"'
    ElementTree.fromstring(result.svgs[0])


def test_unicode_japanese_is_preserved() -> None:
    svg = make_svg('<g role="img" aria-label="日本語のスライド" />')

    result = TransparentTextEmbedder().embed_svgs([svg])

    assert transparent_texts(result.svgs[0])[0].text == "日本語のスライド"


def test_control_characters_are_removed_safely() -> None:
    svg = make_svg('<g role="img" aria-label="before&#x7f;after" />')

    result = TransparentTextEmbedder().embed_svgs([svg])

    assert transparent_texts(result.svgs[0])[0].text == "beforeafter"


def test_label_length_limit_does_not_expose_label(monkeypatch) -> None:
    private_label = "private-label"
    monkeypatch.setattr(text_embed_module, "MAX_ARIA_LABEL_LENGTH", 3)
    svg = make_svg(f'<g role="img" aria-label="{private_label}" />')

    with pytest.raises(TransparentTextLimitError) as error_info:
        TransparentTextEmbedder().embed_svgs([svg])

    assert "項目 1" in str(error_info.value)
    assert private_label not in str(error_info.value)


def test_items_per_svg_limit_is_enforced(monkeypatch) -> None:
    monkeypatch.setattr(text_embed_module, "MAX_ARIA_LABEL_ITEMS_PER_SVG", 1)
    svg = make_svg(
        '<g role="img" aria-label="one" />'
        '<g role="img" aria-label="two" />'
    )

    with pytest.raises(TransparentTextLimitError, match="項目数"):
        TransparentTextEmbedder().embed_svgs([svg])


def test_total_character_limit_is_enforced(monkeypatch) -> None:
    monkeypatch.setattr(
        text_embed_module,
        "MAX_TOTAL_ARIA_LABEL_CHARACTERS",
        5,
    )
    svg = make_svg(
        '<g role="img" aria-label="abc" />'
        '<g role="img" aria-label="def" />'
    )

    with pytest.raises(TransparentTextLimitError, match="総文字数"):
        TransparentTextEmbedder().embed_svgs([svg])


def test_embedding_is_idempotent() -> None:
    svg = make_svg('<g role="img" aria-label="once" />')
    first = TransparentTextEmbedder().embed_svgs([svg])
    second = TransparentTextEmbedder().embed_svgs(first.svgs)

    assert len(transparent_texts(second.svgs[0])) == 1
    assert second.stats.added_count == 0
    assert second.stats.skipped_count == 1


def test_svg_namespace_is_preserved() -> None:
    svg = make_svg('<g role="img" aria-label="text" />')

    result = TransparentTextEmbedder().embed_svgs([svg])

    root = ElementTree.fromstring(result.svgs[0])
    assert root.tag == f"{{{SVG_NAMESPACE}}}svg"
    assert transparent_texts(result.svgs[0])[0].tag == (
        f"{{{SVG_NAMESPACE}}}text"
    )


def test_existing_elements_and_data_uri_are_not_changed() -> None:
    svg = make_svg(
        '<rect id="background" width="10" height="20" />'
        '<g id="label-group" role="img" aria-label="label">'
        '<image href="data:image/png;base64,AA==" />'
        "<path d=\"M0 0\" />"
        "</g>"
    )

    result = TransparentTextEmbedder().embed_svgs([svg])

    root = ElementTree.fromstring(result.svgs[0])
    children = list(root)
    assert [child.get("id") for child in children] == [
        "background",
        "label-group",
    ]
    assert children[0].get("width") == "10"
    image = children[1].find(f"{{{SVG_NAMESPACE}}}image")
    assert image is not None
    assert image.get("href") == "data:image/png;base64,AA=="
    assert list(children[1])[-1].get(TRANSPARENT_TEXT_MARKER) == "1"


def test_aria_label_markup_is_not_interpreted() -> None:
    svg = make_svg(
        '<g role="img" aria-label="&lt;tspan&gt;value&lt;/tspan&gt;" />'
    )

    result = TransparentTextEmbedder().embed_svgs([svg])

    text = transparent_texts(result.svgs[0])[0]
    assert text.text == "<tspan>value</tspan>"
    assert list(text) == []


def test_non_reference_elements_are_not_extended() -> None:
    svg = make_svg(
        '<rect aria-label="rect" />'
        '<g role="button" aria-label="button" />'
        '<g role="img" />'
    )

    result = TransparentTextEmbedder().embed_svgs([svg])

    assert transparent_texts(result.svgs[0]) == []
    assert result.stats.candidate_count == 0


def test_embedded_output_still_passes_svg_validation() -> None:
    svg = make_svg('<g role="img" aria-label="validated" />')

    result = TransparentTextEmbedder().embed_svgs([svg])

    validate_svg(result.svgs[0], candidate_index=1)
