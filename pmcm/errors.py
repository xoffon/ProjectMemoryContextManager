class PMCMError(Exception):
    """An application error safe to expose to a local client."""

    code = "invalid_input"
    status = 400


class NotFound(PMCMError):
    code = "not_found"
    status = 404


class Conflict(PMCMError):
    code = "conflict"
    status = 409


class IntegrityError(PMCMError):
    code = "integrity_error"
    status = 422


class LimitExceeded(PMCMError):
    code = "limit_exceeded"
    status = 413
