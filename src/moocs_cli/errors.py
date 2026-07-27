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


class SvgNotFoundError(GoogleSlidesError):
    """Raised when an embed document contains no inline SVG elements."""
