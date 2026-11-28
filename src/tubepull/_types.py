"""Typed response models.

Each model mirrors one ``data`` object from the TubePull Developer API v1
(see https://tubepull.com/developers/openapi.json). Every model keeps the
untouched response under ``raw`` so new server fields are never lost.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, Optional

__all__ = [
    "Format",
    "Quality",
    "JobState",
    "ContentKind",
    "Job",
    "Metadata",
    "QualitySelector",
    "QualityOption",
    "Credits",
    "Allowance",
    "Overage",
    "ApiKey",
    "RateLimit",
]

Format = Literal["video", "audio"]
Quality = Literal["best", "2160", "1440", "1080", "720", "480", "360"]
JobState = Literal["queued", "claimed", "running", "done", "failed"]
ContentKind = Literal["video", "reel", "image", "carousel", "story", "highlight", "audio"]

FORMATS: tuple[str, ...] = ("video", "audio")
QUALITIES: tuple[str, ...] = ("best", "2160", "1440", "1080", "720", "480", "360")


def _opt_str(value: Any) -> Optional[str]:
    return None if value is None else str(value)


def _opt_int(value: Any) -> Optional[int]:
    return None if value is None else int(value)


@dataclass(frozen=True)
class Job:
    """A download job.

    Returned by :meth:`TubePull.download` (``status == "queued"``) and by
    :meth:`TubePull.status` / :meth:`TubePull.wait`. Fields that only one of
    those endpoints returns are ``None`` on the other.
    """

    request_token: str
    status: str
    video_id: Optional[str] = None
    # From POST /video/download
    platform: Optional[str] = None
    format: Optional[str] = None
    quality: Optional[str] = None
    overage: Optional[bool] = None
    # From GET /video/status when status == "done"
    download_url: Optional[str] = None
    expires_in: Optional[int] = None
    file_size_bytes: Optional[int] = None
    file_mime: Optional[str] = None
    # From GET /video/status when status == "failed"
    error: Optional[str] = None
    message: Optional[str] = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @property
    def id(self) -> str:
        """Alias for :attr:`request_token`."""
        return self.request_token

    @property
    def is_done(self) -> bool:
        return self.status == "done"

    @property
    def is_failed(self) -> bool:
        return self.status == "failed"

    @property
    def is_finished(self) -> bool:
        """True once the job is ``done`` or ``failed``."""
        return self.status in ("done", "failed")

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Job:
        overage = data.get("overage")
        return cls(
            request_token=str(data["request_token"]),
            status=str(data.get("status", "queued")),
            video_id=_opt_str(data.get("video_id")),
            platform=_opt_str(data.get("platform")),
            format=_opt_str(data.get("format")),
            quality=_opt_str(data.get("quality")),
            overage=None if overage is None else bool(overage),
            download_url=_opt_str(data.get("download_url")),
            expires_in=_opt_int(data.get("expires_in")),
            file_size_bytes=_opt_int(data.get("file_size_bytes")),
            file_mime=_opt_str(data.get("file_mime")),
            error=_opt_str(data.get("error")),
            message=_opt_str(data.get("message")),
            raw=dict(data),
        )


@dataclass(frozen=True)
class QualityOption:
    """One entry in :attr:`QualitySelector.options`, e.g. ``1080`` / ``"1080p"``."""

    value: str
    label: str
    height: Optional[int] = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> QualityOption:
        return cls(
            value=str(data.get("value", "")),
            label=str(data.get("label", "")),
            height=_opt_int(data.get("height")),
            raw=dict(data),
        )


@dataclass(frozen=True)
class QualitySelector:
    """What can be downloaded for a URL: content kind and its option ladder."""

    kind: str
    options: list[QualityOption]
    audio_available: bool
    shows_fps: bool
    shows_bitrate: bool
    auth_required: bool
    supports_download_all: bool
    items: list[dict[str, Any]]
    ext: Optional[str] = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> QualitySelector:
        return cls(
            kind=str(data.get("kind", "")),
            options=[QualityOption.from_dict(o) for o in data.get("options") or []],
            audio_available=bool(data.get("audio_available", False)),
            shows_fps=bool(data.get("shows_fps", False)),
            shows_bitrate=bool(data.get("shows_bitrate", False)),
            auth_required=bool(data.get("auth_required", False)),
            supports_download_all=bool(data.get("supports_download_all", False)),
            items=[dict(i) for i in data.get("items") or []],
            ext=_opt_str(data.get("ext")),
            raw=dict(data),
        )


@dataclass(frozen=True)
class Metadata:
    """Response of ``GET /video/metadata``."""

    platform: str
    video_id: Optional[str]
    title: str
    duration: int
    """Seconds; ``0`` when unknown."""
    thumbnail: Optional[str]
    url: str
    """The normalized URL TubePull will fetch."""
    content_kind: str
    quality_selector: QualitySelector
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Metadata:
        return cls(
            platform=str(data.get("platform", "")),
            video_id=_opt_str(data.get("video_id")),
            title=str(data.get("title", "")),
            duration=int(data.get("duration") or 0),
            thumbnail=_opt_str(data.get("thumbnail")),
            url=str(data.get("url", "")),
            content_kind=str(data.get("content_kind", "")),
            quality_selector=QualitySelector.from_dict(data.get("quality_selector") or {}),
            raw=dict(data),
        )


@dataclass(frozen=True)
class Allowance:
    limit: int
    used: int
    remaining: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Allowance:
        return cls(
            limit=int(data.get("limit") or 0),
            used=int(data.get("used") or 0),
            remaining=int(data.get("remaining") or 0),
        )


@dataclass(frozen=True)
class Overage:
    downloads: int
    cents: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Overage:
        return cls(downloads=int(data.get("downloads") or 0), cents=int(data.get("cents") or 0))


@dataclass(frozen=True)
class Credits:
    """Response of ``GET /credits``: plan, allowances, usage and period window."""

    plan: str
    downloads: Allowance
    metadata: Allowance
    overage: Overage
    period_start: Optional[str]
    period_end: Optional[str]
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Credits:
        return cls(
            plan=str(data.get("plan", "")),
            downloads=Allowance.from_dict(data.get("downloads") or {}),
            metadata=Allowance.from_dict(data.get("metadata") or {}),
            overage=Overage.from_dict(data.get("overage") or {}),
            period_start=_opt_str(data.get("period_start")),
            period_end=_opt_str(data.get("period_end")),
            raw=dict(data),
        )


@dataclass(frozen=True)
class ApiKey:
    """Response of ``POST /auth/key``. ``key`` is shown once; store it securely."""

    key: str
    key_prefix: str
    label: Optional[str]
    created_at: Optional[str]

    def __repr__(self) -> str:  # never print the secret
        return f"ApiKey(key_prefix={self.key_prefix!r}, label={self.label!r}, created_at={self.created_at!r})"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ApiKey:
        return cls(
            key=str(data["key"]),
            key_prefix=str(data.get("key_prefix", "")),
            label=_opt_str(data.get("label")),
            created_at=_opt_str(data.get("created_at")),
        )


@dataclass(frozen=True)
class RateLimit:
    """Rate-limit and credit headers from the most recent API response.

    Read it from :attr:`TubePull.rate_limit` instead of hardcoding plan limits.
    Any value is ``None`` when the response did not carry that header.
    """

    limit: Optional[int]
    remaining: Optional[int]
    reset: Optional[int]
    """Unix time when the window next frees a slot."""
    credits_remaining: Optional[int]
    """Included download credits left this billing period."""

    @classmethod
    def from_headers(cls, headers: Mapping[str, str]) -> Optional[RateLimit]:
        lowered = {k.lower(): v for k, v in headers.items()}

        def num(name: str) -> Optional[int]:
            v = lowered.get(name)
            try:
                return int(v) if v is not None else None
            except ValueError:
                return None

        rl = cls(
            limit=num("x-ratelimit-limit"),
            remaining=num("x-ratelimit-remaining"),
            reset=num("x-ratelimit-reset"),
            credits_remaining=num("x-credits-remaining"),
        )
        if rl.limit is None and rl.remaining is None and rl.reset is None and rl.credits_remaining is None:
            return None
        return rl
