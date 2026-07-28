"""User-facing application errors."""


class MoocsCliError(RuntimeError):
    """Base error that can be shown without a traceback."""


class AuthenticationRequiredError(MoocsCliError):
    """Raised when MOOCs authentication is missing or expired."""


class EmptySelectionError(MoocsCliError):
    """Raised when an interactive selection has no available choices."""


class NetworkError(MoocsCliError):
    """Raised when a remote service cannot be reached normally."""


class GoogleSlidesError(MoocsCliError):
    """Raised when a Google Slides embed resource is invalid or unavailable."""


class GoogleSlidesAuthenticationRequiredError(GoogleSlidesError):
    """Raised when Google Slides requires a separate Google login."""


class GoogleSessionError(MoocsCliError):
    """Base error for Google-only session operations."""


class GoogleSessionFormatError(GoogleSessionError):
    """Raised when an imported or saved Google session is invalid."""


class GoogleSessionPermissionError(GoogleSessionError):
    """Raised when a Google session cannot be stored with safe permissions."""


class SvgNotFoundError(GoogleSlidesError):
    """Raised when an embed document contains no inline SVG elements."""


class SvgDecodeError(GoogleSlidesError):
    """Raised when an escaped SVG candidate cannot be decoded safely."""


class SvgValidationError(GoogleSlidesError):
    """Raised when an SVG candidate is malformed or unsafe."""


class SvgLimitError(GoogleSlidesError):
    """Raised when SVG extraction exceeds a configured safety limit."""


class ExternalImageError(GoogleSlidesError):
    """Base error for external SVG image embedding."""


class ExternalImageUrlError(ExternalImageError):
    """Raised when an external image URL is not safe to request."""


class ExternalImageNetworkError(ExternalImageError):
    """Raised when an external image request fails."""


class ExternalImageResponseError(ExternalImageError):
    """Raised when an external image response is invalid."""


class ExternalImageLimitError(ExternalImageError):
    """Raised when external image processing exceeds a safety limit."""


class TransparentTextError(GoogleSlidesError):
    """Base error for transparent SVG text embedding."""


class TransparentTextValidationError(TransparentTextError):
    """Raised when an aria-label cannot be embedded safely."""


class TransparentTextLimitError(TransparentTextError):
    """Raised when transparent text embedding exceeds a safety limit."""


class PdfConversionError(MoocsCliError):
    """Base error for SVG-to-PDF conversion and PDF assembly."""


class PdfBackendUnavailableError(PdfConversionError):
    """Raised when the CairoSVG conversion backend is unavailable."""


class PdfPageConversionError(PdfConversionError):
    """Raised when one SVG page cannot be converted safely."""

    def __init__(self, page_number: int) -> None:
        self.page_number = page_number
        super().__init__(
            f"PDFの{page_number}ページ目の変換に失敗しました。"
        )


class PdfMergeError(PdfConversionError):
    """Raised when independently converted pages cannot be merged."""


class PdfWriteError(PdfConversionError):
    """Raised when the completed PDF cannot be written atomically."""
