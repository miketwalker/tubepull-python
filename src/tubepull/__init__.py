"""Official Python SDK for the TubePull Developer API.

Turn a public YouTube, TikTok, Instagram, Reddit, X, Twitch or Facebook URL
into a finished MP4 or MP3 file::

    from tubepull import TubePull

    with TubePull() as tp:  # reads TUBEPULL_API_KEY
        job = tp.wait(tp.download("https://www.tiktok.com/@user/video/123"))
        print(tp.save(job, "downloads/"))

Docs: https://tubepull.com/developers/docs
"""

from ._client import AsyncTubePull, TubePull
from ._errors import (
    APIConnectionError,
    APIError,
    AuthError,
    ContentBlockedError,
    DownloadError,
    InvalidRequestError,
    JobFailedError,
    NotFoundError,
    QuotaExceededError,
    RateLimitError,
    ServerError,
    TubePullError,
    UnsupportedPlatformError,
    WaitTimeoutError,
)
from ._types import (
    Allowance,
    ApiKey,
    ContentKind,
    Credits,
    Format,
    Job,
    JobState,
    Metadata,
    Overage,
    Quality,
    QualityOption,
    QualitySelector,
    RateLimit,
)
from ._version import __version__

__all__ = [
    "__version__",
    "TubePull",
    "AsyncTubePull",
    "Job",
    "Metadata",
    "QualitySelector",
    "QualityOption",
    "Credits",
    "Allowance",
    "Overage",
    "ApiKey",
    "RateLimit",
    "Format",
    "Quality",
    "JobState",
    "ContentKind",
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
