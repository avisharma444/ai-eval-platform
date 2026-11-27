"""Service-level errors. The API maps them to 404 / 409 / 422."""


class ServiceError(Exception):
    """Base class for errors raised by services."""


class NotFoundError(ServiceError):
    """The requested record does not exist."""


class ConflictError(ServiceError):
    """The request is valid but not allowed in the record's current state."""


class InvalidInputError(ServiceError):
    """The request itself is malformed."""
