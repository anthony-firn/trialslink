"""ingest --since-last against a small ClinicalTrials.gov and PubMed that change between runs."""

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl

import duckdb
import httpx
import pytest
from conftest import run

from trialslink.ids import find_ncts
from trialslink.link import connect

TODAY, OLD = datetime.now(UTC).date().isoformat(), "2020-01-02"
TABLES = ("trials", "papers", "links")
FETCH = "fetched_at, raw_key"  # when and in which response a row arrived: differs by design


def nct(i: int) -> str:
    return f"NCT{i:08d}"


class Source(httpx.MockTransport):
    """45 trials (three PubMed searches of 20 terms) and the papers that name or report them.
    Tests edit `trials` and `papers` between runs; `calls` records every request."""

    def __init__(self) -> None:
        self.trials = {nct(i): self.trial(i, 2010 + i % 5) for i in range(1, 46)}
        self.trials[nct(1)]["refs"] = [("101", "RESULT")]
        self.trials[nct(3)]["refs"] = [("103", "BACKGROUND")]
        self.papers = {
            "101": self.paper(2019, ("TRIAL REGISTRATION", nct(1))),
            "102": self.paper(2020, ("TRIAL REGISTRATION", nct(2))),
            "103": self.paper(2018, ("", f"A review of trials such as {nct(3)}."), "Review"),
            "104": self.paper(
                2021, ("METHODS", f"In this study ({nct(30)}), we..."), registry=nct(30)
            ),
            # Found by the same search as trial 3's papers; trial 4 never changes.
            "107": self.paper(2022, ("", "A cohort study."), registry=nct(4)),
        }
        self.undated = False
        self.calls: list[str] = []
        super().__init__(self.handle)

    @staticmethod
    def trial(i: int, year: int) -> dict:
        return {"id": nct(i), "updated": OLD, "start": str(year), "status": "COMPLETED", "refs": []}

    @staticmethod
    def paper(year: int, section: tuple[str, str], kind: str = "", registry: str = "") -> dict:
        return {"year": year, "sections": [section], "kind": kind, "registry": registry}

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request.url.path.rsplit("/", 1)[1])
        if request.url.path.endswith("/studies"):
            return httpx.Response(200, json=self.studies(request.url.params))
        form = dict(parse_qsl(request.content.decode()))
        if request.url.path.endswith("esearch.fcgi"):
            ids = set(re.findall(r"(NCT\d{8})\[si\]", form["term"]))
            hits = [p for p, x in sorted(self.papers.items()) if ids & set(self.names(x))]
            return httpx.Response(200, json={"esearchresult": {"count": len(hits), "idlist": hits}})
        arts = "".join(self.article(p) for p in form["id"].split(",") if p in self.papers)
        return httpx.Response(200, content=f"<PubmedArticleSet>{arts}</PubmedArticleSet>")

    def studies(self, params: httpx.QueryParams) -> dict:
        rows = [t for _, t in sorted(self.trials.items())]
        if "filter.advanced" in params:
            since = re.search(r"RANGE\[(\S+),MAX\]", params["filter.advanced"])[1]
            rows = [t for t in rows if t["updated"] >= since]
        start, size = int(params.get("pageToken", 0)), int(params["pageSize"])
        listing = params["fields"] == "NCTId|LastUpdatePostDate"
        page = {"totalCount": len(rows), "studies": [self.study(t, listing) for t in rows]}
        page["studies"] = page["studies"][start : start + size]
        return page | ({"nextPageToken": str(start + size)} if start + size < len(rows) else {})

    def study(self, t: dict, listing: bool) -> dict:
        status = {} if self.undated else {"lastUpdatePostDateStruct": {"date": t["updated"]}}
        if not listing:
            status |= {"overallStatus": t["status"], "startDateStruct": {"date": t["start"]}}
        p = {"identificationModule": {"nctId": t["id"]}, "statusModule": status}
        if not listing:
            refs = [{"pmid": pmid, "type": kind} for pmid, kind in t["refs"]]
            p["referencesModule"] = {"references": refs}
        return {"protocolSection": p}

    def names(self, p: dict) -> list[str]:
        return find_ncts(" ".join(text for _, text in p["sections"])) + [p["registry"]]

    def article(self, pmid: str) -> str:
        p = self.papers[pmid]
        text = "".join(f'<AbstractText Label="{a}">{b}</AbstractText>' for a, b in p["sections"])
        bank = kind = ""
        if p["registry"]:
            bank = "<DataBankList><DataBank><DataBankName>ClinicalTrials.gov</DataBankName>"
            bank += f"<AccessionNumberList><AccessionNumber>{p['registry']}</AccessionNumber>"
            bank += "</AccessionNumberList></DataBank></DataBankList>"
        if p["kind"]:
            kind = f"<PublicationTypeList><PublicationType>{p['kind']}</PublicationType>"
            kind += "</PublicationTypeList>"
        return (
            f"<PubmedArticle><MedlineCitation><PMID>{pmid}</PMID><Article>"
            f"<Journal><Title>J</Title><JournalIssue><PubDate><Year>{p['year']}</Year>"
            f"</PubDate></JournalIssue></Journal><ArticleTitle>Paper {pmid}</ArticleTitle>"
            f"<Abstract>{text}</Abstract>{kind}{bank}</Article></MedlineCitation></PubmedArticle>"
        )


