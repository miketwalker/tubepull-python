"""Synchronous and asynchronous clients for the TubePull Developer API v1."""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any, Callable, Optional, Union

import httpx

from ._base import (
    DEFAULT_TIMEOUT,
    USER_AGENT,
    JobRef,
    auth_headers,
    download_body,
    parse_response,
    resolve_api_key,
    resolve_base_url,
    target_path,
    token_of,
)
from ._errors import APIConnectionError, DownloadError, JobFailedError, RateLimitError, WaitTimeoutError
from ._types import ApiKey, Credits, Format, Job, Metadata, Quality, RateLimit

__all__ = ["TubePull", "AsyncTubePull"]

PathLike = Union[str, "os.PathLike[str]"]
CHUNK = 1024 * 1024


class _Common:
    def __init__(
        self,
        api_key: Optional[str],
        base_url: Optional[str],
        max_retries: int,
        max_retry_wait: float,
    ) -> None:
        self.api_key = resolve_api_key(api_key)
        self.base_url = resolve_base_url(base_url)
        self.max_retries = max(0, int(max_retries))
        self.max_retry_wait = float(max_retry_wait)
        self.rate_limit: Optional[RateLimit] = None
        """Rate-limit and credit headers from the most recent API response."""

    def __repr__(self) -> str:
        return f"{type(self).__name__}(base_url={self.base_url!r})"

    def _retry_delay(self, err: RateLimitError, attempt: int) -> Optional[float]:
        """Seconds to sleep before retrying a 429, or None to give up."""
        if attempt >= self.max_retries:
            return None
        delay = err.retry_after if err.retry_after is not None else float(2**attempt)
        if delay > self.max_retry_wait:
            return None
        return delay


