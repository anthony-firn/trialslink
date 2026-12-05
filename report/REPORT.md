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

## Hand-checked sample

20 links, taken in turn from each tier in a fixed order (md5 of the IDs). A link is
correct when the paper reports this trial: its results, its protocol, or an analysis of its data.
Labels and reasons are in `sample.csv`.

| tier | correct | judged | precision |
|---|---|---|---|
| high | 7 | 7 | 100% |
| medium | 3 | 7 | 43% |
| low | 2 | 5 | 40% |

## Parquet layout comparison

The trials table written 4 ways, same rows. Median of 15 warm runs per query, in ms,
DuckDB 2.0.1, one machine.

**real rows**

| layout | files | row groups | KB | q1 count by status | q2 started 2015-2020 | q3 completed, no confident link |
|---|---|---|---|---|---|---|
| one file | 1 | 1 | 72 | 1.19 | 0.85 | 3.62 |
| one file, 64k-row groups | 1 | 1 | 72 | 1.05 | 0.89 | 3.39 |
| by start_year | 29 | 29 | 223 | 3.24 | 1.89 | 6.98 |
| by status | 11 | 11 | 127 | 1.6 | 1.58 | 3.86 |

**synthetic: real rows x 1000**

| layout | files | row groups | KB | q1 count by status | q2 started 2015-2020 | q3 completed, no confident link |
|---|---|---|---|---|---|---|
| one file | 1 | 1 | 2390 | 3.06 | 1.44 | 105.27 |
| one file, 64k-row groups | 1 | 8 | 3197 | 2.13 | 1.46 | 50.41 |
| by start_year | 29 | 29 | 3478 | 3.31 | 1.84 | 51.95 |
| by status | 11 | 11 | 2966 | 2.16 | 2.78 | 96.17 |
