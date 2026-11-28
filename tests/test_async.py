from __future__ import annotations

import json
from pathlib import Path

import httpx
import respx

from tubepull import AsyncTubePull, Job

from .conftest import BASE, DONE, QUEUED, RUNNING, TOKEN, err, ok


async def _no_sleep(_: float) -> None:
    return None


@respx.mock
async def test_async_end_to_end(tmp_path: Path) -> None:
    dl = respx.post(f"{BASE}/video/download").respond(202, json=ok({**QUEUED, "format": "audio"}))
    status = respx.get(f"{BASE}/video/status")
    status.side_effect = [
        httpx.Response(429, json=err("rate_limited"), headers={"Retry-After": "1"}),
        httpx.Response(200, json=ok(RUNNING)),
        httpx.Response(200, json=ok({**DONE, "file_mime": "audio/mpeg"})),
    ]
    respx.get(DONE["download_url"]).respond(content=b"hello world")

    async with AsyncTubePull() as tp:
        tp._sleep = _no_sleep
        job = await tp.download("https://soundcloud.com/a/b", format="audio")
        assert json.loads(dl.calls.last.request.content)["format"] == "audio"
        done = await tp.wait(job)
        path = await tp.save(done, tmp_path)

    assert isinstance(done, Job) and done.is_done
    assert path == tmp_path / f"{TOKEN}.mp3"
    assert path.read_bytes() == b"hello world"


@respx.mock
async def test_async_credits() -> None:
    respx.get(f"{BASE}/credits").respond(json=ok({"plan": "dev100", "downloads": {"limit": 100}}))
    async with AsyncTubePull() as tp:
        c = await tp.credits()
    assert c.plan == "dev100" and c.downloads.limit == 100
