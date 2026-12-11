"""Application errors.

Error design: errors the caller can fix (bad CSV, bad date) are 4xx and carry a
stable `code`; failures of the system or an upstream service are 5xx/502. The
`message` of an AppError is always safe to show to the user.
"""


class AppError(Exception):
    status = 500
    code = "INTERNAL_ERROR"

    def __init__(self, message, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationError(AppError):
    status = 400
    code = "INVALID_INPUT"


class NotFoundError(AppError):
    status = 404
    code = "NOT_FOUND"


class NotConfiguredError(AppError):
    status = 400
    code = "NOT_CONFIGURED"


class ScraperError(AppError):
    status = 502
    code = "SCRAPE_FAILED"


class ExternalApiError(AppError):
    """An upstream API refused or failed. The message never contains credentials."""
    status = 502
    code = "API_FAILED"


class BudgetReachedError(ExternalApiError):
    """Our own per-sync request cap (protects a small monthly quota) was reached."""
    code = "REQUEST_BUDGET_REACHED"


class AuthenticationError(AppError):
    """Wrong credentials. The message is deliberately the same for 'no such user' and 'wrong password'."""
    status = 401
    code = "AUTH_FAILED"


class LockedOutError(AppError):
    status = 429
    code = "TOO_MANY_ATTEMPTS"


class ForbiddenError(AppError):
    status = 403
    code = "FORBIDDEN"
