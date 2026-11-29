"""Service-level errors. The API maps them to 404 / 409 / 422 / 428."""


class ServiceError(Exception):
    """Base class for errors raised by services."""


class NotFoundError(ServiceError):
    """The requested record does not exist."""


class ConflictError(ServiceError):
    """The request is valid but not allowed in the record's current state."""


class InvalidInputError(ServiceError):
    """The request itself is malformed."""


class PreconditionRequiredError(ServiceError):
    """The request must name the state it is based on, and did not (HTTP 428)."""


class StaleReviewError(ConflictError):
    """A review named content that is no longer the case's content (HTTP 409).

    `current_sha256` is the digest of the content now stored, so a client can reload and
    show the reviewer what changed.
    """

    def __init__(self, message: str, *, current_sha256: str) -> None:
        super().__init__(message)
        self.current_sha256 = current_sha256
