import csv
import json
import shutil

import duckdb
import httpx
from conftest import Replay, ingest_args, run

from trialslink.link import connect
from trialslink.report import layout_comparison

TABLES = ("trials", "papers", "links")


def test_offline_check_passes_on_a_clean_run(ingested, capsys):
    assert run(ingested, "check", "--offline") == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out and "PASS  ctgov_complete" in out


def test_second_ingest_is_served_from_cache(ingested):
    replay = Replay()
    assert run(ingested, *ingest_args(), transport=replay) == 0
    assert replay.calls == []


def test_partial_failure_stops_loudly_then_resumes(tmp_path, capsys):
    data = tmp_path / "data"
    assert run(data, *ingest_args(), transport=Replay(fail={"efetch": 99})) == 2
    assert run(data, "check", "--offline") == 1
    assert "FAIL  ingest_finished" in capsys.readouterr().out
    replay = Replay()
    assert run(data, *ingest_args(), transport=replay) == 0
    assert replay.calls and not any(c.endswith("/studies") for c in replay.calls)


def test_missing_rows_fail_even_though_the_data_is_fresh(ingested, capsys):
    shutil.rmtree(sorted((ingested / "tables" / "trials").iterdir())[0])
    assert run(ingested, "check", "--offline") == 1
    out = capsys.readouterr().out
    assert "PASS  cache_fresh" in out and "FAIL  ctgov_complete" in out


def test_link_twice_gives_the_same_rows_and_no_duplicates(ingested, capsys):
    def rows():
        con = connect(ingested)
        return [con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in TABLES]

    before = rows()
    assert run(ingested, "link") == 0
    assert rows() == before
    assert run(ingested, "check", "--offline") == 0
    assert "PASS  unique_keys" in capsys.readouterr().out


def test_duplicated_rows_fail(ingested, capsys):
    papers = next((ingested / "tables" / "papers").rglob("*.parquet"))
    shutil.copy(papers, papers.with_name("copy.parquet"))  # the same papers, loaded twice
    assert run(ingested, "check", "--offline") == 1
    assert "FAIL  unique_keys" in capsys.readouterr().out


def test_stale_cache_fails(ingested, capsys):
    assert run(ingested, "check", "--offline", "--max-age-days", "0") == 1
    assert "FAIL  cache_fresh" in capsys.readouterr().out


def test_altered_raw_response_fails(ingested, capsys):
    body = next((ingested / "raw" / "ctgov").glob("*.body"))
    body.write_bytes(body.read_bytes() + b" ")
    assert run(ingested, "check", "--offline") == 1
    assert "FAIL  cache_integrity" in capsys.readouterr().out


def source(ingested, moved: bool) -> httpx.MockTransport:
    """ClinicalTrials.gov as it answers the live checks; `moved` adds a trial updated today."""
    total = connect(ingested).execute("SELECT count(*) FROM trials").fetchone()[0]
    new = [
        {
            "protocolSection": {
                "identificationModule": {"nctId": "NCT09999999"},
                "statusModule": {"lastUpdatePostDateStruct": {"date": "2999-01-01"}},
            }
        }
    ]

    def handle(request: httpx.Request) -> httpx.Response:
        studies = new if moved and "filter.advanced" in request.url.params else []
        return httpx.Response(200, json={"totalCount": total + moved, "studies": studies})

    return httpx.MockTransport(handle)


def test_live_check_passes_when_source_has_not_moved(ingested, capsys):
    assert run(ingested, "check", transport=source(ingested, moved=False)) == 0
    assert "PASS  source_unchanged" in capsys.readouterr().out


def test_live_check_fails_when_source_has_moved(ingested, capsys):
    assert run(ingested, "check", transport=source(ingested, moved=True)) == 1
    out = capsys.readouterr().out
    assert "FAIL  source_count" in out and "FAIL  source_unchanged" in out


def test_every_row_has_provenance(ingested):
    con = connect(ingested)
    for table in ("trials", "papers"):
        bad = con.execute(f"""SELECT count(*) FROM {table} WHERE source_url NOT LIKE 'https://%'
            OR length(content_hash) <> 64 OR fetched_at IS NULL""").fetchone()[0]
        assert bad == 0


