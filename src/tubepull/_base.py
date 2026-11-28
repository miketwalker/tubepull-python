"""Transport-independent pieces shared by the sync and async clients."""

from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from typing import Any, Mapping, Optional, Union

import httpx

from ._errors import AuthError, error_from_response
from ._types import FORMATS, QUALITIES, Job, RateLimit
from ._version import __version__

DEFAULT_BASE_URL = "https://tubepull.com/api/v1"
DEFAULT_TIMEOUT = 30.0
USER_AGENT = f"tubepull-python/{__version__}"

EXTENSIONS = {
    "video/mp4": ".mp4",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "application/zip": ".zip",
}

JobRef = Union[str, Job]


def resolve_api_key(api_key: Optional[str]) -> str:
    key = api_key if api_key is not None else os.environ.get("TUBEPULL_API_KEY")
    if not key:
        raise AuthError(
            "No API key. Pass api_key=... or set the TUBEPULL_API_KEY environment variable. "
            "Create a key at https://tubepull.com/settings/api-keys.",
            status_code=0,
            code="missing_api_key",
        )
    return key


def resolve_base_url(base_url: Optional[str]) -> str:
    url = base_url or os.environ.get("TUBEPULL_API_BASE") or DEFAULT_BASE_URL
    return url.rstrip("/")


def token_of(job: JobRef) -> str:
    return job.request_token if isinstance(job, Job) else str(job)


def download_body(url: str, format: str, quality: str) -> dict[str, str]:
    if format not in FORMATS:
        raise ValueError(f"format must be one of {FORMATS}, got {format!r}")
    quality = str(quality)
    if quality not in QUALITIES:
        raise ValueError(f"quality must be one of {QUALITIES}, got {quality!r}")
    return {"url": url, "format": format, "quality": quality}


def auth_headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}


def parse_response(resp: httpx.Response) -> tuple[Any, Optional[RateLimit]]:
    """Unwrap the envelope. Returns ``(data, rate_limit)`` or raises an APIError."""
    rate = RateLimit.from_headers(resp.headers)
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, Mapping) and body.get("success") is True and resp.is_success:
        return body.get("data"), rate
    if not isinstance(body, Mapping) or "error" not in body:
        snippet = resp.text[:200] if resp.text else ""
        body = {"error": {"code": "invalid_response", "message": f"HTTP {resp.status_code}: {snippet}".strip()}}
    raise error_from_response(resp.status_code, body, dict(resp.headers))


def target_path(job: Job, path: Union[str, os.PathLike[str]]) -> Path:
    """A file path, or a directory (existing, or given with a trailing slash)."""
    raw = os.fspath(path)
    p = Path(raw)
    if p.is_dir() or raw.endswith(("/", os.sep)):
        mime = (job.file_mime or "").split(";")[0].strip()
        ext = EXTENSIONS.get(mime) or (mimetypes.guess_extension(mime) if mime else None) or ".bin"
        p = p / f"{job.request_token}{ext}"
    return p
