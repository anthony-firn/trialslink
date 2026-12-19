"""Completeness and freshness checks that fail loudly.

A recent fetch time doesn't prove nothing is missing, so most checks compare counts and IDs
with what the sources said, not only clocks.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from .fetch import Fetcher, FetchError, load, sha256
from .ingest import CTGOV
from .link import connect
from .records import ctgov_total, esearch_result, trial_rows, valid_json


@dataclass
class Check:
    name: str
    status: str  # PASS, WARN or FAIL
    detail: str


def run_checks(data_dir: Path, max_age_days: float, live: Fetcher | None = None) -> list[Check]:
    out: list[Check] = []

    def add(name: str, ok: bool, detail: str, warn: bool = False) -> None:
        out.append(Check(name, "PASS" if ok else ("WARN" if warn else "FAIL"), detail))

    path = data_dir / "manifest.json"
    m = json.loads(path.read_text()) if path.exists() else {}
    if not m.get("finished_at"):
        add("ingest_finished", False, "no finished ingest; run `ingest` (it resumes)")
        return out
    add("ingest_finished", True, f"{m['condition']!r} finished {m['finished_at']}")

    # After --since-last, the trial list and update days come from a listing; else the pages.
    listing = m.get("ctgov_listing", m["ctgov_pages"])
    ctgov = list(dict.fromkeys(m["ctgov_pages"] + listing))
    resps, bad = {}, []
    for source, keys in (("ctgov", ctgov), ("pubmed", m["esearch"] + m["efetch"])):
        for key in keys:
            try:
                resps[key] = load(data_dir / "raw", source, key)
                if sha256(resps[key].body) != resps[key].sha256:
                    bad.append(key)
            except FileNotFoundError:
                bad.append(key)
    detail = f"{len(bad)} of {len(resps)} raw responses missing or altered: {bad[:3]}"
    add("cache_integrity", not bad, detail)
    if bad:
        return out

    oldest = min(resps[k].fetched_at for k in listing + m["efetch"])
    age = (datetime.now(UTC) - datetime.fromisoformat(oldest)).total_seconds() / 86400
    add("cache_fresh", age <= max_age_days, f"oldest response {age:.1f} days old ({oldest})")

    if not (data_dir / "tables" / "links").exists():
        add("tables_built", False, "no tables; run `link`")
        return out
    con = connect(data_dir)

    def one(sql: str, *params: object) -> int:
        return con.execute(sql, list(params)).fetchone()[0]

    pages = [resps[k] for k in listing]
    reported, rows = ctgov_total(pages[0]), one("SELECT count(*) FROM trials")
    unique = one("SELECT count(DISTINCT nct_id) FROM trials")
    more = json.loads(pages[-1].body).get("nextPageToken")
    detail = f"ClinicalTrials.gov reported {reported}; tables hold {rows} rows, {unique} unique"
    add("ctgov_complete", reported == unique == rows and not more, detail)

    results = [esearch_result(resps[k]) for k in m["esearch"]]
    short = sum(hits > len(ids) for hits, ids in results)
    add("pubmed_search_complete", not short, f"{short} searches returned fewer IDs than hits")

    have = {r[0] for r in con.execute("SELECT pmid FROM papers").fetchall()}
    unexplained = sorted(set(m["requested_pmids"]) - have - set(m["absent_pmids"]))
    detail = f"{len(have)} papers stored; requested but missing: {unexplained[:5]}"
    add("pubmed_complete", not unexplained, detail)
    absent = m["absent_pmids"]
    detail = f"{len(absent)} PMIDs have no PubMed record (asked twice): {absent[:5]}"
    add("pubmed_absent", not absent, detail, warn=True)

    missing = one("""SELECT count(*) FROM (
        SELECT source, source_url, fetched_at, content_hash FROM trials UNION ALL
        SELECT source, source_url, fetched_at, content_hash FROM papers)
        WHERE source IS NULL OR source_url IS NULL OR fetched_at IS NULL OR content_hash IS NULL""")
    orphans = one("""SELECT count(*) FROM links l
        LEFT JOIN trials t ON t.nct_id = l.nct_id AND t.content_hash = l.trial_content_hash
        LEFT JOIN papers p ON p.pmid = l.pmid AND p.content_hash = l.paper_content_hash
        WHERE t.nct_id IS NULL OR p.pmid IS NULL""")
    stale = one(
        """SELECT count(*) FROM (SELECT raw_key FROM trials UNION ALL
        SELECT raw_key FROM papers) WHERE NOT list_contains(?, raw_key)""",
        m["ctgov_pages"] + m["efetch"],
    )
    detail = (
        f"{missing} rows without provenance; {orphans} links not traceable to a stored "
        f"record; {stale} rows not from the latest ingest (re-run `link`)"
    )
    add("provenance", missing == orphans == stale == 0, detail)

    dup_papers = one("SELECT count(*) - count(DISTINCT pmid) FROM papers")
    dup_links = one("SELECT count(*) - count(DISTINCT (nct_id, pmid)) FROM links")
    detail = f"{dup_papers} duplicate PMIDs in papers; {dup_links} duplicate (trial, paper) links"
    add("unique_keys", dup_papers == dup_links == 0, detail)

    # Every link whose paper names the trial carries the decision and the evidence behind it.
    unexplained = one("""SELECT count(*) FROM links
        WHERE list_has_any(evidence, ['pubmed_abstract', 'pubmed_databank'])
        AND (role IS NULL OR role_rule IS NULL OR role_where IS NULL OR role_text IS NULL)""")
    detail = f"{unexplained} links where the paper names the trial lack a role, rule, place or text"
    add("role_evidence", unexplained == 0, detail)

    if live is not None:
        try:
            live_checks(live, m["condition"], con, min(p.fetched_at for p in pages), add)
        except FetchError as e:
            add("source_reachable", False, f"could not ask ClinicalTrials.gov: {e}")
    return out


def live_checks(
    f: Fetcher, condition: str, con: duckdb.DuckDBPyConnection, snapshot: str, add: Callable
) -> None:
    """Ask ClinicalTrials.gov what changed since our snapshot: two small requests."""
    day = snapshot[:10]
    base = {"query.cond": condition, "countTotal": "true", "format": "json"}
    now = f.fetch("ctgov", CTGOV, base | {"pageSize": "1", "fields": "NCTId"}, validate=valid_json)
    ours = con.execute("SELECT count(*) FROM trials").fetchone()[0]
    add("source_count", ctgov_total(now) == ours, f"source has {ctgov_total(now)}; we hold {ours}")
    query = base | {"pageSize": "1000", "fields": "NCTId|LastUpdatePostDate"}
    query["filter.advanced"] = f"AREA[LastUpdatePostDate]RANGE[{day},MAX]"
    since = trial_rows([f.fetch("ctgov", CTGOV, query, validate=valid_json)])
    held = con.execute("SELECT nct_id, last_update FROM trials WHERE last_update >= ?", [day])
    changed = sorted(
        n for n, _ in {(t["nct_id"], t["last_update"]) for t in since} - set(held.fetchall())
    )
    detail = f"{len(changed)} trials updated upstream since {day} differ from ours: {changed[:5]}"
    add("source_unchanged", not changed, detail)
