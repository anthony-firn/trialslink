# trialslink

Links ClinicalTrials.gov trials to the PubMed papers that report them, for one condition
(default: Duchenne muscular dystrophy), and says how sure it is about each link and why.

It is a small, readable example of an external-data pipeline: polite ingest from two public
APIs, provenance on every row, entity resolution across NCT IDs, PMIDs and DOIs, checks that
fail loudly when data is missing or stale, and Parquet tables you query with DuckDB.

```
python -m trialslink ingest     # fetch trials, then their papers, into a raw cache (resumable)
python -m trialslink link       # parse the cache, resolve links, write Parquet tables
python -m trialslink check      # completeness and freshness checks; exits 1 on any FAIL
python -m trialslink report     # counts, a hand-check sample, a layout comparison
```

## Last run (2026-12-05, Duchenne muscular dystrophy)

Full numbers in [`report/REPORT.md`](report/REPORT.md); the 20 hand-checked links, with my label
and reason for each, in [`report/sample.csv`](report/sample.csv).

- 36 requests, 23 seconds, no retries needed: 507 trials (ClinicalTrials.gov reported 507),
  732 PubMed records (all requested PMIDs returned), 884 trial-paper links. Every check passed.
- **High-confidence links: 7 of 7 sampled were right.** 207 high links cover 123 trials.
- **Medium: 3 of 7.** The misses: three papers that mention an NCT ID in the abstract without
  being about the trial (a mouse study naming the trial its dose went to, a treatment-guidance
  paper, an extension study naming its parent trial), and a 2017 review that a trial registered
  in 2022 lists as its *result*. The three hits were papers that do report or analyse the trial
  and that the trial record doesn't list, which is why abstract mentions are kept.
- **Low: 2 of 5 (one unsure).** Low is mostly "the trial record cites it as background", and
  most of those are other trials' papers. But one sponsor (ImagingDMD, NCT01484678) files its
  own cohort papers as background. With the review above, the reference type a sponsor picks
  can't be trusted in either direction.
- 148 of 245 completed trials have no high or medium link. That means no link was found, not
  that the trial is unpublished.
- The DOI cross-check first flagged 3 conflicts. All 3 were false: old Wiley DOIs contain
  `<...>`, which the trial records had lost. The normalizer now drops it on both sides.

**Layout.** At 507 rows, one file is fastest and smallest; partitioning by start year made 29
files, 3x the bytes and roughly 2x the query time. On synthetic data (real rows x 1000, 507k
rows) what mattered was row groups, not pruning: the join query took about 100 ms on one file
with one row group and about 45 ms with 8 row groups or 29 year partitions. With one row group
DuckDB reads the file on one thread (89 ms with 1 thread, 105 ms with 16). Partitioning by status
barely helped the status-filtered query (77-98 ms), because pruning left one big file with one
row group.
Synthetic copies compress better than real data would; treat that table as a direction, not a
benchmark. The pipeline still writes trials partitioned by start year: at this size that costs
more than it saves, and the comparison is there to show it.

## Honest limits

- **One machine, DuckDB, not Spark.** About 500 trials and 700 papers. The last section says
  what would change at a hundred million papers.
- **It only finds links someone wrote down:** a trial record's references, PubMed's registry
  field, or an NCT ID in the title or abstract. A paper that never names its trial is invisible
  here. There is no title or author matching.
- **Confidence tiers are hand-written rules, not a trained model,** and the precision above
  comes from 20 links I labelled. That is a sanity check, not a measurement with tight error
  bars. The obvious next rule: only count an abstract mention when it reads like the paper's own
  registration ("ClinicalTrials.gov identifier: NCT..."), not a citation of another trial.
- **Day-level freshness.** ClinicalTrials.gov exposes update dates, not times, so a trial updated
  twice on the snapshot day can't be told apart.
