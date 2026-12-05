# trialslink report: Duchenne muscular dystrophy

Ingest from 2026-12-05T17:52:34+00:00 to 2026-12-05T17:52:57+00:00 (UTC). Requests: {'requests': 36}.

## Counts

| what | n |
|---|---|
| trials | 507 |
| completed_trials | 245 |
| completed_with_results_posted | 78 |
| completed_without_high_or_medium_link | 148 |
| papers | 732 |
| papers_without_link | 0 |
| links | 884 |

Trial references with no PubMed record to link to: 10.
Requested PMIDs that PubMed has no record for (confirmed on retry): 0.

Links by tier and by which source knows about them (`found_by`):

| confidence | found_by | links |
|---|---|---|
| high | ctgov | 48 |
| high | ctgov+pubmed | 159 |
| low | ctgov | 620 |
| medium | ctgov | 10 |
| medium | ctgov+pubmed | 8 |
| medium | pubmed | 39 |

## Labelled sample

20 links, taken in turn from each tier in a fixed order (md5 of the IDs), each labelled
with a reason in `labels.csv` (labels drafted with AI assistance). A link is correct when the
paper reports this trial: its results, its protocol, or an analysis of its data. With about 7
links per tier, treat these rates as rough.

| tier | correct | judged | precision |
|---|---|---|---|
| high | 7 | 7 | 100% |
| medium | 3 | 7 | 43% |
| low | 2 | 5 | 40% |

## Parquet layout comparison

The trials table written 4 ways, same rows. Median of 15 warm runs per query, in ms,
DuckDB 2.0.1, one shared machine. Each query runs on all threads; the last column
repeats q3 on one thread. Tables marked synthetic copy each real row N times with a suffixed NCT
ID: the real distribution at N times the volume, but copies compress better than real data.

**real rows**

| layout | files | row groups | KB | q1 count by status | q2 started 2015-2020 | q3 completed, no confident link | q3 on 1 thread |
|---|---|---|---|---|---|---|---|
| one file | 1 | 1 | 72 | 1.45 | 1.07 | 4.46 | 3.86 |
| one file, 64k-row groups | 1 | 1 | 72 | 1.48 | 1.2 | 4.67 | 3.81 |
| by start_year | 29 | 29 | 223 | 3.57 | 2.55 | 9.02 | 8.7 |
| by status | 11 | 11 | 127 | 2.18 | 2.11 | 5.53 | 3.95 |

**synthetic: real rows x 1000**

| layout | files | row groups | KB | q1 count by status | q2 started 2015-2020 | q3 completed, no confident link | q3 on 1 thread |
|---|---|---|---|---|---|---|---|
| one file | 1 | 1 | 2391 | 4.21 | 2.25 | 136.51 | 110.82 |
| one file, 64k-row groups | 1 | 8 | 3197 | 3.19 | 1.9 | 61.28 | 121.0 |
| by start_year | 29 | 29 | 3478 | 4.29 | 2.82 | 58.74 | 123.52 |
| by status | 11 | 11 | 2966 | 2.28 | 2.88 | 124.59 | 107.06 |
