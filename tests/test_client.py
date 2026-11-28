from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

import tubepull
from tubepull import (
    AuthError,
    ContentBlockedError,
    DownloadError,
    InvalidRequestError,
    JobFailedError,
    NotFoundError,
    QuotaExceededError,
    RateLimitError,
    ServerError,
    TubePull,
    TubePullError,
    UnsupportedPlatformError,
    WaitTimeoutError,
)

from .conftest import BASE, DONE, FAILED, KEY, QUEUED, RUNNING, TOKEN, err, ok


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.now += s


def make(**kw: object) -> tuple[TubePull, FakeClock]:
    tp = TubePull(**kw)  # type: ignore[arg-type]
    clock = FakeClock()
    tp._sleep = clock.sleep
    tp._clock = clock.time
    return tp, clock


# -- configuration -----------------------------------------------------------


def test_reads_env_key_and_sets_headers() -> None:
    tp, _ = make()
    with respx.mock:
        route = respx.get(f"{BASE}/credits").respond(json=ok({"plan": "free"}))
        tp.credits()
    req = route.calls.last.request
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert req.headers["user-agent"] == f"tubepull-python/{tubepull.__version__}"


def test_missing_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TUBEPULL_API_KEY")
    with pytest.raises(AuthError):
        TubePull()


def test_explicit_args_override_env() -> None:
    tp = TubePull("tp_live_" + "1" * 32, base_url="https://other.test/api/v1/")
    assert tp.base_url == "https://other.test/api/v1"
    assert tp.api_key.endswith("1" * 32)


# -- endpoints ---------------------------------------------------------------


@respx.mock
def test_download_posts_body_and_returns_job() -> None:
    route = respx.post(f"{BASE}/video/download").respond(202, json=ok(QUEUED))
    job = TubePull().download("https://www.tiktok.com/@u/video/1", quality="1080")
    assert json.loads(route.calls.last.request.content) == {
        "url": "https://www.tiktok.com/@u/video/1",
        "format": "video",
        "quality": "1080",
    }
    assert job.request_token == TOKEN and job.id == TOKEN
    assert job.status == "queued" and job.platform == "tiktok" and job.overage is False


def test_download_validates_format_and_quality() -> None:
    tp = TubePull()
    with pytest.raises(ValueError):
        tp.download("https://x.com/a/status/1", format="mp4")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        tp.download("https://x.com/a/status/1", quality="4k")  # type: ignore[arg-type]


@respx.mock
def test_status_sends_token() -> None:
    route = respx.get(f"{BASE}/video/status").respond(json=ok(DONE))
    job = TubePull().status(TOKEN)
    assert route.calls.last.request.url.params["token"] == TOKEN
    assert job.is_done and job.download_url and job.expires_in == 3600
    assert job.file_size_bytes == 11 and job.file_mime == "video/mp4"


@respx.mock
def test_metadata_parses_quality_selector() -> None:
    data = {
        "platform": "youtube",
        "video_id": "dQw4w9WgXcQ",
        "title": "Rick Astley - Never Gonna Give You Up",
        "duration": 213,
        "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "content_kind": "video",
        "quality_selector": {
            "kind": "video",
            "options": [
                {"value": "1080", "label": "1080p", "height": 1080},
                {"value": "audio", "label": "Audio only (MP3)", "height": None},
            ],
            "audio_available": True,
            "shows_fps": True,
            "shows_bitrate": True,
            "auth_required": False,
            "supports_download_all": False,
            "items": [],
        },
    }
    route = respx.get(f"{BASE}/video/metadata").respond(json=ok(data))
    meta = TubePull().metadata("https://youtu.be/dQw4w9WgXcQ")
    assert route.calls.last.request.url.params["url"] == "https://youtu.be/dQw4w9WgXcQ"
    assert meta.duration == 213 and meta.content_kind == "video"
    assert [o.height for o in meta.quality_selector.options] == [1080, None]
    assert meta.quality_selector.audio_available is True


