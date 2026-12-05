"""Fetch one condition's trials from ClinicalTrials.gov, then their papers from PubMed."""

from __future__ import annotations

import json
from itertools import batched
from pathlib import Path

from .fetch import Fetcher, Response, log, now_iso
from .records import esearch_result, paper_rows, trial_rows, valid_json, valid_xml

CTGOV = "https://clinicaltrials.gov/api/v2/studies"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
# Only the modules we use: smaller pages, and the content hash covers exactly what we read.
FIELDS = (
    "protocolSection.identificationModule|protocolSection.statusModule|"
    "protocolSection.referencesModule|protocolSection.designModule.phases|hasResults"
)


def ctgov_pages(f: Fetcher, condition: str, page_size: int) -> list[Response]:
    params = {"query.cond": condition, "pageSize": str(page_size), "countTotal": "true"}
    params |= {"fields": FIELDS, "format": "json"}
    pages: list[Response] = []
    while True:
        pages.append(f.fetch("ctgov", CTGOV, params, validate=valid_json))
        token = json.loads(pages[-1].body).get("nextPageToken")
        if not token:
            return pages
        params = {**params, "pageToken": token}


def esearch(f: Fetcher, terms: list[str]) -> list[Response]:
    forms = [
        {"db": "pubmed", "retmode": "json", "retmax": "9999", "term": " OR ".join(c)}
        for c in batched(terms, 20)
    ]
    return [f.fetch("pubmed", EUTILS + "esearch.fcgi", form=x, validate=valid_json) for x in forms]


def efetch(f: Fetcher, pmids: list[str], refresh: bool = False) -> list[Response]:
    url = EUTILS + "efetch.fcgi"
    forms = [{"db": "pubmed", "retmode": "xml", "id": ",".join(c)} for c in batched(pmids, 200)]
    return [f.fetch("pubmed", url, form=x, validate=valid_xml, refresh=refresh) for x in forms]


def ingest(f: Fetcher, data_dir: Path, condition: str, page_size: int = 100) -> dict:
    path, started = data_dir / "manifest.json", now_iso()
    # Replace any older manifest first, so a run that dies part-way can't pass `check` on old data.
    path.write_text(json.dumps({"condition": condition, "finished_at": None}))
    log(f"ClinicalTrials.gov: trials for {condition!r}")
    pages = ctgov_pages(f, condition, page_size)
    trials = trial_rows(pages)
    refs = [r for t in trials for r in t["references"]]
    # Search PubMed's registry field ([si]) and title/abstract ([tiab]) for every NCT ID and alias,
    # and its article-ID field for DOIs that trial records cite without a PMID.
    ncts = sorted({n for t in trials for n in [t["nct_id"], *t["aliases"]]})
    terms = [f"{n}[si] OR {n}[tiab]" for n in ncts]
    terms += sorted({f'"{r["doi"]}"[aid]' for r in refs if r["doi"] and not r["pmid"]})
    log(f"PubMed: {len(terms)} search terms; {len(refs)} references in {len(trials)} trials")
    searches = esearch(f, terms)
    found = {pmid for s in searches for pmid in esearch_result(s)[1]}
    requested = sorted({r["pmid"] for r in refs if r["pmid"]} | found, key=int)
    fetches = efetch(f, requested)
    # efetch silently drops IDs it can't return. Ask once more for the gaps, past the cache (the
    # gap can be a whole earlier batch), so a failed batch isn't mistaken for missing PMIDs.
    missing = sorted(set(requested) - {p["pmid"] for p in paper_rows(fetches)}, key=int)
    fetches += efetch(f, missing, refresh=True)
    absent = sorted(set(missing) - {p["pmid"] for p in paper_rows(fetches)}, key=int)
    manifest = {
        "condition": condition,
        "started_at": started,
        "finished_at": now_iso(),
        "ctgov_pages": [p.key for p in pages],
        "esearch": [s.key for s in searches],
        "efetch": [x.key for x in fetches],
        "requested_pmids": requested,
        "absent_pmids": absent,
        "requests": dict(f.stats),
    }
    path.write_text(json.dumps(manifest, indent=1))
    log(f"done: {len(trials)} trials, {len(requested)} PMIDs, {len(absent)} absent; {f.stats}")
    return manifest
