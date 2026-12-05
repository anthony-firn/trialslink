"""Report: counts, precision on a labelled sample, and a Parquet layout comparison."""

from __future__ import annotations

import csv
import json
import statistics
import tempfile
import time
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from .link import connect, write_table

COUNTS = """SELECT
    (SELECT count(*) FROM trials) AS trials,
    (SELECT count(*) FROM trials WHERE status = 'COMPLETED') AS completed_trials,
    (SELECT count(*) FROM trials WHERE status = 'COMPLETED' AND has_results)
        AS completed_with_results_posted,
    (SELECT count(*) FROM trials t WHERE status = 'COMPLETED' AND NOT EXISTS (
        SELECT 1 FROM links l WHERE l.nct_id = t.nct_id AND l.confidence <> 'low'))
        AS completed_without_high_or_medium_link,
    (SELECT count(*) FROM papers) AS papers,
    (SELECT count(*) FROM papers p WHERE NOT EXISTS (
        SELECT 1 FROM links l WHERE l.pmid = p.pmid)) AS papers_without_link,
    (SELECT count(*) FROM links) AS links"""
BY_TIER = "SELECT confidence, found_by, count(*) AS links FROM links GROUP BY ALL ORDER BY ALL"
# The tiers in turn (high, medium, low, high, ...), each in a fixed pseudo-random order.
SAMPLE = """SELECT * EXCLUDE (k) FROM (SELECT l.nct_id, l.pmid, l.confidence, l.found_by, l.reason,
        t.title AS trial_title, p.title AS paper_title, p.pub_year,
        array_to_string(p.pub_types, '; ') AS pub_types,
        row_number() OVER (PARTITION BY l.confidence ORDER BY md5(l.nct_id || l.pmid)) AS k
    FROM links l JOIN trials t USING (nct_id) JOIN papers p USING (pmid))
    ORDER BY k, list_position(['high', 'medium', 'low'], confidence) LIMIT ?"""
# name: (partition column, max rows per row group). 2**20 is pyarrow's default.
LAYOUTS = {
    "one file": (None, 2**20),
    "one file, 64k-row groups": (None, 2**16),
    "by start_year": ("start_year", 2**20),
    "by status": ("status", 2**20),
}
Q3 = "q3 completed, no confident link"
LAYOUT_QUERIES = {
    "q1 count by status": "SELECT status, count(*) FROM trials GROUP BY status",
    "q2 started 2015-2020": "SELECT count(*) FROM trials WHERE start_year BETWEEN 2015 AND 2020",
    Q3: """SELECT count(*) FROM trials t
        WHERE status = 'COMPLETED' AND NOT EXISTS (SELECT 1 FROM links l
        WHERE l.nct_id = t.nct_id AND l.confidence <> 'low')""",
}


def md_table(header: list[str], rows: list) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def sample(con: duckdb.DuckDBPyConnection, n: int) -> list[dict]:
    cur = con.execute(SAMPLE, [n])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def precision(rows: list[dict]) -> list[tuple]:
    """Per tier: correct, judged, precision. 'unsure' labels count in neither."""
    out = []
    for tier in ("high", "medium", "low"):
        judged = [r["label"] for r in rows if r["confidence"] == tier]
        judged = [label for label in judged if label in ("correct", "wrong")]
        ok = judged.count("correct")
        out.append((tier, ok, len(judged), f"{ok / len(judged):.0%}" if judged else "n/a"))
    return out


def time_query(con: duckdb.DuckDBPyConnection, sql: str, runs: int) -> float:
    con.execute(sql).fetchall()  # warm-up, so every layout starts with its files in the OS cache
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        con.execute(sql).fetchall()
        times.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(times), 2)


