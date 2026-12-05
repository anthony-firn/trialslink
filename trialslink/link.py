"""Entity resolution across NCT IDs, PMIDs and DOIs: which papers report which trials, and why."""

from __future__ import annotations

import json
import shutil
from collections import defaultdict
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .fetch import load
from .ids import doi_key
from .records import paper_rows, trial_rows

REVIEW_TYPES = {"Review", "Systematic Review", "Meta-Analysis"}
STRONG = {"ctgov_result", "ctgov_derived", "pubmed_databank"}
EXPLAIN = {
    "ctgov_result": "trial record lists it as a result publication",
    "ctgov_derived": "ClinicalTrials.gov added it from PubMed's registry field",
    "ctgov_background": "trial record cites it as background",
    "pubmed_databank": "PubMed lists this NCT ID in the paper's registry field",
    "pubmed_abstract": "NCT ID appears in the title or abstract",
    "via_doi": "matched through the DOI in the trial's citation",
    "via_alias": "paper names an obsolete NCT ID that was merged into this trial",
    "doi_conflict": "the trial's citation DOI differs from PubMed's DOI for this PMID",
}


def score(evidence: set[str], paper: dict, other_trials: list[str]) -> tuple[str, str]:
    notes = [EXPLAIN[e] for e in sorted(evidence) if e in EXPLAIN]
    review = sorted(REVIEW_TYPES & set(paper["pub_types"]))
    if "doi_conflict" in evidence:
        tier = "low"
    elif evidence & STRONG:
        tier = "medium" if review else "high"
    else:
        tier = "medium" if "pubmed_abstract" in evidence else "low"
    if review:
        notes.append(f"paper is a {review[0].lower()}, so it may only discuss the trial")
    if tier == "low" and other_trials:
        notes.append("PubMed ties the paper to " + ", ".join(other_trials[:3]))
    return tier, "; ".join(notes)


def resolve(trials: list[dict], papers: list[dict]) -> tuple[list[dict], list[dict]]:
    canon = {n: t["nct_id"] for t in trials for n in [t["nct_id"], *t["aliases"]]}
    trial_by_id = {t["nct_id"]: t for t in trials}
    by_pmid = {p["pmid"]: p for p in papers}
    pmids_by_key = defaultdict(set)
    for p in papers:
        pmids_by_key[doi_key(p["doi"])].add(p["pmid"])
    # A key two papers share is ambiguous, so it can't resolve a citation on its own.
    by_doi = {k: v.pop() for k, v in pmids_by_key.items() if k and len(v) == 1}
    evidence: dict[tuple[str, str], set[str]] = defaultdict(set)
    unresolved = []
    for t in trials:  # side 1: what the trial record says
        for ref in t["references"]:
            pmid = ref["pmid"] or by_doi.get(doi_key(ref["doi"]))
            if pmid not in by_pmid:
                unresolved.append({"nct_id": t["nct_id"], **ref})
                continue
            ev = evidence[t["nct_id"], pmid]
            ev.add("ctgov_" + ref["type"].lower())
            if not ref["pmid"]:
                ev.add("via_doi")
            paper_doi = by_pmid[pmid]["doi"]
            if ref["doi"] and paper_doi and doi_key(ref["doi"]) != doi_key(paper_doi):
                ev.add("doi_conflict")
    for p in papers:  # side 2: what the PubMed record says
        for field, tag in (("databank_ncts", "pubmed_databank"), ("text_ncts", "pubmed_abstract")):
            for n in p[field]:
                if n in canon:
                    ev = evidence[canon[n], p["pmid"]]
                    ev.add(tag)
                    if n != canon[n]:
                        ev.add("via_alias")
    links = []
    for (nct, pmid), ev in sorted(evidence.items()):
        t, p = trial_by_id[nct], by_pmid[pmid]
        others = sorted({canon.get(n, n) for n in p["databank_ncts"] + p["text_ncts"]} - {nct})
        tier, reason = score(ev, p, others)
        link = {"nct_id": nct, "pmid": pmid, "doi": p["doi"], "confidence": tier, "reason": reason}
        link["evidence"] = sorted(ev)
        # ctgov, pubmed or ctgov+pubmed: which source(s) know about this link.
        link["found_by"] = "+".join(sorted({e.split("_")[0] for e in ev} & {"ctgov", "pubmed"}))
        link["fetched_at"] = max(t["fetched_at"], p["fetched_at"])
        link["trial_content_hash"] = t["content_hash"]
        link["paper_content_hash"] = p["content_hash"]
        links.append(link)
    return links, unresolved


def write_table(
    rows: list[dict] | pa.Table, path: Path, partition: str | None = None, group_rows: int = 2**20
) -> None:
    shutil.rmtree(path, ignore_errors=True)
    table = rows if isinstance(rows, pa.Table) else pa.Table.from_pylist(rows)
    if partition:
        # min = max: fill each row group before starting the next, as write_table does.
        groups = {"min_rows_per_group": group_rows, "max_rows_per_group": group_rows}
        pq.write_to_dataset(table, path, partition_cols=[partition], **groups)
    else:
        path.mkdir(parents=True)
        pq.write_table(table, path / "part-0.parquet", row_group_size=group_rows)


def connect(data_dir: Path) -> duckdb.DuckDBPyConnection:
    """DuckDB views over the Parquet tables."""
    con = duckdb.connect()
    for name in ("trials", "papers", "links"):
        glob = str(data_dir / "tables" / name / "**" / "*.parquet").replace("'", "''")
        sql = f"SELECT * FROM read_parquet('{glob}', hive_partitioning = true)"
        con.execute(f"CREATE VIEW {name} AS {sql}")
    return con


def build(data_dir: Path) -> dict:
    manifest = json.loads((data_dir / "manifest.json").read_text())
    if not manifest.get("finished_at"):
        raise SystemExit("the last ingest did not finish; run `ingest` again (it resumes)")
    raw = data_dir / "raw"
    trials = trial_rows(load(raw, "ctgov", k) for k in manifest["ctgov_pages"])
    # The retry fetch in ingest can return a paper twice; keep one row per PMID.
    papers = paper_rows(load(raw, "pubmed", k) for k in manifest["efetch"])
    papers = list({p["pmid"]: p for p in papers}.values())
    links, unresolved = resolve(trials, papers)
    tables = data_dir / "tables"
    # Partition keys are values a refresh rarely changes (start year, publication year), so an
    # incremental refresh would rewrite only the partitions it touches. Status changes over a
    # trial's life, so it isn't a key. (This version rewrites everything; the data is small.)
    for t in trials:
        t["n_references"] = len(t.pop("references"))
    write_table(trials, tables / "trials", "start_year")
    write_table(papers, tables / "papers", "pub_year")
    write_table(links, tables / "links")
    (tables / "unresolved_refs.json").write_text(json.dumps(unresolved, indent=1))
    return {"trials": len(trials), "papers": len(papers), "links": len(links)}
