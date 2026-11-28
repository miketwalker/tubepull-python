# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-11-28

### Added

- `TubePull` (sync) and `AsyncTubePull` (async) clients for the TubePull Developer API v1.
- `download()`, `status()`, `wait()`, `metadata()`, `credits()` and `create_key()`, covering every v1 endpoint.
- `save()`, which streams a finished job's signed `download_url` to disk, writes a `.part` file and checks the size.
- Typed dataclasses: `Job`, `Metadata`, `QualitySelector`, `QualityOption`, `Credits`, `Allowance`, `Overage`, `ApiKey`, `RateLimit`.
- An exception hierarchy under `TubePullError`, including `RateLimitError.retry_after` and the DMCA details on `ContentBlockedError`.
- Automatic 429 retries that honour `Retry-After`, and polling with backoff in `wait()`.
- Reads `TUBEPULL_API_KEY` and `TUBEPULL_API_BASE`. Sends `User-Agent: tubepull-python/<version>`.

[Unreleased]: https://github.com/miketwalker/tubepull-python/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/miketwalker/tubepull-python/releases/tag/v0.1.0
