# trialslink

Links ClinicalTrials.gov trials to the PubMed papers that report them, for one condition
(default: Duchenne muscular dystrophy), and says how sure it is about each link and why.

- **Last run (2026-12-05, Duchenne muscular dystrophy):** 36 requests, 23 seconds, no retries
  needed: 507 trials (ClinicalTrials.gov reported 507), 732 PubMed records (all requested PMIDs
  returned), 884 trial-paper links. Every check passed.
  [Details](#last-run-2026-12-05-duchenne-muscular-dystrophy).
- **High-confidence links: 7 of 7 sampled were right.** Seven is a small sample: it is still
  consistent with a true rate as low as about 65% (95% Wilson interval). Labels drafted with AI
  assistance.
- **Own trial or citation, on a held-out condition (myasthenia gravis):** own precision 140 of
  156 (90%, 84-94%), own recall 140 of 149 (94%, 89-97%); cited precision 11 of 11 (100%,
  74-100%), cited recall 11 of 29 (38%, 23-56%). Ranges are 95% Wilson intervals; the rules still
  miss most held-out citations. One labeller made every label, and it is the same party that
  wrote the rules: the labels were written with an AI model in the same session as the rules and
  have not been reviewed by a second person. [Details](#own-trial-or-citation-2026-12-19).

## Quick start

Python 3.12+. The tests run on recorded fixtures, with no network.

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q
export TRIALSLINK_EMAIL=you@example.org # NCBI asks for a contact address; yours, not this one
python -m trialslink ingest && python -m trialslink link && python -m trialslink check
```

`requirements.lock` pins every package, indirect ones and the build backend included, with
hashes. CI installs exactly that set, from wheels only, then the project without the network:

```
pip install --require-hashes --only-binary :all: -r requirements.lock
pip install --no-index --no-deps --no-build-isolation .
```

The command that regenerates the lock is at the top of the file.

More in [Run it](#run-it), including NCBI's request-timing guidance and a DuckDB query.

## What it is

It is a small, readable example of an external-data pipeline: polite ingest from two public
APIs, provenance on every row, entity resolution across NCT IDs, PMIDs and DOIs, checks that
fail loudly when data is missing or stale, and Parquet tables you query with DuckDB.

```
python -m trialslink ingest     # fetch trials, then their papers, into a raw cache (resumable)
python -m trialslink link       # parse the cache, resolve links, update the Parquet tables
python -m trialslink check      # completeness and freshness checks; exits 1 on any FAIL
python -m trialslink report     # counts, a labelled sample, a layout comparison
python -m trialslink evaluate report/mentions-duchenne.csv   # own-or-cited rules against labels
python -m trialslink ingest --since-last   # later: only what changed since the last run
```

## Last run (2026-12-05, Duchenne muscular dystrophy)

Full numbers in [`report/REPORT.md`](report/REPORT.md). Precision comes from a sample of 20
links, each labelled with a reason in [`report/labels.csv`](report/labels.csv) (labels drafted
with AI assistance; a small sample, so treat the rates as rough).

- 36 requests, 23 seconds, no retries needed: 507 trials (ClinicalTrials.gov reported 507),
  732 PubMed records (all requested PMIDs returned), 884 trial-paper links. Every check passed.
  (This run spaced ClinicalTrials.gov requests 1 s apart; the default is now 1.3 s.)
- **High-confidence links: 7 of 7 sampled were right.** Seven is a small sample: it is still
  consistent with a true rate as low as about 65% (95% Wilson interval). 207 high links cover
  123 trials.
- **Medium: 3 of 7.** The misses: three papers that mention an NCT ID in the abstract without
  being about the trial (a mouse study naming the trial its dose went to, a treatment-guidance
  paper, an extension study naming its parent trial), and a 2017 review that a trial registered
  in 2022 lists as its *result*. The three hits were papers that do report or analyse the trial
  and that the trial record doesn't list, which is why abstract mentions are kept. (The next
  section's rules move the mouse study and the extension study to low.)
- **Low: 2 of 5 (one unsure).** Low is mostly "the trial record cites it as background", and
  most of those are other trials' papers. But one sponsor (ImagingDMD, NCT01484678) files its
  own cohort papers as background. With the review above, the reference type a sponsor picks
  can't be trusted in either direction.
- 148 of 245 completed trials have no high or medium link. That means no link was found, not
  that the trial is unpublished.
- The DOI cross-check first flagged 3 conflicts. All 3 were false: old Wiley DOIs contain
  `<...>`, which the trial records had lost. Tables keep the real DOI; matching uses a separate
  key without the `<...>` part, and a key two papers share is treated as ambiguous.

**Layout** (all figures from `report/REPORT.md`). At 507 rows, one file is fastest and
smallest: partitioning by start year made 29 files, 223 KB instead of 72, and every query about
2-2.5x slower (the join, q3, 9.0 ms instead of 4.5). On synthetic data (real rows x 1000, 507k
rows) row groups mattered more than pruning. The join took 137 ms on one file with one row
group, 61 ms with 8 row groups and 59 ms with 29 year partitions. On one thread all of them take
107-124 ms, so the gain is parallel reading: one row group is read by one thread. Partitioning by
status left the status-filtered join at 125 ms, because pruning keeps one big file with one row
group. Synthetic copies compress better than real data; treat that table as a direction, not a
benchmark. The pipeline still writes trials partitioned by start year: at this size that costs
more than it saves, and the comparison is there to show it.

## Own trial or citation (2026-12-19)

A paper names a trial either because it reports it (results, protocol, an analysis of its data
or participants) or because it cites it (a parent trial, an extension still running, the trials
a review covers). `link` now reads every place a PubMed record names an NCT ID, decides which,
and keeps the words it decided on (`trialslink/mentions.py`). It reads the title, the abstract
with its section labels, and PubMed's registry field (DataBank). The first rule that matches
decides:

| rule | role | matches when |
|---|---|---|
| `registration_section` | own | the abstract section's label contains "regist", "identifier" or "trial number(s)", or starts with "clinicaltrials" (TRIAL REGISTRATION, CLINICALTRIALS.GOV IDENTIFIER, CLINICAL TRIAL NUMBER) |
| `registration_statement` | own | the words before the ID include "registered", "registration", "identifier", "NCT number" or "ClinicalTrials.gov number" |
| `review_paper` | cited | PubMed types the paper as a Review or Systematic Review |
| `this_study` | own | "this/our/the present ... study (NCT..." ends at the ID, or the sentence says "here we" or "we report" |
| `other_trial` | cited | before the ID: previous(ly), earlier, prior, original, parent/other/another ... trial, for example; after it: currently, is recruiting, is ongoing, will be |
| `uses_data` | own | before the ID: data, participants, enrolled, samples, specimens, post hoc, as part of, secondary/exploratory/pooled/baseline analysis |
| (a list) | as the ID before | the ID follows another within 40 characters with none of the words above between them ("NCT... and NCT...") |
| `title` | own | the title names it |
| `methods_section` | own | the abstract section's label has a word starting with method, design, setting, participants, patients, objective, aim or purpose (METHODS, STUDY DESIGN, PATIENTS AND METHODS, OBJECTIVES, AIMS, PURPOSE) |
| `no_cue` | unclear | nothing above matched |
| `registry_field` | own | the registry field names it (a Review there reads as cited) |

"Before the ID" is the text since the sentence started or since the previous ID; a full stop
inside brackets doesn't end a sentence. A paper that names a trial more than once gets one
decision: own wording in the title or abstract first, then cited wording, then the registry
field, then unclear. Meta-analyses aren't treated as reviews: sponsors file pooled analyses of
their own trials' data under that type.

The decision feeds the tiers. A registration statement counts like the registry field (high
unless the paper is a review or meta-analysis). A paper that names the trial as another one, or
is a review, puts the link at low, or medium when the trial record lists the paper as a result
(the two sources disagree). Unclear changes nothing. Each link has `role`, `role_rule`,
`role_where` (for example `abstract: TRIAL REGISTRATION`) and `role_text` (the words around the
ID), and `papers.mentions` keeps every mention. The `role_evidence` check fails if a link whose
paper names the trial lacks them.

**How it was measured.** Every (paper, trial) pair where the paper names the trial was labelled
own (the paper reports it: results, protocol, an analysis of its data, samples or participants),
cited, or unsure, with a reason per pair: [`report/mentions-duchenne.csv`](report/mentions-duchenne.csv)
and [`report/mentions-myasthenia.csv`](report/mentions-myasthenia.csv).

- One labeller made every label, and it is the same party that wrote the rules: the labels were
  written with an AI model in the same session as the rules and have not been reviewed by a
  second person. Read them as a careful check, not an independent one.
- Labels were made from a sheet that showed, per pair, the paper's title, the trial's title,
  PubMed's publication types and each mention's quoted text (up to 150 characters before the ID
  and 50 after, within its sentence), not the full abstract. A pair named only in the registry
  field showed no abstract text. Where the sheet left a pair unclear, the abstract was read: 13
  myasthenia gravis papers (10 of them to 1,300 characters) and 5 Duchenne papers. The Duchenne
  set had also been read while writing the rules.
- The pair list and the quoted text came from the same code as the rules; the sheet didn't show
  the rules' decisions.
- The rules were written while reading the Duchenne set, so its numbers are optimistic.
  Myasthenia gravis was held out: the rules were frozen at commit `2755425`, its labels were
  committed at `b2a51bf`, then `evaluate` was run, and the rules' decisions weren't changed
  afterwards. (Two later fixes: the registry field below, and faster cue-word patterns that give
  the same mentions on all 1,140 papers.)
- Fifteen pairs (9 Duchenne, 6 myasthenia gravis) were added after that first run, when a bug
  fix let the registry field name more than one trial. They were labelled the same way, after
  the first run.
- Extension papers follow one rule: the parent trial is own when the paper reports results from
  the parent's period, measures change from its baseline, or lists its ID as the paper's own
  registration; it is cited when named only as background or as where participants came from.
  Writing this rule down changed one held-out label after the first run (PMID 31698177 with
  NCT01997229, from unsure to cited), which lowers the reported cited recall.

Both sets were ingested on 2026-12-19 (Duchenne: 510 trials, 739 papers, 891 links; myasthenia
gravis: 360 trials, 401 papers, 480 links). `evaluate` refuses a labels file that doesn't cover
exactly the pairs in the tables. Its output is in `report/own-or-cited-*.md`, with every
disagreement.

| | Duchenne (rules written on it) | myasthenia gravis (held out) |
|---|---|---|
| pairs (unsure, left out) | 217 (7) | 179 (1) |
| own: precision | 186 of 192 (97%, 93-99%) | 140 of 156 (90%, 84-94%) |
| own: recall | 186 of 192 (97%, 93-99%) | 140 of 149 (94%, 89-97%) |
| cited: precision | 12 of 12 (100%, 76-100%) | 11 of 11 (100%, 74-100%) |
| cited: recall | 12 of 18 (67%, 44-84%) | 11 of 29 (38%, 23-56%) |

Ranges are 95% Wilson intervals. The rest were unclear: 6 own and 0 cited on Duchenne; 9 own
and 2 cited held out.

All 11 held-out cited decisions came from the publication-type rule (`review_paper`). The
citation wording rules (`other_trial`) fired on no held-out pair, against 5 on Duchenne: they
are fitted to the development set.

Tiers before (commit `0efb508`, registry-field bug included) and after, on the same cache. Each
cell: labelled pairs in that tier that are own, of those judged. Links whose paper doesn't name
the trial can't move, and none did. One held-out link is new (the registry fix found it; it is
labelled unsure).

| tier | Duchenne before | after | myasthenia gravis before | after |
|---|---|---|---|---|
| high | 151 of 157 | 155 of 158 | 129 of 141 | 134 of 146 |
| medium | 41 of 53 | 37 of 40 | 20 of 37 | 15 of 21 |
| low | none | 0 of 12 | none | 0 of 11 |

No pair labelled own moved down in either set. On the December 5 sample of 20 links (same
labels, re-scored on the new cache): high 7 of 7 right became 8 of 8 (a follow-up paper with a
registration section moved up), medium 3 of 7 became 2 of 4 (the mouse study and the extension
study moved to low), low 2 of 5 became 2 of 7. The guidance paper stayed medium (it names its
trials in a methods section), and so did the 2017 review (it doesn't name the trial; the trial
record does).

**What the rules miss** (held-out disagreements, all listed in
`report/own-or-cited-myasthenia.md`):

- 18 of the 29 cited pairs. PubMed's registry field lists trials that a comment, a drug review
  PubMed types as a trial, a retrospective review of patients, an antibody discovery paper, a
  paper naming a trial still running, and a pharmacovigilance paper only mention (6). Phase 3
  papers name their extension studies in the methods: "an open-label extension is ongoing
  (NCT...)" (4 pairs). The rules read "ongoing" only after an ID, so the methods section makes
  these own; a fifth names "the MG0007 study" patients could switch to. A survey of registry
  records names three trials after the word "data" (3). A systematic review's "Trial
  registration number" line (registration rules come before the review rule), and a
  surveillance paper's "identifier" for the patients it excluded, read as registrations (2). Two
  cited pairs came out unclear.
- So among the 146 labelled held-out pairs in the high tier, 12 are citations; medium has 6 of 21.
- The 9 own pairs left unclear name their trial in a background or introduction section (6) or
  in an abstract without section labels (3), usually as "In the phase 3 X study (NCT...), drug
  Y improved...". The other evidence sets their tier.
- Full text and reference lists aren't read. PubMed has a reference list for 409 of the 739
  Duchenne papers. In the 186 Duchenne papers that name a trial in the tables, 24 reference
  lists hold NCT IDs: 57 IDs, 11 of them the paper's own trial by the labels.
- English cue words only, written for abstracts; two small sets from two conditions, so the
  intervals are wide (cited precision on 11 pairs is consistent with 74%).

## Checks

`python -m trialslink check` runs the assertions below (`trialslink/check.py`, `run_checks`) and
exits 1 on any FAIL. Each one compares the tables with something outside them: the source's own
counts, the raw cache, or the stored record versions. Tests are in `tests/test_pipeline.py`.
The check list under "How it works" below is the short version.

**Counts reconcile between stages**

- `ctgov_complete`: table rows = unique NCT IDs = the total ClinicalTrials.gov reported, and the
  last page had no next-page token. Test: `test_missing_rows_fail_even_though_the_data_is_fresh`.
- `pubmed_search_complete`: no PubMed search returned fewer IDs than its hit count.
- `pubmed_complete`: every requested PMID is stored, or PubMed confirmed twice it has no record
  (those are listed by `pubmed_absent`, a WARN). Test: `test_efetch_gaps_are_asked_again_past_the_cache`.
- `source_count` (live, skipped with `--offline`): the source's count today = ours. Test:
  `test_live_check_fails_when_source_has_moved`.

**No duplicate keys, and re-runs give the same tables**

- `unique_keys`: no repeated PMID in `papers`, no repeated (NCT ID, PMID) pair in `links`. Test:
  `test_duplicated_rows_fail` (the same papers file loaded twice).
- Re-runs: `link` builds every row from the cache, keeps one row per PMID (`build`) and
  rewrites only the partitions whose rows differ (`upsert`).
  `test_link_twice_gives_the_same_rows_and_no_duplicates` runs `link` again and compares every
  row; `test_a_sync_with_nothing_new_changes_nothing` shows no file is written.
  `test_second_ingest_is_served_from_cache` shows a second `ingest` makes no requests.

**A stale, missing or changed source fails loudly**

- `ingest_finished`: no finished ingest, no checks. Test: `test_partial_failure_stops_loudly_then_resumes`.
- `cache_fresh`: nothing older than `--max-age-days` (default 7). Test: `test_stale_cache_fails`.
- `cache_integrity`: every raw response still matches its SHA-256. Test:
  `test_altered_raw_response_fails`.
- `source_unchanged` (live): trials updated upstream since the snapshot day are compared ID by ID
  with ours. Test: `test_live_check_fails_when_source_has_moved`.
- `link` refuses to run on an unfinished ingest (`build`), and a fetch that keeps failing stops
  the run and caches nothing (`tests/test_fetch.py`).

**Provenance on every record**

- `provenance`: no row without source, URL, fetch time and content hash; every link points to
  the exact trial and paper versions (by hash) it was built from; every row comes from the latest
  ingest. Tests: `test_every_row_has_provenance`, `test_link_keeps_hashes_of_both_records`.
- `role_evidence`: every link whose paper names the trial has its role, rule, place and words.
  Tests: `test_trials_a_paper_names_carry_the_decision_and_its_evidence`,
  `test_a_decision_without_its_evidence_fails`.

**Seeing a check fail.** Take a clean data directory, damage a copy, run `check` on it. These
outputs come from the recorded test fixture (a six-trial run); the first run passes.

```
$ cp -r data corrupt
$ printf ' ' >> "$(ls corrupt/raw/ctgov/*.body | head -1)"   # one byte added to a stored response
$ python -m trialslink --data corrupt check --offline
PASS  ingest_finished         'Emery-Dreifuss muscular dystrophy' finished 2026-12-05T20:25:48+00:00
FAIL  cache_integrity         1 of 4 raw responses missing or altered: ['753c1b4b831bd1afb2c71a37']
$ echo $?
1
```

`cache_integrity` stops the run there: with a damaged cache the later checks mean nothing.
Damage the tables instead and the count and key checks fire:

```
$ rm -r corrupt && cp -r data corrupt                # start again from the clean copy
$ rm -r corrupt/tables/trials/start_year=2022        # one partition lost
$ python -m trialslink --data corrupt check --offline
FAIL  ctgov_complete          ClinicalTrials.gov reported 6; tables hold 5 rows, 5 unique
FAIL  provenance              0 rows without provenance; 2 links not traceable to a stored record; 0 rows not from the latest ingest (re-run `link`)

$ rm -r corrupt && cp -r data corrupt                # start again from the clean copy
$ p=$(find corrupt/tables/papers -name '*.parquet' | head -1); cp "$p" "$(dirname "$p")/copy.parquet"
$ python -m trialslink --data corrupt check --offline
FAIL  unique_keys             1 duplicate PMIDs in papers; 0 duplicate (trial, paper) links
```

(Only the FAIL lines are shown; the other checks printed PASS. The same cases run as tests.)

**What this is not.** It is a batch pipeline over about 500 public records, not a streaming
system. There is no money or ledger, nothing is double-entry, and no one downstream depends on
the tables: nobody is billed or harmed if a link is wrong, so the checks have never been
tested against real consequences. The checks catch missing, repeated, stale and altered data
between two public sources and our tables. They say nothing about whether a link is *correct*
(that is the labelled sample above) and nothing about the sources being right. The live checks
are day-level (see the limit above).

## Incremental sync (`ingest --since-last`)

`ingest --since-last` continues from the last finished ingest instead of fetching everything
(`ingest_since_last` in `trialslink/ingest.py`):

- One request lists every trial's NCT ID and update day (1000 to a page). A second asks for the
  trials updated since the day before the last run started, with the query the live check
  already uses (`AREA[LastUpdatePostDate]RANGE[day,MAX]`).
- It reconciles both with what it holds, and stops before any PubMed request (exit 2; the run
  is marked unfinished, so `link` and `check` refuse it) when the listing's count differs from the
  total reported, when a trial's update day differs from ours but the trial isn't among the
  updates (a gap the cursor missed), or when a record lacks the ID or update day the sync needs
  (schema drift). Run it again once the cause is fixed; it starts from the last finished state.
- A trial whose content hash hasn't changed keeps its stored version. Trials no longer listed
  are dropped, with their papers unless another trial still wants them.
- PubMed is searched again only for the changed trials' terms, plus the other terms of any
  earlier search that also asked for a dropped trial (its results hold that trial's papers).
  Papers a changed trial cites or a new search finds are fetched again; the rest are reused.
- Every response of a sync is stored under a key of its own, so it never replaces a stored
  response that a kept row was read from.

`link` updates the tables in place: it rewrites only the partitions whose rows changed and
appends one line per added, updated or removed row (with the columns that changed) to
`tables/changes.jsonl`. The columns are declared (`SCHEMAS` in `link.py`); a stored file with
other columns stops `link` with the difference, until `link --rebuild` replaces the tables.

What the tests show (`tests/test_sync.py`, against a fake ClinicalTrials.gov and PubMed with 45
trials):

- After each of four syncs, every row of every table except `fetched_at` and `raw_key` equals a
  full ingest of the source as it is then, and `check --offline` passes. The fake moves a
  trial's update day whenever its record changes; the real source doesn't always (below), so
  the equality holds only where every change moves the day. The changes: a trial
  lists a new paper while PubMed revises its first one; a new trial appears and another's start
  year moves; a trial leaves the condition (its paper, and a paper found by the same search for
  an unchanged trial, are handled); a trial is withdrawn.
- With one changed trial, a sync makes 1 PubMed search where the full ingest makes 3, and
  rewrites only that trial's start-year partition; the change log names the trial and `status`.
- A sync with nothing new makes 2 requests and writes no file and no change-log line.
- It stops on a missing update day (and finishes when run again), on a trial that changed
  without a recent update day, and `link` stops on a table file with an extra column.
- A second change on the day of the last run, and a change posted with the day before it, are
  both caught.
- A reference added without a new update day is missed, and `ingest --refresh` repairs it.

On the Duchenne data (2026-12-19): the full ingest stored 36 responses (6 trial pages, 26
searches, 4 fetches; the manifest lists them). A sync 39 minutes later made 2 requests (no
trial had changed), and every check passed, live ones included. On a copy made to look as if
the 14 trials updated since December 5 were new, a sync made 4 requests (the listing, the
updates, 1 search, 1 fetch) and its tables matched the full ingest's in every row except
`fetched_at` and `raw_key`. Each run's request count is `requests` in its manifest.

**What it does not handle:**

- A new paper that names a trial whose record hasn't changed, or a PubMed revision of a paper
  that only unchanged trials want: only a full `ingest --refresh` finds them. Those papers keep
  ageing, so `cache_fresh` fails once they are older than `--max-age-days`; after a sync it dates
  trials by the listing.
- A paper that stops naming a changed trial stays until a full ingest: its earlier search result
  is kept.
- A change to a trial record that doesn't move its update day. ClinicalTrials.gov adds derived
  references (papers PubMed ties to the trial) this way: 87 of the Duchenne trials' derived
  references are to papers published in a later year than the trial's last update day. The
  sync keeps the stored record, so that trial's references and the links they give differ from
  a full ingest until `ingest --refresh`.
- Update days are days. The sync re-reads from the day before the last run started, to cover
  time zones and changes made later that day.
- A trial that starts matching the condition without being updated (the source's search
  changed) stops the sync with the gap message; `ingest --refresh` is the way out.
- A plain `ingest` after a sync, finished or not, would replay cached pages older than the
  sync, so it refuses to run without `--refresh` and says to run `ingest --since-last`; `link`
  and `check` say the same after a sync that stopped.
- Nothing stops two runs on one data directory at once.
- The change log is written after the tables. If `link` stops part-way, the next `link` logs
  against the files as it finds them: rows of a partition it had removed but not rewritten show
  as added, and changes already written aren't logged. `link --rebuild` rewrites every table.

## Honest limits

- **One machine, DuckDB, not Spark.** About 500 trials and 700 papers. The last section says
  what would change at a hundred million papers.
- **It only finds links someone wrote down:** a trial record's references, PubMed's registry
  field, or an NCT ID in the title or abstract. A paper that never names its trial is invisible
  here. There is no title or author matching.
- **Confidence tiers are hand-written rules, not a trained model,** and the precision above
  comes from 20 labelled links (labels drafted with AI assistance). That is a sanity check, not
  a measurement with tight error bars. Whether a paper names a trial as its own or as a citation
  is measured on 396 labelled pairs (above), and the rules still miss most held-out citations.
  Those pairs had one labeller, the same party that wrote the rules, and no second review.
- **Day-level freshness.** ClinicalTrials.gov exposes update dates, not times, so a trial updated
  twice on the snapshot day can't be told apart.
- **Prior art exists.** Trial-reporting trackers (for example EBM DataLab's) do this at scale.
  This is a worked example of the pipeline, not a new research tool.

## How it works

**Ingest** (`ingest.py`, `fetch.py`). Pages through ClinicalTrials.gov API v2 for the condition,
asking only for the modules it uses. Then it searches PubMed (E-utilities) for every NCT ID and
obsolete alias, in both the registry field (`[si]`) and the title/abstract (`[tiab]`), plus any
DOI a trial cites without a PMID. Finally it fetches every PubMed record found either way.

- ClinicalTrials.gov requests 1.3 s apart (about 46 a minute, under the ~50 a minute often
  cited for its API; I didn't find a limit in its API spec). NCBI under its 3 requests/s limit
  (10/s with `NCBI_API_KEY`). Retries follow `Retry-After`, otherwise back off exponentially. If a server
  asks for more than two minutes, the run stops and says so; running it again resumes.
- Every response is cached as `data/raw/<source>/<key>.body` plus a `.json` with the URL, fetch
  time and SHA-256. The `.json` is written last, so a half-written response is fetched again.
  A body that doesn't parse (truncated XML, an NCBI error sent with HTTP 200) is retried and never
  cached. `--refresh` fetches everything again.
- PubMed's efetch silently drops IDs it can't return. Missing PMIDs are asked for once more,
  past the cache, so a failed batch isn't mistaken for PMIDs that don't exist.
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
| `pubmed_registration` | PubMed | the abstract states it as the paper's registration |
| `pubmed_cites` | PubMed | the paper names it as another trial, or is a review |
| `via_doi`, `via_alias` | either | matched through a citation DOI, or an obsolete NCT ID |
| `doi_conflict` | both | the citation's DOI disagrees with PubMed's DOI for that PMID |

Tiers: **high** for registry, registration-statement or result-publication evidence on a paper
that isn't a review; **medium** for that evidence on a review, or an abstract mention alone;
**low** for background citations, papers that cite the trial (medium if the trial record lists
them as a result) and DOI conflicts. Each link has a plain-English `reason` (for example "trial record
cites it as background; PubMed ties the paper to NCT01027884") and `found_by`: `ctgov`, `pubmed`
or `ctgov+pubmed`, which shows where the two sources disagree.

**Tables** (`data/tables/`, Parquet). `trials` partitioned by start year, `papers` by
publication year, `links` as one file. Both keys are values a refresh rarely changes, so a sync
rewrites few partitions; status changes over a trial's life, so it isn't a key. Every trial and paper row has `source`, `source_url`, `fetched_at`, `raw_key` and
`content_hash` (SHA-256 of the record as received). Links carry the hashes of the trial and paper
records they came from.

**Check** (`check.py`). A recent fetch time doesn't prove nothing is missing, so the checks
compare counts and IDs with what the sources said:

- `ctgov_complete`: rows = unique NCT IDs = the total ClinicalTrials.gov reported (after a sync,
  in its listing), and the last page had no next-page token. (A test deletes one partition of fresh data: `cache_fresh`
  passes, `ctgov_complete` fails.)
- `pubmed_search_complete`: no search returned fewer IDs than its hit count.
- `pubmed_complete`: every requested PMID is stored, or PubMed confirmed twice it has no record.
- `cache_integrity`: every raw response still matches its SHA-256.
- `cache_fresh`: nothing older than `--max-age-days` (default 7); after a sync, trials are dated
  by its listing.
- `provenance`: no row without provenance, every link traces to a stored record version, and
  every row comes from the latest ingest.
- `unique_keys`: no repeated PMID in `papers`, no repeated (NCT ID, PMID) pair in `links`.
- `role_evidence`: a link whose paper names the trial carries the rule and words it was decided on.
- Live (skip with `--offline`): the source's current total, and the trials updated upstream since
  the snapshot day, compared ID by ID with ours.

**Report** (`report.py`). Counts, a 20-link sample taken in turn from each tier (fixed order),
precision per tier from the labels in `report/labels.csv`, and the trials table written four ways
(one file, one file with 64k-row groups, by start year, by status) with file and row-group counts,
size, median query times, and the join again on one thread. `--scale 1 1000` adds a synthetic
run at 1000x the rows.

## Run it

Python 3.12+.

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export TRIALSLINK_EMAIL=you@example.org   # NCBI asks for a contact address; yours, not this one
python -m trialslink ingest --condition "Duchenne muscular dystrophy"
python -m trialslink link && python -m trialslink check && python -m trialslink report
python -m trialslink ingest --since-last && python -m trialslink link   # later, to catch up
pytest -q        # recorded fixtures, no network (tests/record_fixtures.py re-records them)
python -m trialslink evaluate report/mentions-duchenne.csv   # needs that condition's tables
```

NCBI asks that jobs of more than about 100 requests run on weekends or between 9 pm and 5 am
US Eastern time. The default condition needs about 36. A broader condition can need many more:
check the PubMed search count printed by `ingest` first.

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

## Data and attribution

The records come from ClinicalTrials.gov and PubMed, run by the US National Library of Medicine;
see their terms of use (some PubMed abstracts are under publisher copyright). The raw cache and
the Parquet tables stay in `data/`, which isn't committed. `report/sample.csv` and
`report/labels.csv` hold only IDs, titles, years, publication types and the label notes.
`report/mentions-*.csv` and `report/own-or-cited-*.md` hold only IDs, labels, rule names,
abstract section names and notes, with a PubMed link per pair.
`tests/fixtures/edmd.jsonl` is a recorded small run with PubMed XML trimmed by
`tests/record_fixtures.py`: no author lists, references or copyright lines, and each abstract cut
to the NCT IDs it names.

## Licence

MIT