def layout_comparison(data_dir: Path, scale: int = 1, runs: int = 15) -> list[dict]:
    """Write the trials table in each of the LAYOUTS and time the same queries on each."""
    src = connect(data_dir)
    # Copies get suffixed NCT IDs, so scale > 1 is synthetic volume with the real distribution.
    copy = "SELECT * REPLACE (nct_id || '-' || i AS nct_id) FROM {}, range({}) r(i)"
    trials = src.sql(copy.format("trials", scale)).to_arrow_table()
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        write_table(src.sql(copy.format("links", scale)).to_arrow_table(), Path(tmp, "links"))
        for i, (layout, (partition, group_rows)) in enumerate(LAYOUTS.items()):
            path = Path(tmp, f"layout{i}")
            write_table(trials, path, partition, group_rows)
            files = list(path.rglob("*.parquet"))
            con = duckdb.connect()
            con.execute(f"CREATE VIEW trials AS FROM read_parquet('{path}/**/*.parquet')")
            con.execute(f"CREATE VIEW links AS FROM read_parquet('{tmp}/links/*.parquet')")
            groups = sum(pq.ParquetFile(f).num_row_groups for f in files)
            row = {"layout": layout, "files": len(files), "row groups": groups}
            row["KB"] = sum(f.stat().st_size for f in files) // 1024
            for name, sql in LAYOUT_QUERIES.items():
                row[name] = time_query(con, sql, runs)
            # The same join on one thread: shows how much of q3's time is parallel reading.
            con.execute("SET threads = 1")
            row["q3 on 1 thread"] = time_query(con, LAYOUT_QUERIES[Q3], runs)
            results.append(row)
    return results


def write_report(data_dir: Path, out: Path, n: int = 20, scales: tuple[int, ...] = (1,)) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    con = connect(data_dir)
    m = json.loads((data_dir / "manifest.json").read_text())
    unresolved = json.loads((data_dir / "tables" / "unresolved_refs.json").read_text())
    labels = {}
    if (out / "labels.csv").exists():
        rows = csv.DictReader((out / "labels.csv").read_text().splitlines())
        labels = {(r["nct_id"], r["pmid"]): r for r in rows}
    rows = sample(con, n)
    for r in rows:
        label = labels.get((r["nct_id"], r["pmid"]), {})
        r["label"], r["why"] = label.get("label", ""), label.get("why", "")
    with (out / "sample.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    cur = con.execute(COUNTS)
    counts = list(zip([d[0] for d in cur.description], cur.fetchone(), strict=True))
    layouts = []
    for scale in scales:
        res = layout_comparison(data_dir, scale)
        title = "real rows" if scale == 1 else f"synthetic: real rows x {scale}"
        layouts.append(f"**{title}**\n\n{md_table(list(res[0]), [r.values() for r in res])}")
    layouts_md = "\n\n".join(layouts)
    text = f"""# trialslink report: {m["condition"]}

Ingest from {m["started_at"]} to {m["finished_at"]} (UTC). Requests: {m["requests"]}.

## Counts

{md_table(["what", "n"], counts)}

Trial references with no PubMed record to link to: {len(unresolved)}.
Requested PMIDs that PubMed has no record for (confirmed on retry): {len(m["absent_pmids"])}.

Links by tier and by which source knows about them (`found_by`):

{md_table(["confidence", "found_by", "links"], con.execute(BY_TIER).fetchall())}

## Labelled sample

{len(rows)} links, taken in turn from each tier in a fixed order (md5 of the IDs), each labelled
with a reason in `labels.csv` (labels drafted with AI assistance). A link is correct when the
paper reports this trial: its results, its protocol, or an analysis of its data. With about 7
links per tier, treat these rates as rough.

{md_table(["tier", "correct", "judged", "precision"], precision(rows))}

## Parquet layout comparison

The trials table written {len(LAYOUTS)} ways, same rows. Median of 15 warm runs per query, in ms,
DuckDB {duckdb.__version__}, one shared machine. Each query runs on all threads; the last column
repeats q3 on one thread. Tables marked synthetic copy each real row N times with a suffixed NCT
ID: the real distribution at N times the volume, but copies compress better than real data.

{layouts_md}
"""
    (out / "REPORT.md").write_text(text)
    return out / "REPORT.md"
