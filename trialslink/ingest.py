"""Fetch one condition's trials from ClinicalTrials.gov, then their papers from PubMed."""

from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from itertools import batched
from pathlib import Path

from .fetch import Fetcher, Response, load, log, now_iso
from .records import (
    SchemaDrift,
    ctgov_total,
    esearch_result,
    paper_rows,
    trial_rows,
    valid_json,
    valid_xml,
)

CTGOV = "https://clinicaltrials.gov/api/v2/studies"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
# Only the modules we use: smaller pages, and the content hash covers exactly what we read.
FIELDS = (
    "protocolSection.identificationModule|protocolSection.statusModule|"
    "protocolSection.referencesModule|protocolSection.designModule.phases|hasResults"
)
LISTING = "NCTId|LastUpdatePostDate"  # every trial's ID and update day, 1000 to a page
Search = tuple[Response, list[str]]  # a PubMed search and the terms it asked for


class SyncError(RuntimeError):
    """What we hold and what the source says don't reconcile."""


def ctgov_pages(
    f: Fetcher, condition: str, page_size: int, fields: str = FIELDS, since: str | None = None
) -> list[Response]:
    params = {"query.cond": condition, "pageSize": str(page_size), "countTotal": "true"}
    params |= {"fields": fields, "format": "json"}
    if since:  # the query check.py's live check uses: updates posted on or after that day
        params["filter.advanced"] = f"AREA[LastUpdatePostDate]RANGE[{since},MAX]"
    pages: list[Response] = []
    while True:
        pages.append(f.fetch("ctgov", CTGOV, params, validate=valid_json))
        token = json.loads(pages[-1].body).get("nextPageToken")
        if not token:
            return pages
        params = {**params, "pageToken": token}


def search_terms(trials: list[dict]) -> list[str]:
    """Every NCT ID and alias in PubMed's registry field ([si]) and title/abstract ([tiab]), and
    the DOIs trial records cite without a PMID ([aid])."""
    ncts = sorted({n for t in trials for n in [t["nct_id"], *t["aliases"]]})
    refs = [r for t in trials for r in t["references"]]
    dois = sorted({f'"{r["doi"]}"[aid]' for r in refs if r["doi"] and not r["pmid"]})
    return [f"{n}[si] OR {n}[tiab]" for n in ncts] + dois


def esearch(f: Fetcher, terms: list[str]) -> list[Search]:
    url = EUTILS + "esearch.fcgi"
    out = []
    for c in batched(terms, 20):
        form = {"db": "pubmed", "retmode": "json", "retmax": "9999", "term": " OR ".join(c)}
        out.append((f.fetch("pubmed", url, form=form, validate=valid_json), list(c)))
    return out


def efetch(f: Fetcher, pmids: list[str], refresh: bool = False) -> list[Response]:
    url = EUTILS + "efetch.fcgi"
    forms = [{"db": "pubmed", "retmode": "xml", "id": ",".join(c)} for c in batched(pmids, 200)]
    return [f.fetch("pubmed", url, form=x, validate=valid_xml, refresh=refresh) for x in forms]


def papers(
    f: Fetcher,
    manifest: dict,
    trials: list[dict],
    searches: list[Search],
    kept: list[Response],
    again: set[str] = frozenset(),
) -> dict:
    """Fetch the papers the trials cite or the searches found, unless `kept` already holds them
    (and they aren't in `again`). Returns the finished manifest."""
    refs = [r for t in trials for r in t["references"]]
    found = {pmid for s, _ in searches for pmid in esearch_result(s)[1]}
    requested = sorted({r["pmid"] for r in refs if r["pmid"]} | found, key=int)
    have = {p["pmid"] for p in paper_rows(kept)}
    fetches = kept + efetch(f, [p for p in requested if p not in have or p in again])
    # efetch silently drops IDs it can't return. Ask once more for the gaps, past the cache (the
    # gap can be a whole earlier batch), so a failed batch isn't mistaken for missing PMIDs.
    missing = sorted(set(requested) - {p["pmid"] for p in paper_rows(fetches)}, key=int)
    fetches += efetch(f, missing, refresh=True)
    absent = sorted(set(missing) - {p["pmid"] for p in paper_rows(fetches)}, key=int)
    manifest |= {
        "finished_at": now_iso(),
        "esearch": [s.key for s, _ in searches],
        "esearch_terms": {s.key: terms for s, terms in searches},
        "efetch": [x.key for x in fetches],
        "requested_pmids": requested,
        "absent_pmids": absent,
        "requests": dict(f.stats),
    }
    return manifest


