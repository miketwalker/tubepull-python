from __future__ import annotations

from typing import Any

import pytest

BASE = "https://tubepull.test/api/v1"
TOKEN = "9f8c1a2b3d4e5f60718293a4b5c6d7e8"
KEY = "tp_live_" + "0" * 32


def ok(data: Any) -> dict[str, Any]:
    return {"success": True, "data": data}


def err(code: str, message: str = "msg", **extra: Any) -> dict[str, Any]:
    return {"success": False, "error": {"code": code, "message": message, **extra}}


QUEUED = {
    "request_token": TOKEN,
    "status": "queued",
    "platform": "tiktok",
    "video_id": None,
    "format": "video",
    "quality": "1080",
    "overage": False,
}

DONE = {
    "status": "done",
    "request_token": TOKEN,
    "video_id": None,
    "download_url": "https://dl.tubepull.test/d/file?sig=abc",
    "expires_in": 3600,
    "file_size_bytes": 11,
    "file_mime": "video/mp4",
}

RUNNING = {"status": "running", "request_token": TOKEN, "video_id": None}

FAILED = {
    "status": "failed",
    "request_token": TOKEN,
    "video_id": None,
    "error": "private_video",
    "message": "The download failed.",
}


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUBEPULL_API_KEY", KEY)
    monkeypatch.setenv("TUBEPULL_API_BASE", BASE)
