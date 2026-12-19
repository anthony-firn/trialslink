"""Turn cached raw responses into rows. Every row carries its provenance."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections.abc import Iterable

from .fetch import Response, sha256
from .ids import find_ncts, normalize_doi, normalize_pmid
from .mentions import find_mentions


class SchemaDrift(RuntimeError):
    """A source record or a stored table no longer has the shape this code reads and writes."""


def valid_json(body: bytes) -> str | None:
    """For ClinicalTrials.gov pages and PubMed searches. NCBI can send errors with HTTP 200."""
    try:
        data = json.loads(body)
    except ValueError as e:
        return f"invalid JSON ({e})"
    if not isinstance(data, dict):
        return f"expected a JSON object, got {type(data).__name__}"
    ok = isinstance(data.get("studies"), list) or "count" in data.get("esearchresult", {})
    return None if ok else f"unexpected body: {body[:200]!r}"


def valid_xml(body: bytes) -> str | None:
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        return f"truncated or invalid XML ({e})"
    return None if root.tag == "PubmedArticleSet" else f"unexpected root <{root.tag}>"


def provenance(resp: Response, url: str, raw: bytes) -> dict:
    return {
        "source": url.split("/")[2],  # the record's host: clinicaltrials.gov or pubmed.ncbi...
        "source_url": url,
        "fetched_at": resp.fetched_at,
        "raw_key": resp.key,
        "content_hash": sha256(raw),
    }


def ctgov_total(page: Response) -> int | None:
    return json.loads(page.body).get("totalCount")


def esearch_result(resp: Response) -> tuple[int, list[str]]:
    result = json.loads(resp.body)["esearchresult"]
    return int(result["count"]), result["idlist"]


def trial_rows(pages: Iterable[Response]) -> list[dict]:
    rows = []
    for page in pages:
        for study in json.loads(page.body)["studies"]:
            try:
                p = study["protocolSection"]
                ident, status = p["identificationModule"], p.get("statusModule", {})
                nct = ident["nctId"]
            except KeyError as e:
                raise SchemaDrift(f"a ClinicalTrials.gov study has no {e}: {page.url}") from e
            start = status.get("startDateStruct", {}).get("date", "")[:4]
            refs = p.get("referencesModule", {}).get("references", [])
            canonical = json.dumps(study, sort_keys=True).encode()
            rows.append(
                {
                    "nct_id": nct,
                    "aliases": ident.get("nctIdAliases", []),
                    "title": ident.get("briefTitle"),
                    "status": status.get("overallStatus"),
                    "start_year": int(start) if start.isdigit() else None,
                    "last_update": status.get("lastUpdatePostDateStruct", {}).get("date"),
                    "has_results": bool(study.get("hasResults")),
                    "phases": p.get("designModule", {}).get("phases", []),
                    "references": [
                        {
                            "pmid": normalize_pmid(r.get("pmid")),
                            "type": r.get("type", "UNKNOWN"),
                            "doi": normalize_doi(r.get("citation")),
                        }
                        for r in refs
                    ],
                    **provenance(page, f"https://clinicaltrials.gov/study/{nct}", canonical),
                }
            )
    return rows


def _text(el: ET.Element | None) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def _first(el: ET.Element, *paths: str) -> ET.Element | None:
    # Not `find(a) or find(b)`: an element without children is falsy.
    return next((found for found in map(el.find, paths) if found is not None), None)


def paper_rows(responses: Iterable[Response]) -> list[dict]:
    rows = []
    for resp in responses:
        for art in ET.fromstring(resp.body):  # PubmedArticle or PubmedBookArticle
            pmid = normalize_pmid(_text(_first(art, "MedlineCitation/PMID", "BookDocument/PMID")))
            if not pmid:
                continue
            title = _text(
                _first(
                    art, ".//Article/ArticleTitle", ".//BookDocument/ArticleTitle", ".//BookTitle"
                )
            )
            parts = art.iter("AbstractText")
            sections = [(a.get("Label") or a.get("NlmCategory") or "", _text(a)) for a in parts]
            abstract = " ".join(text for _, text in sections)
            # Only the paper's own IDs: its reference list nests the IDs of papers it cites.
            ids = {a.get("IdType"): a.text for a in art.findall("*/ArticleIdList/ArticleId")}
            doi = ids.get("doi") or _text(art.find(".//ELocationID[@EIdType='doi']"))
            year = _text(_first(art, ".//PubDate/Year", ".//PubDate/MedlineDate"))[:4]
            banks = art.findall(
                ".//DataBank[DataBankName='ClinicalTrials.gov']/AccessionNumberList"
            )
            # One AccessionNumber per ID; PubMed may send them with nothing in between.
            registry = find_ncts(" ".join(_text(a) for b in banks for a in b))
            pub_types = [_text(t) for t in art.iter("PublicationType")]
            rows.append(
                {
                    "pmid": pmid,
                    "doi": normalize_doi(doi),
                    "title": title,
                    "journal": art.findtext(".//Journal/Title"),
                    "pub_year": int(year) if year.isdigit() else None,
                    "pub_types": pub_types,
                    "databank_ncts": registry,
                    "text_ncts": find_ncts(f"{title} {abstract}"),
                    # Where each NCT ID appears and whether it reads as the paper's own trial.
                    "mentions": find_mentions(title, sections, registry, pub_types),
                    **provenance(
                        resp, f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", ET.tostring(art)
                    ),
                }
            )
    return rows
