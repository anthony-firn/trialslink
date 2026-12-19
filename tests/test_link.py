from trialslink.fetch import Response
from trialslink.ids import find_ncts
from trialslink.link import resolve
from trialslink.mentions import find_mentions
from trialslink.records import paper_rows


def trial(nct, refs=(), aliases=()):
    return {
        "nct_id": nct,
        "aliases": list(aliases),
        "fetched_at": "2026-12-05T00:00:00+00:00",
        "content_hash": "t" + nct,
        "references": [{"pmid": p, "type": t, "doi": d} for p, t, d in refs],
    }


def paper(pmid, doi=None, databank=(), abstract="", types=("Journal Article",), label=""):
    sections = [(label, abstract)] if abstract else []
    return {
        "pmid": pmid,
        "doi": doi,
        "databank_ncts": list(databank),
        "text_ncts": find_ncts(abstract),
        "pub_types": list(types),
        "mentions": find_mentions("", sections, list(databank), list(types)),
        "fetched_at": "2026-12-05T00:00:01+00:00",
        "content_hash": "p" + pmid,
    }


IDS = ("NCT00000001", "11")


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


def test_meta_analysis_is_downgraded():
    links, _ = resolve(
        [trial("NCT00000001")], [paper("11", databank=["NCT00000001"], types=["Meta-Analysis"])]
    )
    link = one(links, "NCT00000001", "11")
    assert link["confidence"] == "medium" and "meta-analysis" in link["reason"]


def test_review_naming_trials_is_low():
    p = paper("11", databank=["NCT00000001"], types=["Systematic Review"])
    link = one(resolve([trial("NCT00000001")], [p])[0], "NCT00000001", "11")
    assert link["confidence"] == "low" and "systematic review" in link["reason"]
    assert link["role"] == "cited" and link["role_rule"] == "review_paper"


def test_abstract_mention_without_cue_is_medium_and_found_by_pubmed():
    links, _ = resolve([trial("NCT00000001")], [paper("11", abstract="NCT00000001")])
    link = one(links, "NCT00000001", "11")
    assert link["confidence"] == "medium" and link["found_by"] == "pubmed"
    assert link["role"] == "unclear" and "nothing near the mention" in link["reason"]


def test_registration_statement_alone_is_high_and_quotes_it():
    text = "Funded by the sponsor; ClinicalTrials.gov number, NCT00000001."
    link = one(resolve([trial("NCT00000001")], [paper("11", abstract=text)])[0], *IDS)
    assert link["confidence"] == "high" and "pubmed_registration" in link["evidence"]
    assert (link["role"], link["role_rule"]) == ("own", "registration_statement")
    assert link["role_where"] == "abstract" and "number, NCT00000001" in link["role_text"]


def test_two_trials_in_one_registration_section_are_both_high():
    p = paper("11", abstract="NCT00000001 and NCT00000002.", label="TRIAL REGISTRATION")
    links, _ = resolve([trial("NCT00000001"), trial("NCT00000002")], [p])
    assert [x["confidence"] for x in links] == ["high", "high"]
    assert links[0]["role_where"] == "abstract: TRIAL REGISTRATION"


def test_abstract_citing_another_trial_is_low_and_says_why():
    text = "This dose was chosen for a phase 2 trial (NCT00000001), which is currently recruiting."
    link = one(resolve([trial("NCT00000001")], [paper("11", abstract=text)])[0], *IDS)
    assert link["confidence"] == "low" and "pubmed_cites" in link["evidence"]
    assert "names it as another trial" in link["reason"] and "NCT00000001" in link["role_text"]


def test_registry_field_does_not_outweigh_the_text():
    # PubMed's registry field lists trials an article names, not only its own.
    t = trial("NCT00000001", [("11", "DERIVED", None)])
    text = "A phase 2 trial in patients (NCT00000001) is currently recruiting."
    link = one(resolve([t], [paper("11", databank=["NCT00000001"], abstract=text)])[0], *IDS)
    assert link["confidence"] == "low" and link["role"] == "cited"


def test_a_sponsor_result_keeps_a_cited_paper_at_medium():
    t = trial("NCT00000001", [("11", "RESULT", None)])
    text = "Our findings agree with the previous trial (NCT00000001)."
    link = one(resolve([t], [paper("11", abstract=text)])[0], *IDS)
    assert link["confidence"] == "medium" and link["role"] == "cited"


def test_extension_paper_names_its_parent_trial():
    text = (
        "This open-label extension (NCT00000002) enrolled boys who completed the previous "
        "24-week trial (NCT00000001)."
    )
    links, _ = resolve([trial("NCT00000001"), trial("NCT00000002")], [paper("11", abstract=text)])
    parent, extension = one(links, *IDS), one(links, "NCT00000002", "11")
    assert (extension["role"], extension["confidence"]) == ("own", "medium")
    assert (parent["role"], parent["confidence"]) == ("cited", "low")


def test_trial_the_paper_does_not_name_has_no_role():
    link = one(resolve([trial("NCT00000001", [("11", "RESULT", None)])], [paper("11")])[0], *IDS)
    assert link["role"] is link["role_rule"] is link["role_where"] is link["role_text"] is None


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


def test_registry_field_with_two_ids_names_both():
    # As PubMed sent PMID 30130439: no whitespace between the accession numbers.
    bank = "".join(
        f"<AccessionNumber>{n}</AccessionNumber>" for n in ("NCT02718716", "NCT03052751")
    )
    xml = (
        "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>11</PMID><Article>"
        "<ArticleTitle>T</ArticleTitle><DataBankList><DataBank><DataBankName>ClinicalTrials.gov"
        f"</DataBankName><AccessionNumberList>{bank}</AccessionNumberList></DataBank>"
        "</DataBankList></Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"
    )
    (p,) = paper_rows(
        [Response("k", "https://pubmed.ncbi.nlm.nih.gov/11/", "t", "h", xml.encode())]
    )
    assert p["databank_ncts"] == ["NCT02718716", "NCT03052751"]
    assert [m["rule"] for m in p["mentions"]] == ["registry_field", "registry_field"]
