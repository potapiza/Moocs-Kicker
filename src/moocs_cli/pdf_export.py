"""Convert preprocessed SVG slides into one ordered PDF document."""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from types import ModuleType

from pypdf import PdfReader, PdfWriter

from moocs_cli.errors import (
    PdfBackendUnavailableError,
    PdfConversionError,
    PdfMergeError,
    PdfPageConversionError,
    PdfWriteError,
)

SvgRenderer = Callable[[str], bytes]


@dataclass(frozen=True)
class PageConversionStatus:
    """Sanitized conversion status for one input SVG."""

    page_number: int
    success: bool


@dataclass(frozen=True)
class PdfConversionResult:
    """Completed PDF bytes and non-sensitive conversion metadata."""

    pdf_bytes: bytes
    page_count: int
    page_statuses: tuple[PageConversionStatus, ...]


class SvgPdfConverter:
    """Convert each SVG separately with CairoSVG, then merge in order."""

    def __init__(self, renderer: SvgRenderer | None = None) -> None:
        self._renderer = renderer or _render_with_cairosvg

    def convert(self, svgs: Sequence[str]) -> PdfConversionResult:
        """Return one merged PDF, stopping at the first failed page."""
        if not svgs:
            raise PdfConversionError("PDFに変換するSVGがありません。")

        converted_pages: list[bytes] = []
        statuses: list[PageConversionStatus] = []

        for page_number, svg in enumerate(svgs, start=1):
            try:
                page_pdf = self._renderer(svg)
                _require_single_page_pdf(page_pdf)
            except PdfBackendUnavailableError:
                raise
            except Exception as error:
                raise PdfPageConversionError(page_number) from error

            converted_pages.append(page_pdf)
            statuses.append(
                PageConversionStatus(
                    page_number=page_number,
                    success=True,
                )
            )

        merged_pdf = _merge_pages(converted_pages)
        page_count = _pdf_page_count(merged_pdf)
        if page_count != len(converted_pages):
            raise PdfMergeError(
                "PDF結合後のページ数を確認できませんでした。"
            )

        return PdfConversionResult(
            pdf_bytes=merged_pdf,
            page_count=page_count,
            page_statuses=tuple(statuses),
        )

    def write(self, svgs: Sequence[str], destination: Path) -> PdfConversionResult:
        """Convert SVGs and atomically write the final PDF."""
        result = self.convert(svgs)
        _atomic_write(destination, result.pdf_bytes)
        return result


@lru_cache(maxsize=1)
def _load_cairosvg() -> ModuleType:
    """Load CairoSVG, using PyCairo's bundled Windows backend when needed."""
    if sys.platform == "win32":
        try:
            import cairo
        except (ImportError, OSError) as error:
            raise PdfBackendUnavailableError(
                "PDF変換に必要なCairoを読み込めませんでした。"
            ) from error

        _make_pycairo_cairosvg_compatible(cairo)

        # CairoSVG targets CairoCFFI's PyCairo-compatible API.  PyCairo's
        # Windows wheel also supplies the native Cairo runtime, avoiding a
        # dependency on an unrelated system GTK installation.
        sys.modules["cairocffi"] = cairo

    try:
        import cairosvg
    except (ImportError, OSError) as error:
        raise PdfBackendUnavailableError(
            "PDF変換に必要なCairoSVGを読み込めませんでした。"
        ) from error

    return cairosvg


def _make_pycairo_cairosvg_compatible(cairo: ModuleType) -> None:
    """Allow CairoSVG to attach its raster pattern state under PyCairo."""
    marker = "_moocs_cli_cairosvg_compatibility"
    if getattr(cairo, marker, False):
        return

    original_image_surface = cairo.ImageSurface
    original_surface_pattern = cairo.SurfacePattern

    class ImageSurfaceWithState:
        def __init__(self, surface: object) -> None:
            self._surface = surface

        def __getattr__(self, name: str) -> object:
            return getattr(self._surface, name)

    class CompatibleImageSurface:
        def __new__(
            cls,
            *args: object,
            **kwargs: object,
        ) -> object:
            return original_image_surface(*args, **kwargs)

        @staticmethod
        def create_from_png(file_object: object) -> ImageSurfaceWithState:
            return ImageSurfaceWithState(
                original_image_surface.create_from_png(file_object)
            )

    def compatible_surface_pattern(surface: object) -> object:
        unwrapped = getattr(surface, "_surface", surface)
        return original_surface_pattern(unwrapped)

    cairo.ImageSurface = CompatibleImageSurface
    cairo.SurfacePattern = compatible_surface_pattern
    setattr(cairo, marker, True)


def _render_with_cairosvg(svg: str) -> bytes:
    """Render one SVG without overriding its intrinsic page dimensions."""
    cairosvg = _load_cairosvg()
    output = cairosvg.svg2pdf(
        bytestring=svg.encode("utf-8"),
        unsafe=False,
    )
    if not isinstance(output, bytes):
        raise PdfConversionError("CairoSVGからPDFデータを取得できませんでした。")
    return output


def _require_single_page_pdf(pdf_bytes: bytes) -> None:
    """Require a valid, independently rendered one-page PDF."""
    if _pdf_page_count(pdf_bytes) != 1:
        raise PdfConversionError(
            "1枚のSVGから1ページのPDFを生成できませんでした。"
        )


def _pdf_page_count(pdf_bytes: bytes) -> int:
    """Read a PDF from memory and return its page count."""
    reader = PdfReader(BytesIO(pdf_bytes), strict=True)
    return len(reader.pages)


def _merge_pages(page_pdfs: Sequence[bytes]) -> bytes:
    """Merge one-page PDFs without changing their order."""
    try:
        writer = PdfWriter()
        for page_pdf in page_pdfs:
            reader = PdfReader(BytesIO(page_pdf), strict=True)
            writer.add_page(reader.pages[0])

        output = BytesIO()
        writer.write(output)
        return output.getvalue()
    except Exception as error:
        raise PdfMergeError("PDFページの結合に失敗しました。") from error


def _atomic_write(destination: Path, data: bytes) -> None:
    """Write a completed PDF with an atomic replacement."""
    destination = Path(destination)

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
        )
    except OSError as error:
        raise PdfWriteError("PDFの保存先を準備できませんでした。") from error

    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(file_descriptor, "wb") as temporary_file:
            temporary_file.write(data)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, destination)
    except OSError as error:
        with suppress(OSError):
            temporary_path.unlink(missing_ok=True)
        raise PdfWriteError("PDFを保存できませんでした。") from error