@respx.mock
def test_credits_and_rate_limit_headers() -> None:
    data = {
        "plan": "studio500",
        "downloads": {"limit": 500, "used": 1, "remaining": 499},
        "metadata": {"limit": 2500, "used": 13, "remaining": 2487},
        "overage": {"downloads": 0, "cents": 0},
        "period_start": "2026-06-01 00:00:00.000",
        "period_end": "2026-07-01 00:00:00.000",
    }
    headers = {
        "X-RateLimit-Limit": "60",
        "X-RateLimit-Remaining": "59",
        "X-RateLimit-Reset": "1780000000",
        "X-Credits-Remaining": "499",
    }
    respx.get(f"{BASE}/credits").respond(json=ok(data), headers=headers)
    tp = TubePull()
    c = tp.credits()
    assert c.plan == "studio500" and c.downloads.remaining == 499 and c.metadata.used == 13
    assert tp.rate_limit is not None
    assert (tp.rate_limit.limit, tp.rate_limit.remaining, tp.rate_limit.credits_remaining) == (60, 59, 499)


@respx.mock
def test_create_key_hides_secret_in_repr() -> None:
    raw = "tp_live_a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
    route = respx.post(f"{BASE}/auth/key").respond(
        201, json=ok({"key": raw, "key_prefix": "tp_live_a1b2", "label": "ci", "created_at": None})
    )
    key = TubePull().create_key("ci")
    assert json.loads(route.calls.last.request.content) == {"label": "ci"}
    assert key.key == raw and raw not in repr(key)


# -- errors ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "code", "cls"),
    [
        (400, "invalid_request", InvalidRequestError),
        (400, "unsupported_platform", UnsupportedPlatformError),
        (401, "unauthorized", AuthError),
        (402, "download_quota_exceeded", QuotaExceededError),
        (402, "metadata_quota_exceeded", QuotaExceededError),
        (402, "hard_cap_reached", QuotaExceededError),
        (404, "not_found", NotFoundError),
        (451, "content_blocked_dmca", ContentBlockedError),
        (502, "enqueue_failed", ServerError),
        (502, "metadata_unavailable", ServerError),
        (502, "delivery_failed", ServerError),
    ],
)
@respx.mock
def test_error_mapping(status: int, code: str, cls: type[Exception]) -> None:
    respx.get(f"{BASE}/video/status").respond(status, json=err(code, "nope"))
    with pytest.raises(cls) as info:
        TubePull().status(TOKEN)
    e = info.value
    assert isinstance(e, TubePullError)
    assert e.status_code == status and e.code == code and e.message == "nope"  # type: ignore[attr-defined]


@respx.mock
def test_dmca_details() -> None:
    respx.post(f"{BASE}/video/download").respond(
        451,
        json=err(
            "content_blocked_dmca",
            "blocked",
            reason="dmca_takedown",
            reference_id="REF-1",
            counter_notice_url="/legal/dmca#counter",
            contact_email="dmca@tubepull.com",
        ),
    )
    with pytest.raises(ContentBlockedError) as info:
        TubePull().download("https://vimeo.com/1")
    assert info.value.reference_id == "REF-1"
    assert info.value.counter_notice_url == "/legal/dmca#counter"
    assert info.value.contact_email == "dmca@tubepull.com"


@respx.mock
def test_rate_limit_retries_with_retry_after() -> None:
    route = respx.get(f"{BASE}/credits")
    route.side_effect = [
        httpx.Response(429, json=err("rate_limited"), headers={"Retry-After": "7"}),
        httpx.Response(200, json=ok({"plan": "free"})),
    ]
    tp, clock = make()
    assert tp.credits().plan == "free"
    assert clock.sleeps == [7.0]


@respx.mock
def test_rate_limit_long_retry_after_raises_immediately() -> None:
    respx.get(f"{BASE}/credits").respond(429, json=err("rate_limited"), headers={"Retry-After": "1800"})
    tp, clock = make()
    with pytest.raises(RateLimitError) as info:
        tp.credits()
    assert info.value.retry_after == 1800 and clock.sleeps == []


@respx.mock
def test_rate_limit_gives_up_after_max_retries() -> None:
    route = respx.get(f"{BASE}/credits").respond(429, json=err("rate_limited"), headers={"Retry-After": "1"})
    tp, clock = make(max_retries=1)
    with pytest.raises(RateLimitError):
        tp.credits()
    assert route.call_count == 2 and clock.sleeps == [1.0]