def test_report_sample_and_precision(ingested, tmp_path):
    out = tmp_path / "report"
    assert run(ingested, "report", "--out", str(out), "--sample", "4") == 0
    rows = list(csv.DictReader((out / "sample.csv").read_text().splitlines()))
    assert len(rows) == 4 and {r["confidence"] for r in rows} >= {"high", "low"}
    with (out / "labels.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, ["nct_id", "pmid", "label", "why"])
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    "nct_id": r["nct_id"],
                    "pmid": r["pmid"],
                    "why": "test",
                    "label": "correct" if r["confidence"] == "high" else "wrong",
                }
            )
    assert run(ingested, "report", "--out", str(out), "--sample", "4") == 0
    high = sum(r["confidence"] == "high" for r in rows)
    text = (out / "REPORT.md").read_text()
    assert f"| high | {high} | {high} | 100% |" in text and f"| low | 0 | {4 - high} | 0% |" in text


def test_layout_comparison_counts_files(ingested):
    res = {r["layout"]: r for r in layout_comparison(ingested, scale=2, runs=2)}
    assert res["one file"]["files"] == 1
    assert res["by start_year"]["files"] > 1 and res["by status"]["files"] > 1


def test_efetch_gaps_are_asked_again_past_the_cache(tmp_path):
    study = {
        "protocolSection": {
            "identificationModule": {"nctId": "NCT00000001"},
            "referencesModule": {"references": [{"pmid": "11", "type": "RESULT"}]},
        }
    }
    article = b"<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>11</PMID>"
    article += b"</MedlineCitation></PubmedArticle></PubmedArticleSet>"
    efetches = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/studies"):
            return httpx.Response(200, json={"totalCount": 1, "studies": [study]})
        if request.url.path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"count": "0", "idlist": []}})
        efetches.append(request)
        # The first answer silently drops the PMID, as efetch sometimes does. The second ask has
        # the same ID list, so only a request past the cache can get the article.
        return httpx.Response(200, content=article if len(efetches) > 1 else b"<PubmedArticleSet/>")

    data = tmp_path / "data"
    assert run(data, "ingest", "--condition", "x", transport=httpx.MockTransport(handle)) == 0
    assert len(efetches) == 2
    assert json.loads((data / "manifest.json").read_text())["absent_pmids"] == []


NAMED = """SELECT nct_id, pmid, confidence, role, role_rule, role_where, role_text FROM links
    WHERE list_has_any(evidence, ['pubmed_abstract', 'pubmed_databank']) ORDER BY ALL"""


def test_trials_a_paper_names_carry_the_decision_and_its_evidence(ingested, capsys):
    rows = connect(ingested).execute(NAMED).fetchall()
    assert rows
    for nct, _, _, role, rule, where, text in rows:
        assert role and rule and where and nct in text
    # The fixture's abstracts are trimmed to their IDs, but section labels survive.
    trimmed = ("NCT03058185", "31155932", "high", "own", "registration_section")
    assert trimmed in [r[:5] for r in rows]
    assert run(ingested, "check", "--offline") == 0
    assert "PASS  role_evidence" in capsys.readouterr().out


def test_a_decision_without_its_evidence_fails(ingested, capsys):
    links = next((ingested / "tables" / "links").glob("*.parquet"))
    duckdb.execute(f"COPY (SELECT * REPLACE (NULL AS role_text) FROM '{links}') TO '{links}'")
    assert run(ingested, "check", "--offline") == 1
    assert "FAIL  role_evidence" in capsys.readouterr().out


def test_evaluate_needs_a_label_for_every_named_pair(ingested, tmp_path, capsys):
    rows = connect(ingested).execute(NAMED).fetchall()
    labels = tmp_path / "labels.csv"

    def write(rows):
        with labels.open("w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["pmid", "nct_id", "label", "why"])
            w.writerows([pmid, nct, "own", "test"] for nct, pmid, *_ in rows)

    write(rows)
    assert run(ingested, "evaluate", str(labels)) == 0
    out = capsys.readouterr().out
    assert f"| own | {len(rows)} | 0 | 0 |" in out and "| own | precision | 3 | 3 | 100% |" in out
    write(rows[1:])  # one pair left out: no rate from a convenient subset
    assert run(ingested, "evaluate", str(labels)) == 1
    assert "1 pairs unlabelled" in capsys.readouterr().out
