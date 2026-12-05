from trialslink.link import resolve


def trial(nct, refs=(), aliases=()):
    return {
        "nct_id": nct,
        "aliases": list(aliases),
        "fetched_at": "2026-12-05T00:00:00+00:00",
        "content_hash": "t" + nct,
        "references": [{"pmid": p, "type": t, "doi": d} for p, t, d in refs],
    }


def paper(pmid, doi=None, databank=(), text=(), types=("Journal Article",)):
    return {
        "pmid": pmid,
        "doi": doi,
        "databank_ncts": list(databank),
        "text_ncts": list(text),
        "pub_types": list(types),
        "fetched_at": "2026-12-05T00:00:01+00:00",
        "content_hash": "p" + pmid,
    }


def one(links, nct, pmid):
    (link,) = [x for x in links if x["nct_id"] == nct and x["pmid"] == pmid]
    return link


def test_both_sides_agree_is_high():
    links, _ = resolve(
        [trial("NCT00000001", [("11", "RESULT", None)])], [paper("11", databank=["NCT00000001"])]
    )
    link = one(links, "NCT00000001", "11")
    assert link["confidence"] == "high" and link["found_by"] == "ctgov+pubmed"
    assert link["evidence"] == ["ctgov_result", "pubmed_databank"]


def test_background_citation_of_another_trial_is_low_and_says_why():
    trials = [trial("NCT00000001", [("11", "BACKGROUND", None)]), trial("NCT00000002")]
    links, _ = resolve(trials, [paper("11", databank=["NCT00000002"])])
    bg = one(links, "NCT00000001", "11")
    assert bg["confidence"] == "low" and "NCT00000002" in bg["reason"]
    assert one(links, "NCT00000002", "11")["confidence"] == "high"


def test_review_is_downgraded():
    links, _ = resolve(
        [trial("NCT00000001")], [paper("11", databank=["NCT00000001"], types=["Systematic Review"])]
    )
    link = one(links, "NCT00000001", "11")
    assert link["confidence"] == "medium" and "systematic review" in link["reason"]


def test_abstract_mention_only_is_medium_and_found_by_pubmed():
    links, _ = resolve([trial("NCT00000001")], [paper("11", text=["NCT00000001"])])
    link = one(links, "NCT00000001", "11")
    assert link["confidence"] == "medium" and link["found_by"] == "pubmed"


def test_doi_conflict_flags_a_mistyped_pmid():
    t = trial("NCT00000001", [("11", "RESULT", "10.1000/right")])
    links, _ = resolve([t], [paper("11", doi="10.1000/other")])
    link = one(links, "NCT00000001", "11")
    assert link["confidence"] == "low" and "DOI differs" in link["reason"]


def test_doi_only_citation_resolves_to_pmid():
    t = trial("NCT00000001", [(None, "RESULT", "10.1000/xyz")])
    links, unresolved = resolve([t], [paper("11", doi="10.1000/xyz")])
    assert one(links, "NCT00000001", "11")["evidence"] == ["ctgov_result", "via_doi"]
    assert unresolved == []


def test_obsolete_alias_maps_to_current_trial():
    t = trial("NCT00000001", aliases=["NCT00000009"])
    links, _ = resolve([t], [paper("11", databank=["NCT00000009"])])
    assert "via_alias" in one(links, "NCT00000001", "11")["evidence"]


def test_unresolvable_reference_is_reported_not_dropped():
    links, unresolved = resolve([trial("NCT00000001", [("99", "RESULT", None)])], [])
    assert links == [] and unresolved[0]["pmid"] == "99"


def test_link_keeps_hashes_of_both_records():
    links, _ = resolve([trial("NCT00000001", [("11", "DERIVED", None)])], [paper("11")])
    link = one(links, "NCT00000001", "11")
    assert link["trial_content_hash"] == "tNCT00000001" and link["paper_content_hash"] == "p11"


SICI = "10.1002/(sici)1097-4598(199606)19:6<777::aid-mus15>3.0.co;2-i"
SICI_CITED = "10.1002/(sici)1097-4598(199606)19:63.0.co;2-i"  # as trial records print it


def test_sici_doi_is_kept_and_matches_its_stripped_citation():
    links, _ = resolve([trial("NCT00000001", [("11", "RESULT", SICI_CITED)])], [paper("11", SICI)])
    link = one(links, "NCT00000001", "11")
    assert link["doi"] == SICI and "doi_conflict" not in link["evidence"]


def test_a_doi_key_two_papers_share_resolves_nothing():
    twin = SICI.replace("<777::aid-mus15>", "<790::aid-mus16>")
    t = trial("NCT00000001", [(None, "RESULT", SICI_CITED)])
    links, unresolved = resolve([t], [paper("11", SICI), paper("12", twin)])
    assert links == [] and unresolved[0]["doi"] == SICI_CITED
