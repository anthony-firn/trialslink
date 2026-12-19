"""Polite HTTP with a content-addressed cache: rate limits, retries, resumable runs.

Each response is saved as <key>.body, then <key>.json (URL, fetch time, SHA-256). The JSON is
written last, so a body without one never finished and is fetched again.
"""

from __future__ import annotations

import email.utils
import hashlib
import json
import random
import sys
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}
Validator = Callable[[bytes], str | None]  # says what is wrong with a body, or None


class FetchError(RuntimeError):
    pass


@dataclass(frozen=True)
class Response:
    key: str
    url: str
    fetched_at: str
    sha256: str
    body: bytes


def log(message: str) -> None:
    print(message, file=sys.stderr)


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def retry_after(headers: httpx.Headers, default: float) -> float:
    value = headers.get("retry-after", "").strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def load(cache_dir: Path, source: str, key: str) -> Response:
    meta = json.loads((cache_dir / source / f"{key}.json").read_text())
    body = (cache_dir / source / f"{key}.body").read_bytes()
    return Response(key, meta["url"], meta["fetched_at"], meta["sha256"], body)


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


@dataclass
class Fetcher:
    cache_dir: Path
    client: httpx.Client
    intervals: dict[str, float]  # source -> minimum seconds between requests
    extra: dict[str, dict[str, str]] = field(default_factory=dict)  # sent, never cached
    refresh: bool = False
    tag: str = ""  # if set, part of every cache key: this run's responses replace no stored one
    max_tries: int = 5
    max_wait: float = 120.0
    sleep: Callable[[float], None] = field(default_factory=lambda: time.sleep)
    clock: Callable[[], float] = time.monotonic
    stats: Counter[str] = field(default_factory=Counter)
    _last: dict[str, float] = field(default_factory=dict)

    def fetch(
        self,
        source: str,
        url: str,
        params: dict | None = None,
        form: dict | None = None,
        validate: Validator | None = None,
        refresh: bool = False,
    ) -> Response:
        params, form = params or {}, form or {}
        blob = json.dumps(
            [url, sorted(params.items()), sorted(form.items())] + [self.tag] * bool(self.tag)
        )
        key = sha256(blob.encode())[:24]
        meta_path = self.cache_dir / source / f"{key}.json"
        if meta_path.exists() and not (refresh or self.refresh):
            self.stats["cache_hits"] += 1
            return load(self.cache_dir, source, key)
        # Credentials and contact details go on the wire only; never into the key or the cache.
        extra = self.extra.get(source, {})
        if form:
            request = self.client.build_request("POST", url, params=params, data={**form, **extra})
        else:
            request = self.client.build_request("GET", url, params={**params, **extra})
        body = self._send(source, request, validate)
        url = str(httpx.URL(url, params=params))
        meta = {"url": url, "form": form, "fetched_at": now_iso(), "sha256": sha256(body)}
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(meta_path.with_suffix(".body"), body)
        _write_atomic(meta_path, json.dumps(meta, indent=1).encode())
        return Response(key, url, meta["fetched_at"], meta["sha256"], body)

    def _send(self, source: str, request: httpx.Request, validate: Validator | None) -> bytes:
        where = request.url.host + request.url.path  # no query string: it may hold credentials
        backoff, problem = 1.0, ""
        for attempt in range(1, self.max_tries + 1):
            gap = self.intervals.get(source, 0.0) - (self.clock() - self._last.get(source, -1e9))
            if gap > 0:
                self.sleep(gap)
            self._last[source] = self.clock()
            self.stats["requests"] += 1
            try:
                r = self.client.send(request)
            except httpx.TransportError as e:
                problem, wait = f"{type(e).__name__}: {e}", backoff * random.uniform(1, 1.5)
            else:
                if r.status_code == 200:
                    problem = validate(r.content) if validate else None
                    if problem is None:
                        return r.content
                    wait = backoff
                elif r.status_code in RETRY_STATUS:
                    problem, wait = f"HTTP {r.status_code}", retry_after(r.headers, backoff)
                else:
                    raise FetchError(f"{where}: HTTP {r.status_code}: {r.text[:200]}")
            if wait > self.max_wait:
                raise FetchError(f"{where}: asked to wait {wait:.0f}s; stopping. Rerun later.")
            if attempt < self.max_tries:
                self.stats["retries"] += 1
                log(f"  retry {attempt} in {wait:.1f}s: {problem}")
                self.sleep(wait)
                backoff = min(backoff * 2, 60.0)
        raise FetchError(f"{where}: gave up after {self.max_tries} tries ({problem})")