- **Prior art exists.** Trial-reporting trackers (for example EBM DataLab's) do this at scale.
  This is a worked example of the pipeline, not a new research tool.

## How it works

**Ingest** (`ingest.py`, `fetch.py`). Pages through ClinicalTrials.gov API v2 for the condition,
asking only for the modules it uses. Then it searches PubMed (E-utilities) for every NCT ID and
obsolete alias, in both the registry field (`[si]`) and the title/abstract (`[tiab]`), plus any
DOI a trial cites without a PMID. Finally it fetches every PubMed record found either way.

- ClinicalTrials.gov at 1 request/s; NCBI under its 3 requests/s limit (10/s with
  `NCBI_API_KEY`). Retries follow `Retry-After`, otherwise back off exponentially. If a server
  asks for more than two minutes, the run stops and says so; running it again resumes.
- Every response is cached as `data/raw/<source>/<key>.body` plus a `.json` with the URL, fetch
  time and SHA-256. The `.json` is written last, so a half-written response is fetched again.
  A body that doesn't parse (truncated XML, an NCBI error sent with HTTP 200) is retried and never
  cached. `--refresh` fetches everything again.
- PubMed's efetch silently drops IDs it can't return. Missing PMIDs are asked for once more, so
  a failed batch isn't mistaken for PMIDs that don't exist.
- Contact details: set `TRIALSLINK_EMAIL` and NCBI gets it as `email` and in the User-Agent.
  Nothing is sent if it isn't set. Credentials are added at request time and never cached.

**Link** (`link.py`). Evidence for a (trial, paper) pair comes from both sides:

| evidence | from | meaning |
|---|---|---|
| `ctgov_result` | trial record | sponsor lists the paper as a result publication |
| `ctgov_derived` | trial record | ClinicalTrials.gov copied it from PubMed's registry field |
| `ctgov_background` | trial record | cited as background: usually *another* trial's paper |
| `pubmed_databank` | PubMed | the paper's registry field lists this NCT ID |
| `pubmed_abstract` | PubMed | the NCT ID appears in the title or abstract |
| `via_doi`, `via_alias` | either | matched through a citation DOI, or an obsolete NCT ID |
| `doi_conflict` | both | the citation's DOI disagrees with PubMed's DOI for that PMID |

Tiers: **high** for registry or result-publication evidence on a paper that isn't a review;
**medium** for that evidence on a review, or an abstract mention alone; **low** for background
citations and DOI conflicts. Each link has a plain-English `reason` (for example "trial record
cites it as background; PubMed ties the paper to NCT01027884") and `found_by`: `ctgov`, `pubmed`
or `ctgov+pubmed`, which shows where the two sources disagree.

**Tables** (`data/tables/`, Parquet). `trials` partitioned by start year, `papers` by
publication year, `links` as one file. Both keys are values a refresh rarely changes, so an
incremental refresh would rewrite few partitions; status changes over a trial's life, so it
isn't a key. Every trial and paper row has `source`, `source_url`, `fetched_at`, `raw_key` and
`content_hash` (SHA-256 of the record as received). Links carry the hashes of the trial and paper
records they came from.

**Check** (`check.py`). A recent fetch time doesn't prove nothing is missing, so the checks
compare counts and IDs with what the sources said:

- `ctgov_complete`: rows = unique NCT IDs = the total ClinicalTrials.gov reported, and the last
  page had no next-page token. (A test deletes one partition of fresh data: `cache_fresh`
  passes, `ctgov_complete` fails.)
- `pubmed_search_complete`: no search returned fewer IDs than its hit count.
- `pubmed_complete`: every requested PMID is stored, or PubMed confirmed twice it has no record.
- `cache_integrity`: every raw response still matches its SHA-256.
- `cache_fresh`: nothing older than `--max-age-days` (default 7).
- `provenance`: no row without provenance, every link traces to a stored record version, and
  every row comes from the latest ingest.
- Live (skip with `--offline`): the source's current total, and the trials updated upstream since
  the snapshot day, compared ID by ID with ours.

**Report** (`report.py`). Counts, a 20-link sample taken in turn from each tier (fixed order),
precision per tier from the labels in `report/labels.csv`, and the trials table written four ways
(one file, one file with 64k-row groups, by start year, by status) with file and row-group counts,
size and median query times. `--scale 1 1000` adds a synthetic run at 1000x the rows.

## Run it

Python 3.12+.

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python -m trialslink ingest --condition "Duchenne muscular dystrophy"
python -m trialslink link && python -m trialslink check && python -m trialslink report
pytest -q        # recorded fixtures, no network (tests/record_fixtures.py re-records them)
```

Query the tables directly:

```sql
-- duckdb
SELECT t.nct_id, t.title, count(l.pmid) AS papers
FROM read_parquet('data/tables/trials/**/*.parquet', hive_partitioning = true) t
LEFT JOIN read_parquet('data/tables/links/*.parquet') l
  ON l.nct_id = t.nct_id AND l.confidence = 'high'
WHERE t.status = 'COMPLETED'
GROUP BY ALL ORDER BY papers;
```

## At a hundred million papers

- **Ingest** stops being "page through one query". Bulk sources replace the APIs: PubMed's
  annual baseline and daily update files, and ClinicalTrials.gov's full export. The unit of work
  becomes a file, tracked in a manifest with its checksum, so a failed file is retried alone.
- **Linking** becomes a distributed join on normalized IDs (NCT, PMID, DOI), a natural fit for
  Spark or a warehouse: explode each record's IDs, join, group the evidence per pair. The tier
  rules stay the same, because they look at one pair at a time.
- **Layout** matters for real: files of hundreds of MB with enough row groups to keep every core
  busy, sorted or clustered on the columns queries filter by, rather than thousands of tiny
  partitions.
- **Checks** become per-partition: counts per source file against the source's manifest, and an
  alert when a daily update file doesn't arrive.

## Licence

MIT
