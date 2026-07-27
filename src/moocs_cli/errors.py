"""User-facing application errors."""


class MoocsCliError(RuntimeError):
    """Base error that can be shown without a traceback."""


class AuthenticationRequiredError(MoocsCliError):
    """Raised when MOOCs authentication is missing or expired."""


class EmptySelectionError(MoocsCliError):
    """Raised when an interactive selection has no available choices."""


class NetworkError(MoocsCliError):
    """Raised when a remote service cannot be reached normally."""
