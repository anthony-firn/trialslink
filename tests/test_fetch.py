import email.utils
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from trialslink.fetch import Fetcher, FetchError, retry_after
from trialslink.records import valid_json, valid_xml

URL = "https://example.test/efetch"


def fetcher(tmp_path, responses, **kw):
    """A Fetcher whose server answers with `responses` in order (the last one repeats)."""
    calls, sleeps = [], []

    def handle(request):
        calls.append(request)
        return responses[min(len(calls), len(responses)) - 1]

    client = httpx.Client(transport=httpx.MockTransport(handle))
    return Fetcher(tmp_path, client, {}, sleep=sleeps.append, **kw), calls, sleeps


GOOD = httpx.Response(200, content=b"<PubmedArticleSet></PubmedArticleSet>")


def test_cache_hit_makes_no_request(tmp_path):
    f, calls, _ = fetcher(tmp_path, [GOOD])
    first = f.fetch("pubmed", URL, {"id": "1"})
    second = f.fetch("pubmed", URL, {"id": "1"})
    assert len(calls) == 1
    assert second.body == first.body and second.fetched_at == first.fetched_at
    assert f.stats["cache_hits"] == 1


def test_retry_after_is_honoured(tmp_path):
    f, calls, sleeps = fetcher(tmp_path, [httpx.Response(429, headers={"Retry-After": "7"}), GOOD])
    f.fetch("pubmed", URL)
    assert len(calls) == 2 and sleeps == [7.0]


def test_half_arrived_body_is_retried_and_never_cached(tmp_path):
    truncated = httpx.Response(200, content=b"<PubmedArticleSet><PubmedArticle><MedlineCit")
    f, calls, _ = fetcher(tmp_path, [truncated, GOOD])
    resp = f.fetch("pubmed", URL, validate=valid_xml)
    assert len(calls) == 2 and resp.body == GOOD.content
    assert list(tmp_path.rglob("*.body"))[0].read_bytes() == GOOD.content


def test_gives_up_loudly_and_caches_nothing(tmp_path):
    f, calls, _ = fetcher(tmp_path, [httpx.Response(503)], max_tries=3)
    with pytest.raises(FetchError, match="gave up after 3 tries"):
        f.fetch("pubmed", URL)
    assert len(calls) == 3 and not list(tmp_path.rglob("*.json"))


def test_stops_when_asked_to_wait_too_long(tmp_path):
    f, calls, _ = fetcher(tmp_path, [httpx.Response(429, headers={"Retry-After": "3600"})])
    with pytest.raises(FetchError, match="wait 3600s"):
        f.fetch("pubmed", URL)
    assert len(calls) == 1


def test_client_errors_are_not_retried(tmp_path):
    f, calls, _ = fetcher(tmp_path, [httpx.Response(400, text="bad pageToken")])
    with pytest.raises(FetchError, match="HTTP 400"):
        f.fetch("ctgov", URL)
    assert len(calls) == 1


def test_credentials_are_sent_but_never_cached(tmp_path):
    f, calls, _ = fetcher(tmp_path, [GOOD], extra={"pubmed": {"api_key": "s3cret"}})
    f.fetch("pubmed", URL, form={"id": "1,2"})
    assert b"api_key=s3cret" in calls[0].content
    assert not any(b"s3cret" in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


def test_rate_limit_spaces_requests(tmp_path):
    clock = iter([0.0, 0.0, 0.1, 0.4]).__next__
    calls, sleeps = [], []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: calls.append(r) or GOOD))
    f = Fetcher(tmp_path, client, {"pubmed": 0.4}, sleep=sleeps.append, clock=clock)
    f.fetch("pubmed", URL, {"id": "1"})
    f.fetch("pubmed", URL, {"id": "2"})
    assert sleeps == [pytest.approx(0.3)]


def test_retry_after_http_date():
    when = email.utils.format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    assert 25 < retry_after(httpx.Headers({"retry-after": when}), 1.0) <= 30
    assert retry_after(httpx.Headers({"retry-after": "soon"}), 2.0) == 2.0


def test_meta_records_url_time_and_hash(tmp_path):
    f, _, _ = fetcher(tmp_path, [GOOD])
    resp = f.fetch("pubmed", URL, {"id": "9"})
    meta = json.loads(next(tmp_path.rglob("*.json")).read_text())
    assert meta["url"] == URL + "?id=9" and meta["sha256"] == resp.sha256
    assert datetime.fromisoformat(meta["fetched_at"]).tzinfo is not None


def test_valid_json_names_the_problem_instead_of_raising():
    assert valid_json(b'{"studies": []}') is None
    assert valid_json(b'{"esearchresult": {"count": "0", "idlist": []}}') is None
    assert valid_json(b"[1, 2]") == "expected a JSON object, got list"
    assert valid_json(b'{"error": "API rate limit exceeded"}').startswith("unexpected body")
    assert valid_json(b"<html>").startswith("invalid JSON")
