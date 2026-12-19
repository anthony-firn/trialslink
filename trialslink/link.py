"""Entity resolution across NCT IDs, PMIDs and DOIs: which papers report which trials, and why."""

from __future__ import annotations

import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from .fetch import load, now_iso
from .ids import doi_key
from .ingest import resume
from .mentions import CITED, REGISTRATION, decide
from .records import SchemaDrift, paper_rows, trial_rows

REVIEW_TYPES = {"Review", "Systematic Review", "Meta-Analysis"}
# A registration statement in the abstract is as direct as PubMed's registry field.
STRONG = {"ctgov_result", "ctgov_derived", "pubmed_databank", "pubmed_registration"}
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
# What the deciding mention adds to the reason (mentions.py). Rules the notes above already
# explain (registry field, review) add nothing.
ROLE_NOTES = {
    "registration_section": "the abstract's registration section gives this NCT ID",
    "registration_statement": "the abstract gives it as the study's registration",
    "this_study": "the abstract names it as this paper's study",
    "other_trial": "the abstract names it as another trial",
    "uses_data": "the abstract says the paper uses the trial's data or participants",
    "title": "the title names it",
    "methods_section": "the abstract names it in its methods or aims",
    "no_cue": "nothing near the mention says whose trial it is",
}


def score(
    evidence: set[str], paper: dict, other_trials: list[str], rule: str | None = None
) -> tuple[str, str]:
    notes = [EXPLAIN[e] for e in sorted(evidence) if e in EXPLAIN]
    notes += [ROLE_NOTES[rule]] if rule in ROLE_NOTES else []
    review = sorted(REVIEW_TYPES & set(paper["pub_types"]))
    if "doi_conflict" in evidence:
        tier = "low"
    elif "pubmed_cites" in evidence:
        # The paper's own words say it cites the trial. Only the sponsor listing it as a result
        # keeps the link above low: then the two sources disagree.
        tier = "medium" if "ctgov_result" in evidence else "low"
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
    decided: dict[tuple[str, str], dict] = {}
    for p in papers:  # side 2: what the PubMed record says
        for field, tag in (("databank_ncts", "pubmed_databank"), ("text_ncts", "pubmed_abstract")):
            for n in p[field]:
                if n in canon:
                    ev = evidence[canon[n], p["pmid"]]
                    ev.add(tag)
                    if n != canon[n]:
                        ev.add("via_alias")
        # Does the paper name the trial as its own or as another one? (mentions.py)
        named = defaultdict(list)
        for m in p["mentions"]:
            if m["nct_id"] in canon:
                named[canon[m["nct_id"]]].append(m)
        for nct, mentions in named.items():
            m = decided[nct, p["pmid"]] = decide(mentions)
            if m["rule"] in REGISTRATION:
                evidence[nct, p["pmid"]].add("pubmed_registration")
            elif m["role"] == CITED:
                evidence[nct, p["pmid"]].add("pubmed_cites")
    links = []
    for (nct, pmid), ev in sorted(evidence.items()):
        t, p = trial_by_id[nct], by_pmid[pmid]
        others = sorted({canon.get(n, n) for n in p["databank_ncts"] + p["text_ncts"]} - {nct})
        m = decided.get((nct, pmid), {})
        tier, reason = score(ev, p, others, m.get("rule"))
        link = {"nct_id": nct, "pmid": pmid, "doi": p["doi"], "confidence": tier, "reason": reason}
        link["evidence"] = sorted(ev)
        # ctgov, pubmed or ctgov+pubmed: which source(s) know about this link.
        link["found_by"] = "+".join(sorted({e.split("_")[0] for e in ev} & {"ctgov", "pubmed"}))
        # The paper's side of the decision, with its evidence: none if the paper doesn't name it.
        link["role"], link["role_rule"] = m.get("role"), m.get("rule")
        link["role_where"] = ": ".join(filter(None, [m["where"], m["section"]])) if m else None
        link["role_text"] = m.get("text")
        link["fetched_at"] = max(t["fetched_at"], p["fetched_at"])
        link["trial_content_hash"] = t["content_hash"]
        link["paper_content_hash"] = p["content_hash"]
        links.append(link)
    return links, unresolved


