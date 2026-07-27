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


class GoogleBrowserAuthError(MoocsCliError):
    """Base error for user-operated Google browser authentication."""


class GoogleBrowserUnavailableError(GoogleBrowserAuthError):
    """Raised when the browser automation runtime is unavailable."""


class GoogleBrowserClosedError(GoogleBrowserAuthError):
    """Raised when the user closes the authentication browser."""


class GoogleBrowserTimeoutError(GoogleBrowserAuthError):
    """Raised when browser authentication does not finish in time."""


class GoogleBrowserAuthenticationIncompleteError(GoogleBrowserAuthError):
    """Raised when the browser closes before embed validation succeeds."""


class SvgNotFoundError(GoogleSlidesError):
    """Raised when an embed document contains no inline SVG elements."""
