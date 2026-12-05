"""Identifier normalization for NCT IDs, PMIDs and DOIs."""

from __future__ import annotations

import re
from urllib.parse import unquote

NCT_RE = re.compile(r"\bNCT[\s-]?(\d{8})\b", re.IGNORECASE)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"]+")


def find_ncts(text: str | None) -> list[str]:
    """All NCT IDs mentioned in free text, normalized to 'NCT' + 8 digits."""
    return sorted({"NCT" + m for m in NCT_RE.findall(text or "")})


def normalize_pmid(raw: str | int | None) -> str | None:
    s = str(raw or "").strip()
    return str(int(s)) if s.isdigit() and int(s) > 0 else None


def normalize_doi(raw: str | None) -> str | None:
    """Pull one DOI out of a URL, a 'doi:' string or a citation; lowercase it (DOIs ignore case)."""
    m = DOI_RE.search(unquote(raw or ""))
    if not m:
        return None
    doi = m.group(0)
    # Citations end DOIs with punctuation; keep a closing bracket only if the DOI opened one.
    while doi and (doi[-1] in ".,;]" or (doi[-1] == ")" and doi.count(")") > doi.count("("))):
        doi = doi[:-1]
    return doi.lower()


def doi_key(doi: str | None) -> str | None:
    """A key for matching DOIs across sources, not a DOI. Old Wiley DOIs contain "<...>" (SICI),
    which HTML-stripped citations lose, so the key drops it on both sides. Two DOIs can share a
    key; callers must treat a shared key as ambiguous."""
    return re.sub(r"<[^>]*>", "", doi) if doi else None