STR, LIST = pa.string(), pa.list_(pa.string())
PROVENANCE = [(c, STR) for c in ("source", "source_url", "fetched_at", "raw_key", "content_hash")]
MENTION = pa.struct([(c, STR) for c in ("nct_id", "where", "section", "rule", "role", "text")])
# The tables' columns, declared: rows and stored files that don't match fail (schema drift).
SCHEMAS = {
    "trials": pa.schema(
        [("nct_id", STR), ("aliases", LIST), ("title", STR), ("status", STR)]
        + [("start_year", pa.int64()), ("last_update", STR), ("has_results", pa.bool_())]
        + [("phases", LIST), *PROVENANCE, ("n_references", pa.int64())]
    ),
    "papers": pa.schema(
        [("pmid", STR), ("doi", STR), ("title", STR), ("journal", STR), ("pub_year", pa.int64())]
        + [("pub_types", LIST), ("databank_ncts", LIST), ("text_ncts", LIST)]
        + [("mentions", pa.list_(MENTION)), *PROVENANCE]
    ),
    "links": pa.schema(
        [("nct_id", STR), ("pmid", STR), ("doi", STR), ("confidence", STR), ("reason", STR)]
        + [("evidence", LIST), ("found_by", STR), ("role", STR), ("role_rule", STR)]
        + [("role_where", STR), ("role_text", STR), ("fetched_at", STR)]
        + [("trial_content_hash", STR), ("paper_content_hash", STR)]
    ),
}
KEYS = {"trials": ("nct_id",), "papers": ("pmid",), "links": ("nct_id", "pmid")}
PARTITIONS = {"trials": "start_year", "papers": "pub_year", "links": None}
HIVE_NULL = "__HIVE_DEFAULT_PARTITION__"  # pyarrow's directory name for a null partition value


def to_table(rows: list[dict], name: str) -> pa.Table:
    schema = SCHEMAS[name]
    for r in rows:
        if set(r) != set(schema.names):
            extra, gone = sorted(set(r) - set(schema.names)), sorted(set(schema.names) - set(r))
            raise SchemaDrift(f"{name} rows: new columns {extra}, missing columns {gone}")
    return pa.Table.from_pylist(rows, schema=schema)


def drift(ours: pa.Schema, theirs: pa.Schema) -> str:
    a, b = {f.name: f.type for f in ours}, {f.name: f.type for f in theirs}
    diff = [f"new column {c}" for c in b if c not in a] + [f"no {c}" for c in a if c not in b]
    diff += [f"{c} is {b[c]}, not {a[c]}" for c in a if c in b and a[c] != b[c]]
    return ", ".join(diff) or "columns in another order"


def stored(path: Path, name: str) -> dict[str, pa.Table]:
    """A table's files grouped by partition directory ("" if unpartitioned), with the partition
    column put back. Fails on any file whose columns differ from the declared ones."""
    schema, partition = SCHEMAS[name], PARTITIONS[name]
    want = schema.remove(schema.get_field_index(partition)) if partition else schema
    parts: dict[str, list[pa.Table]] = defaultdict(list)
    for f in sorted(path.glob("*/*.parquet" if partition else "*.parquet")):
        t = pq.read_table(f, schema=None).replace_schema_metadata(None)
        if t.schema != want:
            raise SchemaDrift(f"{f}: {drift(want, t.schema)}; run `link --rebuild`")
        if partition:
            value = f.parent.name.split("=", 1)[1]
            column = pa.array([None if value == HIVE_NULL else value] * len(t)).cast(pa.int64())
            t = t.append_column(schema.field(partition), column).select(schema.names)
        parts[f.parent.name if partition else ""].append(t)
    return {k: pa.concat_tables(v) for k, v in parts.items()}