def resume(m: dict) -> str:
    """What to run after `m`, the manifest of a run that didn't finish (or of a sync)."""
    if m.get("unfinished") == "since-last" or (m.get("since") and m.get("finished_at")):
        return "run `ingest --since-last` (or `ingest --refresh` to fetch everything)"
    if m.get("synced"):
        return "run `ingest --refresh` again"
    return "run `ingest` again (it resumes)"


def ingest(f: Fetcher, data_dir: Path, condition: str, page_size: int = 100) -> dict:
    path, started = data_dir / "manifest.json", now_iso()
    old = json.loads(path.read_text()) if path.exists() else {}
    # After a sync the cache holds full pages older than the tables: only --refresh is current.
    synced = bool(old.get("since") or old.get("unfinished") or old.get("synced"))
    if synced and not f.refresh:
        raise SyncError(
            f"a plain `ingest` would replay pages older than the last sync; {resume(old)}"
        )
    # Replace any older manifest first, so a run that dies part-way can't pass `check` on old data.
    path.write_text(json.dumps({"condition": condition, "finished_at": None, "synced": synced}))
    log(f"ClinicalTrials.gov: trials for {condition!r}")
    pages = ctgov_pages(f, condition, page_size)
    trials = trial_rows(pages)
    terms = search_terms(trials)
    refs = sum(len(t["references"]) for t in trials)
    log(f"PubMed: {len(terms)} search terms; {refs} references in {len(trials)} trials")
    manifest = {
        "condition": condition,
        "started_at": started,
        "ctgov_pages": [p.key for p in pages],
    }
    manifest = papers(f, manifest, trials, esearch(f, terms), [])
    path.write_text(json.dumps(manifest, indent=1))
    n = len(manifest["requested_pmids"])
    log(f"done: {len(trials)} trials, {n} PMIDs, {len(manifest['absent_pmids'])} absent; {f.stats}")
    return manifest


