"""Replay recorded HTTP responses so no test touches the network."""

from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import parse_qsl

import httpx
import pytest

FIXTURES = Path(__file__).parent / "fixtures"
CONDITION = "Emery-Dreifuss muscular dystrophy"
CREDENTIALS = {"tool", "email", "api_key"}


def match_key(method: str, url: str, form: list[tuple[str, str]]) -> str:
    u = httpx.URL(url)
    params = sorted((k, v) for k, v in u.params.multi_items() if k not in CREDENTIALS)
    body = sorted((k, v) for k, v in form if k not in CREDENTIALS)
    return json.dumps([method, f"{u.scheme}://{u.host}{u.path}", params, body])


def request_key(request: httpx.Request) -> str:
    form = parse_qsl(request.content.decode()) if request.method == "POST" else []
    return match_key(request.method, str(request.url), form)


class Replay(httpx.MockTransport):
    """Serves the recording; any request not in it fails the test."""

    def __init__(self, name: str = "edmd.jsonl", fail: dict[str, int] | None = None) -> None:
        self.recorded = {}
        for line in (FIXTURES / name).read_text().splitlines():
            r = json.loads(line)
            self.recorded[match_key(r["method"], r["url"], r["form"])] = r
        self.fail = dict(fail or {})  # path substring -> number of 503s to return first
        self.calls: list[str] = []
        super().__init__(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path)
        for part, n in self.fail.items():
            if part in request.url.path and n > 0:
                self.fail[part] -= 1
                return httpx.Response(503)
        r = self.recorded.get(request_key(request))
        if r is None:
            raise AssertionError(f"unrecorded request: {request.method} {request.url}")
        return httpx.Response(r["status"], content=r["body"].encode())


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    slept: list[float] = []
    monkeypatch.setattr(time, "sleep", slept.append)
    return slept


def run(data: Path, *args: str, transport: httpx.BaseTransport | None = None) -> int:
    from trialslink.__main__ import main

    return main(["--data", str(data), *args], transport)


def ingest_args() -> list[str]:
    return ["ingest", "--condition", CONDITION, "--page-size", "4"]


@pytest.fixture
def ingested(tmp_path: Path) -> Path:
    """A data directory after a replayed ingest and a link."""
    data = tmp_path / "data"
    assert run(data, *ingest_args(), transport=Replay()) == 0
    assert run(data, "link") == 0
    return data