class TubePull(_Common):
    """Synchronous TubePull client.

    Args:
        api_key: Your ``tp_live_...`` key. Defaults to ``$TUBEPULL_API_KEY``.
        base_url: API root. Defaults to ``$TUBEPULL_API_BASE`` or
            ``https://tubepull.com/api/v1``.
        timeout: Per-request timeout in seconds (or an ``httpx.Timeout``).
        max_retries: How many times to retry a ``429 rate_limited`` response.
            Only 429s are retried: other errors may already have spent a credit.
        max_retry_wait: Longest ``Retry-After`` (seconds) worth sleeping through
            automatically. Longer waits raise :class:`RateLimitError` at once.
        http_client: Bring your own ``httpx.Client`` (proxies, transports...).

    Use as a context manager, or call :meth:`close` when done.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Union[float, httpx.Timeout] = DEFAULT_TIMEOUT,
        max_retries: int = 2,
        max_retry_wait: float = 60.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        super().__init__(api_key, base_url, max_retries, max_retry_wait)
        self._owns_http = http_client is None
        self._http = http_client or httpx.Client(timeout=timeout, follow_redirects=True)
        self._sleep: Callable[[float], None] = time.sleep
        self._clock: Callable[[], float] = time.monotonic

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> TubePull:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- transport ---------------------------------------------------------

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"User-Agent": USER_AGENT, **auth_headers(self.api_key)}
        attempt = 0
        while True:
            try:
                resp = self._http.request(method, self.base_url + path, headers=headers, **kwargs)
            except httpx.TransportError as exc:
                raise APIConnectionError(f"{method} {path}: {exc}") from exc
            try:
                data, rate = parse_response(resp)
            except RateLimitError as err:
                self.rate_limit = RateLimit.from_headers(resp.headers) or self.rate_limit
                delay = self._retry_delay(err, attempt)
                if delay is None:
                    raise
                self._sleep(delay)
                attempt += 1
                continue
            self.rate_limit = rate or self.rate_limit
            return data

    # -- endpoints ---------------------------------------------------------

    def download(self, url: str, format: Format = "video", quality: Quality = "best") -> Job:
        """Queue a download (``POST /video/download``). Spends one download credit.

        Args:
            url: Public URL of a single video, post, clip or track.
            format: ``"video"`` (MP4) or ``"audio"`` (MP3).
            quality: Maximum height (``"2160"`` ... ``"360"``) or ``"best"``.

        Returns:
            A :class:`Job` with ``status == "queued"``. Pass it to :meth:`wait`.
        """
        data = self._request("POST", "/video/download", json=download_body(url, format, quality))
        return Job.from_dict(data)

    def status(self, job_id: JobRef) -> Job:
        """Read a job's current state (``GET /video/status``).

        When ``status == "done"`` the job carries a fresh signed
        ``download_url`` valid for ``expires_in`` seconds.
        """
        return Job.from_dict(self._request("GET", "/video/status", params={"token": token_of(job_id)}))

    def wait(
        self,
        job_id: JobRef,
        timeout: float = 900.0,
        *,
        poll_interval: float = 5.0,
        max_interval: float = 60.0,
        backoff: float = 2.0,
    ) -> Job:
        """Poll :meth:`status` until the job is ``done``.

        Polls every ``poll_interval`` seconds, multiplying the gap by
        ``backoff`` after each poll up to ``max_interval``. Every poll is an
        API request, so keep the interval generous. A 429 during polling sleeps
        for ``Retry-After`` when that still fits inside ``timeout``.

        Raises:
            JobFailedError: the job ended with ``status == "failed"``.
            WaitTimeoutError: ``timeout`` seconds passed first.
        """
        token = token_of(job_id)
        deadline = self._clock() + timeout
        delay = poll_interval
        while True:
            try:
                job = self.status(token)
            except RateLimitError as err:
                wait_for = err.retry_after if err.retry_after is not None else delay
                if self._clock() + wait_for > deadline:
                    raise
                self._sleep(wait_for)
                continue
            if job.is_done:
                return job
            if job.is_failed:
                raise JobFailedError(job)
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise WaitTimeoutError(token, timeout)
            self._sleep(min(delay, remaining))
            delay = min(delay * backoff, max_interval)

    def metadata(self, url: str) -> Metadata:
        """Title, duration, thumbnail and quality ladder (``GET /video/metadata``).

        Spends one metadata credit; no file is fetched.
        """
        return Metadata.from_dict(self._request("GET", "/video/metadata", params={"url": url}))

    def credits(self) -> Credits:
        """Current billing-period plan, allowances and usage (``GET /credits``). Free."""
        return Credits.from_dict(self._request("GET", "/credits"))

    def create_key(self, label: Optional[str] = None) -> ApiKey:
        """Mint another API key for this account (``POST /auth/key``).

        The raw ``key`` is returned once and never stored by TubePull.
        """
        body = {"label": label} if label else {}
        return ApiKey.from_dict(self._request("POST", "/auth/key", json=body))

    # -- files -------------------------------------------------------------

    def save(self, job: Job, path: PathLike = ".", *, chunk_size: int = CHUNK) -> Path:
        """Stream a finished job's file to disk and return its path.

        ``path`` may be a file path or a directory (existing, or ending in
        ``/``); in a directory the file is named ``<request_token>.<ext>``.
        The file is written to ``<name>.part`` and renamed only once its size
        matches ``file_size_bytes``. The signed link is fetched without your
        API key.
        """
        if not job.is_done or not job.download_url:
            raise ValueError(f"job {job.request_token} is {job.status!r}; call wait() first")
        target = target_path(job, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        try:
            with self._http.stream("GET", job.download_url, headers={"User-Agent": USER_AGENT}) as resp:
                if not resp.is_success:
                    raise DownloadError(
                        f"file download failed with HTTP {resp.status_code}; the link may have expired, "
                        "call status() for a fresh one",
                        status_code=resp.status_code,
                    )
                with open(partial, "wb") as fh:
                    for chunk in resp.iter_bytes(chunk_size):
                        fh.write(chunk)
        except httpx.TransportError as exc:
            partial.unlink(missing_ok=True)
            raise DownloadError(f"file download failed: {exc}") from exc
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        _finish(partial, target, job.file_size_bytes)
        return target


class AsyncTubePull(_Common):
    """Asynchronous TubePull client. Same methods as :class:`TubePull`, awaitable."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: Optional[str] = None,
        timeout: Union[float, httpx.Timeout] = DEFAULT_TIMEOUT,
        max_retries: int = 2,
        max_retry_wait: float = 60.0,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(api_key, base_url, max_retries, max_retry_wait)
        self._owns_http = http_client is None
        self._http = http_client or httpx.AsyncClient(timeout=timeout, follow_redirects=True)
        self._sleep: Callable[[float], Any] = asyncio.sleep
        self._clock: Callable[[], float] = time.monotonic

    async def aclose(self) -> None:
        if self._owns_http:
            await self._http.aclose()

    async def __aenter__(self) -> AsyncTubePull:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"User-Agent": USER_AGENT, **auth_headers(self.api_key)}
        attempt = 0
        while True:
            try:
                resp = await self._http.request(method, self.base_url + path, headers=headers, **kwargs)
            except httpx.TransportError as exc:
                raise APIConnectionError(f"{method} {path}: {exc}") from exc
            try:
                data, rate = parse_response(resp)
            except RateLimitError as err:
                self.rate_limit = RateLimit.from_headers(resp.headers) or self.rate_limit
                delay = self._retry_delay(err, attempt)
                if delay is None:
                    raise
                await self._sleep(delay)
                attempt += 1
                continue
            self.rate_limit = rate or self.rate_limit
            return data

    async def download(self, url: str, format: Format = "video", quality: Quality = "best") -> Job:
        """See :meth:`TubePull.download`."""
        data = await self._request("POST", "/video/download", json=download_body(url, format, quality))
        return Job.from_dict(data)

    async def status(self, job_id: JobRef) -> Job:
        """See :meth:`TubePull.status`."""
        return Job.from_dict(await self._request("GET", "/video/status", params={"token": token_of(job_id)}))

    async def wait(
        self,
        job_id: JobRef,
        timeout: float = 900.0,
        *,
        poll_interval: float = 5.0,
        max_interval: float = 60.0,
        backoff: float = 2.0,
    ) -> Job:
        """See :meth:`TubePull.wait`."""
        token = token_of(job_id)
        deadline = self._clock() + timeout
        delay = poll_interval
        while True:
            try:
                job = await self.status(token)
            except RateLimitError as err:
                wait_for = err.retry_after if err.retry_after is not None else delay
                if self._clock() + wait_for > deadline:
                    raise
                await self._sleep(wait_for)
                continue
            if job.is_done:
                return job
            if job.is_failed:
                raise JobFailedError(job)
            remaining = deadline - self._clock()
            if remaining <= 0:
                raise WaitTimeoutError(token, timeout)
            await self._sleep(min(delay, remaining))
            delay = min(delay * backoff, max_interval)

    async def metadata(self, url: str) -> Metadata:
        """See :meth:`TubePull.metadata`."""
        return Metadata.from_dict(await self._request("GET", "/video/metadata", params={"url": url}))

    async def credits(self) -> Credits:
        """See :meth:`TubePull.credits`."""
        return Credits.from_dict(await self._request("GET", "/credits"))

    async def create_key(self, label: Optional[str] = None) -> ApiKey:
        """See :meth:`TubePull.create_key`."""
        body = {"label": label} if label else {}
        return ApiKey.from_dict(await self._request("POST", "/auth/key", json=body))

    async def save(self, job: Job, path: PathLike = ".", *, chunk_size: int = CHUNK) -> Path:
        """See :meth:`TubePull.save`."""
        if not job.is_done or not job.download_url:
            raise ValueError(f"job {job.request_token} is {job.status!r}; call wait() first")
        target = target_path(job, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        try:
            async with self._http.stream("GET", job.download_url, headers={"User-Agent": USER_AGENT}) as resp:
                if not resp.is_success:
                    raise DownloadError(
                        f"file download failed with HTTP {resp.status_code}; the link may have expired, "
                        "call status() for a fresh one",
                        status_code=resp.status_code,
                    )
                with open(partial, "wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size):
                        fh.write(chunk)
        except httpx.TransportError as exc:
            partial.unlink(missing_ok=True)
            raise DownloadError(f"file download failed: {exc}") from exc
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        _finish(partial, target, job.file_size_bytes)
        return target


def _finish(partial: Path, target: Path, expected: Optional[int]) -> None:
    size = partial.stat().st_size
    if expected and size != expected:
        partial.unlink(missing_ok=True)
        raise DownloadError(f"size mismatch for {target.name}: got {size} bytes, expected {expected}")
    partial.replace(target)