def upsert(rows: list[dict], path: Path, name: str) -> tuple[list[dict], int]:
    """Make the table at `path` hold exactly `rows`, rewriting only the partitions whose rows
    changed. Returns one change-log entry per key added, updated or removed, and the number of
    partitions written. Running it again with the same rows changes nothing."""
    partition, key = PARTITIONS[name], KEYS[name]
    new, old = to_table(rows, name), stored(path, name)
    want: dict[str, pa.Table] = {"": new}
    if partition:
        values = new.column(partition).to_pylist()
        names = [f"{partition}={HIVE_NULL if v is None else v}" for v in values]
        want = {d: new.take([i for i, x in enumerate(names) if x == d]) for d in sorted(set(names))}

    def same(a: pa.Table, b: pa.Table) -> bool:
        def canon(t: pa.Table) -> list[str]:
            return sorted(json.dumps(r, sort_keys=True) for r in t.to_pylist())

        return canon(a) == canon(b)

    written = 0
    for part in sorted(set(old) | set(want)):
        if part in old and part in want and same(old[part], want[part]):
            continue
        shutil.rmtree(path / part, ignore_errors=True)
        if part in want:
            write_table(want[part], path / part if not partition else path, partition, append=True)
        written += 1
    before = {tuple(r[k] for k in key): r for t in old.values() for r in t.to_pylist()}
    after = {tuple(r[k] for k in key): r for r in new.to_pylist()}
    log = []
    for k in sorted(before.keys() | after.keys()):
        a, b = before.get(k), after.get(k)
        if a == b:
            continue
        entry = {"table": name, "key": k[0] if len(k) == 1 else list(k)}
        entry["change"] = "added" if a is None else "removed" if b is None else "updated"
        if a and b:
            entry["columns"] = [c for c in new.schema.names if a[c] != b[c]]
        log.append(entry)
    return log, written


def write_table(
    rows: list[dict] | pa.Table,
    path: Path,
    partition: str | None = None,
    group_rows: int = 2**20,
    append: bool = False,
) -> None:
    """Write a table, replacing the directory (or, with `append`, adding to it)."""
    if not append:
        shutil.rmtree(path, ignore_errors=True)
    table = rows if isinstance(rows, pa.Table) else pa.Table.from_pylist(rows)
    if partition:
        # min = max: fill each row group before starting the next, as write_table does.
        groups = {"min_rows_per_group": group_rows, "max_rows_per_group": group_rows}
        pq.write_to_dataset(table, path, partition_cols=[partition], **groups)
    else:
        path.mkdir(parents=True, exist_ok=append)
        pq.write_table(table, path / "part-0.parquet", row_group_size=group_rows)


def connect(data_dir: Path) -> duckdb.DuckDBPyConnection:
    """DuckDB views over the Parquet tables."""
    con = duckdb.connect()
    for name in ("trials", "papers", "links"):
        glob = str(data_dir / "tables" / name / "**" / "*.parquet").replace("'", "''")
        sql = f"SELECT * FROM read_parquet('{glob}', hive_partitioning = true)"
        con.execute(f"CREATE VIEW {name} AS {sql}")
    return con


def build(data_dir: Path, rebuild: bool = False) -> dict:
    manifest = json.loads((data_dir / "manifest.json").read_text())
    if not manifest.get("finished_at"):
        raise SystemExit(f"the last ingest did not finish; {resume(manifest)}")
    raw = data_dir / "raw"
    trials = trial_rows(load(raw, "ctgov", k) for k in manifest["ctgov_pages"])
    if "trial_pages" in manifest:  # after --since-last, older pages also hold replaced versions
        trials = [t for t in trials if manifest["trial_pages"].get(t["nct_id"]) == t["raw_key"]]
    # One row per requested PMID: the retry fetch in ingest can return a paper twice, and a paper
    # fetched again by --since-last comes later in the list than the copy it replaces.
    wanted = set(manifest["requested_pmids"])
    papers = paper_rows(load(raw, "pubmed", k) for k in manifest["efetch"])
    papers = list({p["pmid"]: p for p in papers if p["pmid"] in wanted}.values())
    links, unresolved = resolve(trials, papers)
    tables = data_dir / "tables"
    # Partition keys are values a refresh rarely changes (start year, publication year), so an
    # update rewrites only the partitions it touches. Status changes over a trial's life, so it
    # isn't a key.
    for t in trials:
        t["n_references"] = len(t.pop("references"))
    log, written = [], 0
    for name, rows in (("trials", trials), ("papers", papers), ("links", links)):
        if rebuild:
            write_table(to_table(rows, name), tables / name, PARTITIONS[name])
            log.append({"table": name, "change": "rebuilt", "rows": len(rows)})
            continue
        changes, n = upsert(rows, tables / name, name)
        log, written = log + changes, written + n
    (tables / "unresolved_refs.json").write_text(json.dumps(unresolved, indent=1))
    at = now_iso()
    with (tables / "changes.jsonl").open("a") as fh:
        fh.writelines(json.dumps({"at": at, **c}) + "\n" for c in log)
    counts = {"trials": len(trials), "papers": len(papers), "links": len(links)}
    changed = Counter(c["change"] for c in log)
    return counts | dict(changed) | {"partitions_written": written}