def full(data: Path, source: Source, *flags: str) -> int:
    code = run(data, "ingest", "--condition", "x", "--page-size", "20", *flags, transport=source)
    return code or run(data, "link")


def sync(data: Path, source: Source) -> int:
    code = run(data, "ingest", "--since-last", "--page-size", "20", transport=source)
    return code or run(data, "link")


def rows(data: Path) -> list:
    """Every row of every table, without the columns that say when it was fetched."""
    con, out = connect(data), []
    for t in TABLES:
        fetch = "fetched_at" if t == "links" else FETCH
        out.append(con.execute(f"SELECT * EXCLUDE ({fetch}) FROM {t} ORDER BY ALL").fetchall())
    return out


def changes(data: Path) -> list[dict]:
    return [json.loads(x) for x in (data / "tables" / "changes.jsonl").read_text().splitlines()]


def files(data: Path, table: str) -> dict[Path, int]:
    return {f: f.stat().st_mtime_ns for f in (data / "tables" / table).rglob("*.parquet")}


def results_posted(s: Source) -> None:
    """Trial 1 lists a second paper; PubMed's record of its first paper gains a sentence."""
    t = s.trials[nct(1)]
    t |= {"updated": TODAY, "status": "TERMINATED", "refs": [*t["refs"], ("105", "RESULT")]}
    s.papers["105"] = s.paper(2026, ("", "Long-term results."), registry=nct(1))
    s.papers["101"]["sections"].append(("METHODS", f"Participants of {nct(1)} were..."))


def new_trial_and_new_start_year(s: Source) -> None:
    s.trials[nct(46)] = s.trial(46, 2026) | {"updated": TODAY}
    s.papers["106"] = s.paper(2026, ("TRIAL REGISTRATION", nct(46)))
    s.trials[nct(2)] |= {"updated": TODAY, "start": "2030"}  # its row moves partition


def trial_leaves_the_condition(s: Source) -> None:
    del s.trials[nct(3)]  # its background paper 103 is no longer wanted


def trial_withdrawn(s: Source) -> None:
    s.trials[nct(2)] |= {"updated": TODAY, "status": "WITHDRAWN"}


def rebuilt(data: Path, source: Source) -> Path:
    """A full ingest and link of the source as it is now, in a new directory."""
    assert full(data, source) == 0
    return data


def test_every_sync_gives_the_same_tables_as_a_full_rebuild(tmp_path):
    source, data = Source(), tmp_path / "synced"
    assert full(data, source) == 0
    steps = (results_posted, new_trial_and_new_start_year, trial_leaves_the_condition)
    for i, step in enumerate((*steps, trial_withdrawn)):
        step(source)
        assert sync(data, source) == 0
        assert run(data, "check", "--offline") == 0
        full_rebuild = rebuilt(tmp_path / f"full{i}", source)
        assert rows(data) == rows(full_rebuild)
        refs = [(d / "tables" / "unresolved_refs.json").read_text() for d in (data, full_rebuild)]
        assert refs[0] == refs[1]
    removed = sorted([c["table"], c["key"]] for c in changes(data) if c["change"] == "removed")
    assert removed == [["links", [nct(3), "103"]], ["papers", "103"], ["trials", nct(3)]]


def test_a_sync_rewrites_only_what_changed(tmp_path):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    assert source.calls.count("esearch.fcgi") == 3
    logged, before, source.calls = len(changes(data)), files(data, "trials"), []
    trial_withdrawn(source)  # trial 2, which started in 2012
    assert sync(data, source) == 0
    assert source.calls.count("esearch.fcgi") == 1  # its own terms only
    after = files(data, "trials")
    touched = {f.parent.name for f in before.keys() ^ after.keys()}
    touched |= {f.parent.name for f in before.keys() & after.keys() if before[f] != after[f]}
    assert touched == {"start_year=2012"}
    trials = [c for c in changes(data)[logged:] if c["table"] == "trials"]
    assert [(c["key"], c["change"]) for c in trials] == [(nct(2), "updated")]
    assert "status" in trials[0]["columns"]