def ingest_since_last(f: Fetcher, data_dir: Path, page_size: int = 100) -> dict:
    """Fetch only the trials updated since the last run and re-search PubMed only for them.
    Every other trial's update day is compared with ours; any gap stops the run."""
    path, started = data_dir / "manifest.json", now_iso()
    prev = json.loads(path.read_text()) if path.exists() else {}
    if not (prev.get("finished_at") or prev.get("unfinished") == "since-last"):
        raise SyncError("no finished ingest to continue from; run `ingest`")
    if "esearch_terms" not in prev:
        raise SyncError("this ingest predates --since-last; run `ingest` once (served from cache)")
    # Store this run's responses under keys of their own, so no response a kept row was read
    # from is replaced. Mark the run unfinished but keep the last state, so it can run again.
    f.tag = uuid.uuid4().hex
    path.write_text(json.dumps({**prev, "finished_at": None, "unfinished": "since-last"}))
    raw = data_dir / "raw"
    rows = trial_rows(load(raw, "ctgov", k) for k in prev["ctgov_pages"])
    where = prev.get("trial_pages") or {t["nct_id"]: t["raw_key"] for t in rows}
    held = {t["nct_id"]: t for t in rows if where.get(t["nct_id"]) == t["raw_key"]}
    # Update days are days, and maybe not UTC days: start the day before the last run started.
    since = (date.fromisoformat(prev["started_at"][:10]) - timedelta(days=1)).isoformat()
    log(f"ClinicalTrials.gov: every trial's update day, then trials updated since {since}")
    listing = ctgov_pages(f, prev["condition"], 1000, LISTING)
    pages = ctgov_pages(f, prev["condition"], page_size, since=since)
    listed = {t["nct_id"]: t["last_update"] for t in trial_rows(listing)}
    changed = {t["nct_id"]: t for t in trial_rows(pages)}
    undated = {n for n, day in listed.items() if not day}
    undated |= {n for n, t in changed.items() if not t["last_update"]}
    if undated:
        raise SchemaDrift(f"no LastUpdatePostDate, which the sync needs: {sorted(undated)[:3]}")
    if (total := ctgov_total(listing[0])) != len(listed):
        raise SyncError(f"ClinicalTrials.gov reported {total} trials but listed {len(listed)}")
    moved = sorted(n for n, t in changed.items() if listed.get(n) != t["last_update"])
    if moved:
        raise SyncError(f"trials changed while the sync ran: {moved[:3]}; run it again")
    ours = {n: t["last_update"] for n, t in held.items()}
    differ = sorted(n for n, day in listed.items() if n not in changed and ours.get(n) != day)
    if differ:
        raise SyncError(
            f"{len(differ)} trials differ from ours without an update since {since}: "
            f"{differ[:3]}; run `ingest --refresh`"
        )
    # Changed means new content: an update posted on the overlap day may be one we hold.
    hashes = {n: t["content_hash"] for n, t in held.items()}
    dirty = [t for n, t in changed.items() if hashes.get(n) != t["content_hash"]]
    removed = sorted(set(held) - set(listed))
    current = {n: held[n] for n in listed if n in held} | {t["nct_id"]: t for t in dirty}
    trials = [current[n] for n in sorted(current)]
    # Search again for the changed trials' terms, and for every term of a search that also asked
    # for a trial no longer listed (its results hold that trial's papers). Other results stand.
    terms = search_terms(trials)
    kept = [(k, ts) for k, ts in prev["esearch_terms"].items() if set(ts) <= set(terms)]
    redo = set(terms) - {t for _, ts in kept for t in ts} | set(search_terms(dirty))
    fresh = esearch(f, [t for t in terms if t in redo])
    kept = [(load(raw, "pubmed", k), ts) for k, ts in kept if not set(ts) <= redo]
    # Fetch again the papers changed trials cite and the papers the new searches found.
    again = {pmid for s, _ in fresh for pmid in esearch_result(s)[1]}
    again |= {r["pmid"] for t in dirty for r in t["references"] if r["pmid"]}
    found = {pmid for s, _ in kept for pmid in esearch_result(s)[1]}
    wanted = found | {r["pmid"] for t in trials for r in t["references"] if r["pmid"]}
    keep = [load(raw, "pubmed", k) for k in prev["efetch"]]
    keep = [x for x in keep if {p["pmid"] for p in paper_rows([x])} & (wanted - again)]
    keys = {t["raw_key"] for t in trials}
    manifest = {
        "condition": prev["condition"],
        "started_at": started,
        "since": since,
        "ctgov_pages": [
            k for k in dict.fromkeys(prev["ctgov_pages"] + [p.key for p in pages]) if k in keys
        ],
        "ctgov_listing": [p.key for p in listing],
        "trial_pages": {t["nct_id"]: t["raw_key"] for t in trials},
    }
    manifest = papers(f, manifest, trials, kept + fresh, keep, again)
    path.write_text(json.dumps(manifest, indent=1))
    log(
        f"since {since}: {len(dirty)} trials new or changed, {len(removed)} removed; "
        f"{len(fresh)} PubMed searches; {f.stats}"
    )
    return manifest
