"""Exception hierarchy for the TubePull Developer API.

Every API error response uses the same envelope::

    {"success": false, "error": {"code": "...", "message": "..."}}

:func:`error_from_response` maps the HTTP status and ``error.code`` onto the
classes below so callers can ``except`` the case they care about.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

__all__ = [
    "TubePullError",
    "APIConnectionError",
    "APIError",
    "InvalidRequestError",
    "UnsupportedPlatformError",
    "AuthError",
    "QuotaExceededError",
    "NotFoundError",
    "RateLimitError",
    "ContentBlockedError",
    "ServerError",
    "JobFailedError",
    "DownloadError",
    "WaitTimeoutError",
]


class TubePullError(Exception):
    """Base class for every error raised by this package."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class APIConnectionError(TubePullError):
    """The request never got an HTTP response (DNS, TLS, timeout, reset)."""


class APIError(TubePullError):
    """The API answered with ``success: false``.

    Attributes:
        status_code: HTTP status of the response.
        code: Machine-readable error code, e.g. ``"download_quota_exceeded"``.
        message: Human-readable message from the API.
        details: Any extra keys on the ``error`` object (e.g. DMCA details).
        headers: Response headers, lower-cased keys.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        code: str,
        details: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details: dict[str, Any] = dict(details or {})
        self.headers: dict[str, str] = {k.lower(): v for k, v in (headers or {}).items()}

    def __str__(self) -> str:
        return f"{self.status_code} {self.code}: {self.message}"


class InvalidRequestError(APIError):
    """400 ``invalid_request``: a required parameter is missing or malformed."""


class UnsupportedPlatformError(APIError):
    """400 ``unsupported_platform``: the URL is not on a supported platform."""


class AuthError(APIError):
    """401 ``unauthorized``: the API key is missing, malformed or revoked."""


class QuotaExceededError(APIError):
    """402: ``download_quota_exceeded``, ``metadata_quota_exceeded`` or ``hard_cap_reached``.

    This is a budget signal. Retrying will not help until the billing period
    resets, the plan is upgraded, or the overage cap is raised.
    """


class NotFoundError(APIError):
    """404 ``not_found``: no job with that token exists for this account."""


class RateLimitError(APIError):
    """429 ``rate_limited``: the key's request limit was reached.

    Attributes:
        retry_after: Seconds to wait before retrying, from the ``Retry-After``
            header, or ``None`` if the header was absent.
    """

    def __init__(self, message: str, *, retry_after: Optional[float] = None, **kwargs: Any) -> None:
        super().__init__(message, **kwargs)
        self.retry_after = retry_after


class ContentBlockedError(APIError):
    """451 ``content_blocked_dmca``: the URL is blocked under a copyright takedown.

    ``reference_id``, ``counter_notice_url`` and ``contact_email`` are ``None``
    when the API omits them.
    """

    @property
    def reference_id(self) -> Optional[str]:
        value = self.details.get("reference_id")
        return str(value) if value is not None else None

    @property
    def counter_notice_url(self) -> Optional[str]:
        value = self.details.get("counter_notice_url")
        return str(value) if value is not None else None

    @property
    def contact_email(self) -> Optional[str]:
        value = self.details.get("contact_email")
        return str(value) if value is not None else None


class ServerError(APIError):
    """5xx, e.g. ``enqueue_failed``, ``metadata_unavailable``, ``delivery_failed``."""


class JobFailedError(TubePullError):
    """A download job finished with ``status: "failed"``.

    Attributes:
        job: The final :class:`~tubepull.Job`.
        error: The API's error bucket (``job.error``).
    """

    def __init__(self, job: Any) -> None:
        self.job = job
        self.error: str = job.error or "failed"
        super().__init__(f"job {job.request_token} failed: {self.error}: {job.message or ''}".rstrip(": "))


class DownloadError(TubePullError):
    """Fetching the signed ``download_url`` failed or returned a short file.

    The link is valid for ``expires_in`` seconds (one hour). If it has expired,
    call ``status()`` again with the same token to get a fresh link.

    Attributes:
        status_code: HTTP status from the file host, or ``None`` for a size
            mismatch or a network error.
    """

    def __init__(self, message: str, *, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class WaitTimeoutError(TubePullError, TimeoutError):
    """:meth:`TubePull.wait` gave up before the job reached ``done`` or ``failed``."""

    def __init__(self, request_token: str, timeout: float) -> None:
        super().__init__(f"job {request_token} not finished after {timeout:g}s")
        self.request_token = request_token
        self.timeout = timeout


_BY_STATUS: dict[int, type[APIError]] = {
    400: InvalidRequestError,
    401: AuthError,
    402: QuotaExceededError,
    404: NotFoundError,
    429: RateLimitError,
    451: ContentBlockedError,
}


def parse_retry_after(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return max(0.0, seconds)


def error_from_response(status_code: int, body: Any, headers: Mapping[str, str]) -> APIError:
    """Build the right :class:`APIError` subclass for an error response."""
    err: Mapping[str, Any] = {}
    if isinstance(body, Mapping) and isinstance(body.get("error"), Mapping):
        err = body["error"]
    code = str(err.get("code") or "unknown_error")
    message = str(err.get("message") or f"HTTP {status_code}")
    details = {k: v for k, v in err.items() if k not in ("code", "message")}

    if code == "unsupported_platform":
        cls: type[APIError] = UnsupportedPlatformError
    elif code == "content_blocked_dmca":
        cls = ContentBlockedError
    elif status_code >= 500:
        cls = ServerError
    else:
        cls = _BY_STATUS.get(status_code, APIError)

    kwargs: dict[str, Any] = {
        "status_code": status_code,
        "code": code,
        "details": details,
        "headers": headers,
    }
    if cls is RateLimitError:
        lowered = {k.lower(): v for k, v in headers.items()}
        return RateLimitError(message, retry_after=parse_retry_after(lowered.get("retry-after")), **kwargs)
    return cls(message, **kwargs)