def test_a_sync_with_nothing_new_changes_nothing(tmp_path):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    results_posted(source)
    assert sync(data, source) == 0
    logged, before, source.calls = len(changes(data)), rows(data), []
    stored = {t: files(data, t) for t in TABLES}
    assert sync(data, source) == 0  # trial 1 comes back (updated today) with the same content
    assert source.calls == ["studies", "studies"]  # the listing and the updates; no PubMed
    assert len(changes(data)) == logged and rows(data) == before
    assert {t: files(data, t) for t in TABLES} == stored


def test_sync_stops_on_schema_drift_and_can_run_again(tmp_path, capsys):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    results_posted(source)
    source.undated = True  # the source stops sending LastUpdatePostDate
    assert sync(data, source) == 2
    assert "no LastUpdatePostDate" in capsys.readouterr().err
    assert run(data, "check", "--offline") == 1
    assert "FAIL  ingest_finished" in capsys.readouterr().out
    source.undated = False
    assert sync(data, source) == 0
    assert run(data, "check", "--offline") == 0


def test_sync_stops_when_a_trial_changed_without_a_recent_update(tmp_path, capsys):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    source.trials[nct(10)] |= {"updated": "2021-03-04", "status": "UNKNOWN"}
    assert sync(data, source) == 2
    assert "differ from ours without an update since" in capsys.readouterr().err


def test_tables_with_other_columns_stop_link(tmp_path, capsys):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    links = next((data / "tables" / "links").glob("*.parquet"))
    duckdb.execute(f"COPY (SELECT *, 1 AS extra FROM '{links}') TO '{links}'")
    assert run(data, "link") == 2
    assert "new column extra" in capsys.readouterr().err
    assert run(data, "link", "--rebuild") == 0
    assert run(data, "check", "--offline") == 0


def test_a_full_ingest_after_a_sync_must_fetch_again(tmp_path):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    results_posted(source)
    assert sync(data, source) == 0
    assert full(data, source) == 2  # the cached full pages are older than the sync
    assert full(data, source, "--refresh") == 0


@pytest.mark.parametrize("synced_before", [False, True])
def test_after_a_sync_stops_plain_ingest_refuses_and_points_to_the_sync(
    tmp_path, capsys, synced_before
):
    # A plain ingest would replay full pages older than the tables and pass every offline check.
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    if synced_before:
        results_posted(source)
        assert sync(data, source) == 0
    new_trial_and_new_start_year(source)
    source.undated = True
    assert sync(data, source) == 2
    source.undated = False
    capsys.readouterr()
    assert full(data, source) == 2
    assert "run `ingest --since-last`" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="ingest --since-last"):
        run(data, "link")
    assert run(data, "check", "--offline") == 1
    assert "run `ingest --since-last`" in capsys.readouterr().out
    assert sync(data, source) == 0
    assert rows(data) == rows(rebuilt(tmp_path / "full", source))


def test_two_changes_on_one_update_day_are_both_caught(tmp_path):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    trial_withdrawn(source)
    assert sync(data, source) == 0
    source.trials[nct(2)] |= {"status": "COMPLETED"}  # changed again, same update day
    assert sync(data, source) == 0
    assert rows(data) == rows(rebuilt(tmp_path / "full", source))


def test_a_change_posted_the_day_before_the_last_run_is_caught(tmp_path):
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    source.trials[nct(5)] |= {"updated": yesterday, "status": "SUSPENDED"}
    assert sync(data, source) == 0
    assert rows(data) == rows(rebuilt(tmp_path / "full", source))


def test_a_reference_added_without_a_new_update_day_is_missed_until_refresh(tmp_path):
    # ClinicalTrials.gov can add a derived reference without moving the update day. The sync
    # can't see it: this test records the miss, and that `ingest --refresh` repairs it.
    source, data = Source(), tmp_path / "data"
    assert full(data, source) == 0
    source.papers["108"] = source.paper(2024, ("", "Results."))
    source.trials[nct(7)]["refs"] = [("108", "DERIVED")]
    assert sync(data, source) == 0
    linked = "SELECT count(*) FROM links WHERE pmid = '108'"
    assert connect(data).execute(linked).fetchone()[0] == 0
    assert rows(data) != rows(rebuilt(tmp_path / "full", source))
    assert full(data, source, "--refresh") == 0
    assert connect(data).execute(linked).fetchone()[0] == 1