@respx.mock
def test_server_errors_are_not_retried() -> None:
    route = respx.post(f"{BASE}/video/download").respond(502, json=err("enqueue_failed"))
    with pytest.raises(ServerError):
        TubePull().download("https://x.com/a/status/1")
    assert route.call_count == 1


@respx.mock
def test_non_json_error_body() -> None:
    respx.get(f"{BASE}/credits").respond(504, text="<html>gateway timeout</html>")
    with pytest.raises(ServerError) as info:
        TubePull().credits()
    assert info.value.code == "invalid_response"


@respx.mock
def test_transport_error() -> None:
    respx.get(f"{BASE}/credits").mock(side_effect=httpx.ConnectError("boom"))
    with pytest.raises(tubepull.APIConnectionError):
        TubePull().credits()


# -- wait --------------------------------------------------------------------


@respx.mock
def test_wait_backs_off_until_done() -> None:
    route = respx.get(f"{BASE}/video/status")
    route.side_effect = [httpx.Response(200, json=ok(x)) for x in (RUNNING, RUNNING, RUNNING, DONE)]
    tp, clock = make()
    job = tp.wait(tubepull.Job.from_dict(QUEUED), poll_interval=5, backoff=2, max_interval=15)
    assert job.is_done
    assert clock.sleeps == [5, 10, 15]


@respx.mock
def test_wait_raises_job_failed() -> None:
    respx.get(f"{BASE}/video/status").respond(json=ok(FAILED))
    tp, _ = make()
    with pytest.raises(JobFailedError) as info:
        tp.wait(TOKEN)
    assert info.value.error == "private_video" and info.value.job.message == "The download failed."


@respx.mock
def test_wait_times_out() -> None:
    respx.get(f"{BASE}/video/status").respond(json=ok(RUNNING))
    tp, _ = make()
    with pytest.raises(WaitTimeoutError):
        tp.wait(TOKEN, timeout=30, poll_interval=10, backoff=1)
    assert isinstance(WaitTimeoutError("t", 1), TimeoutError)


@respx.mock
def test_wait_sleeps_through_429() -> None:
    route = respx.get(f"{BASE}/video/status")
    route.side_effect = [
        httpx.Response(429, json=err("rate_limited"), headers={"Retry-After": "120"}),
        httpx.Response(200, json=ok(DONE)),
    ]
    tp, clock = make()
    assert tp.wait(TOKEN).is_done
    assert clock.sleeps == [120.0]


# -- save --------------------------------------------------------------------


@respx.mock
def test_save_streams_without_auth(tmp_path: Path) -> None:
    route = respx.get(DONE["download_url"]).respond(content=b"hello world")
    job = tubepull.Job.from_dict(DONE)
    path = TubePull().save(job, tmp_path)
    assert path == tmp_path / f"{TOKEN}.mp4"
    assert path.read_bytes() == b"hello world"
    assert "authorization" not in route.calls.last.request.headers
    assert not list(tmp_path.glob("*.part"))


@respx.mock
def test_save_to_explicit_file(tmp_path: Path) -> None:
    respx.get(DONE["download_url"]).respond(content=b"hello world")
    target = tmp_path / "out" / "clip.mp4"
    assert TubePull().save(tubepull.Job.from_dict(DONE), target) == target
    assert target.exists()


@respx.mock
def test_save_size_mismatch(tmp_path: Path) -> None:
    respx.get(DONE["download_url"]).respond(content=b"short")
    with pytest.raises(DownloadError):
        TubePull().save(tubepull.Job.from_dict(DONE), tmp_path)
    assert list(tmp_path.iterdir()) == []


@respx.mock
def test_save_expired_link(tmp_path: Path) -> None:
    respx.get(DONE["download_url"]).respond(403)
    with pytest.raises(DownloadError) as info:
        TubePull().save(tubepull.Job.from_dict(DONE), tmp_path)
    assert info.value.status_code == 403


def test_save_requires_done_job(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        TubePull().save(tubepull.Job.from_dict(QUEUED), tmp_path)
