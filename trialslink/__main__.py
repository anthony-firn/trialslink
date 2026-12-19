"""Command line: python -m trialslink ingest|link|check|report|evaluate"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import httpx

from . import __version__
from .check import run_checks
from .evaluate import evaluate
from .fetch import Fetcher, FetchError, log
from .ingest import SyncError, ingest, ingest_since_last
from .link import build
from .records import SchemaDrift
from .report import write_report


def make_fetcher(data_dir: Path, refresh: bool, transport: httpx.BaseTransport | None) -> Fetcher:
    # Contact details and an API key are optional, sent only if set, and never cached.
    email, api_key = os.environ.get("TRIALSLINK_EMAIL"), os.environ.get("NCBI_API_KEY")
    ncbi = {"tool": "trialslink"} | ({"email": email} if email else {})
    ncbi |= {"api_key": api_key} if api_key else {}
    agent = f"trialslink/{__version__}" + (f" (mailto:{email})" if email else "")
    headers = {"User-Agent": agent}
    client = httpx.Client(timeout=60, headers=headers, transport=transport, follow_redirects=True)
    # NCBI allows 3 requests/s without a key and 10 with one; we stay under both. For
    # ClinicalTrials.gov, 1.3 s apart keeps under the ~50 a minute often cited for its API.
    intervals = {"ctgov": 1.3, "pubmed": 0.15 if api_key else 0.4}
    return Fetcher(data_dir / "raw", client, intervals, {"pubmed": ncbi}, refresh=refresh)


def main(argv: list[str] | None = None, transport: httpx.BaseTransport | None = None) -> int:
    ap = argparse.ArgumentParser(prog="trialslink", description=__doc__)
    ap.add_argument("--data", type=Path, default=Path("data"), help="default: ./data")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest", help="fetch trials and papers into the raw cache (resumable)")
    p.add_argument("--condition", help="default: Duchenne muscular dystrophy")
    p.add_argument("--page-size", type=int, default=100)
    how = p.add_mutually_exclusive_group()
    how.add_argument("--refresh", action="store_true", help="ignore the cache and fetch again")
    how.add_argument(
        "--since-last", action="store_true", help="fetch only trials updated since the last run"
    )
    p = sub.add_parser("link", help="parse the cache, resolve links, update the Parquet tables")
    p.add_argument("--rebuild", action="store_true", help="replace the tables instead")
    p = sub.add_parser("check", help="completeness and freshness checks; exit 1 on any FAIL")
    p.add_argument("--max-age-days", type=float, default=7.0)
    p.add_argument("--offline", action="store_true", help="don't ask ClinicalTrials.gov")
    p = sub.add_parser("report", help="counts, labelled sample, layout comparison")
    p.add_argument("--out", type=Path, default=Path("report"))
    p.add_argument("--sample", type=int, default=20)
    p.add_argument("--scale", type=int, nargs="+", default=[1], help="layout test sizes, x rows")
    p = sub.add_parser("evaluate", help="own-or-cited rules against labels; exit 1 on a mismatch")
    p.add_argument("labels", type=Path, help="CSV: nct_id, pmid, label (own|cited|unsure), why")
    args = ap.parse_args(argv)
    args.data.mkdir(parents=True, exist_ok=True)

    if args.cmd == "ingest":
        fetcher = make_fetcher(args.data, args.refresh, transport)
        try:
            if args.since_last:
                if args.condition:
                    raise SyncError("--since-last continues the last run's condition")
                ingest_since_last(fetcher, args.data, args.page_size)
            else:
                condition = args.condition or "Duchenne muscular dystrophy"
                ingest(fetcher, args.data, condition, args.page_size)
        except (FetchError, SyncError, SchemaDrift) as e:
            log(f"ingest stopped: {e}")
            return 2
    elif args.cmd == "link":
        try:
            print(build(args.data, args.rebuild))
        except SchemaDrift as e:
            log(f"link stopped: {e}")
            return 2
    elif args.cmd == "check":
        live = None if args.offline else make_fetcher(args.data, True, transport)
        results = run_checks(args.data, args.max_age_days, live)
        for c in results:
            print(f"{c.status:4}  {c.name:22}  {c.detail}")
        return 1 if any(c.status == "FAIL" for c in results) else 0
    elif args.cmd == "report":
        print(write_report(args.data, args.out, args.sample, tuple(args.scale)))
    elif args.cmd == "evaluate":
        text, ok = evaluate(args.data, args.labels)
        print(text)
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
