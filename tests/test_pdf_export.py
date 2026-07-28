import base64
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from moocs_cli.errors import PdfConversionError, PdfPageConversionError
from moocs_cli.pdf_export import SvgPdfConverter

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
def make_svg(
    label: str,
    *,
    width: int = 200,
    height: int = 100,
    extra: str = "",
) -> str:
    return (
        f'<svg xmlns="{SVG_NAMESPACE}" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">'
        '<rect width="100%" height="100%" fill="white" />'
        f'<text x="10" y="30" fill="#000000" fill-opacity="0.01" '
        f'stroke="none" transform="scale(0.01)">{label}</text>'
        f"{extra}</svg>"
    )


def read_pdf(pdf_bytes: bytes) -> PdfReader:
    return PdfReader(BytesIO(pdf_bytes), strict=True)


def one_pixel_png_data() -> str:
    output = BytesIO()
    Image.new("RGB", (1, 1), color="red").save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")


def test_converts_each_svg_to_one_page_and_preserves_order() -> None:
    svgs = [make_svg(f"page {index}") for index in range(1, 8)]

    result = SvgPdfConverter().convert(svgs)

    reader = read_pdf(result.pdf_bytes)
    assert result.page_count == 7
    assert [status.page_number for status in result.page_statuses] == list(
        range(1, 8)
    )
    assert all(status.success for status in result.page_statuses)
    assert [
        page.extract_text().strip()
        for page in reader.pages
    ] == [f"page {index}" for index in range(1, 8)]


def test_page_size_follows_svg_dimensions() -> None:
    result = SvgPdfConverter().convert([make_svg("sized")])

    page = read_pdf(result.pdf_bytes).pages[0]
    assert float(page.mediabox.width) == pytest.approx(150)
    assert float(page.mediabox.height) == pytest.approx(75)


def test_data_uri_image_is_rendered_into_pdf() -> None:
    image = (
        f'<image href="data:image/png;base64,{one_pixel_png_data()}" '
        'x="20" y="20" width="50" height="50" />'
    )

    result = SvgPdfConverter().convert([make_svg("image", extra=image)])

    resources = read_pdf(result.pdf_bytes).pages[0]["/Resources"]
    assert "/XObject" in resources
    assert len(resources["/XObject"]) >= 1


def test_transparent_text_remains_extractable() -> None:
    result = SvgPdfConverter().convert(
        [make_svg("searchable transparent text")]
    )

    text = read_pdf(result.pdf_bytes).pages[0].extract_text()
    assert "searchable transparent text" in text


def test_conversion_stops_at_first_failed_page_without_exposing_content() -> None:
    valid_pdf = SvgPdfConverter().convert([make_svg("valid")]).pdf_bytes
    calls: list[str] = []
    private_svg = make_svg("private content")

    def renderer(svg: str) -> bytes:
        calls.append(svg)
        if len(calls) == 2:
            raise RuntimeError(private_svg)
        return valid_pdf

    with pytest.raises(PdfPageConversionError) as error_info:
        SvgPdfConverter(renderer=renderer).convert(
            [make_svg("one"), private_svg, make_svg("three")]
        )

    assert error_info.value.page_number == 2
    assert len(calls) == 2
    assert private_svg not in str(error_info.value)


def test_empty_svg_list_is_rejected() -> None:
    with pytest.raises(PdfConversionError, match="SVG"):
        SvgPdfConverter().convert([])


def test_write_creates_reopenable_pdf_atomically(tmp_path: Path) -> None:
    destination = tmp_path / "nested" / "slides.pdf"

    result = SvgPdfConverter().write(
        [make_svg("one"), make_svg("two")],
        destination,
    )

    assert destination.read_bytes() == result.pdf_bytes
    assert len(PdfReader(destination, strict=True).pages) == 2
    assert list(destination.parent.glob("*.tmp")) == []
