import pytest

from trialslink.ids import doi_key, find_ncts, normalize_doi, normalize_pmid


def test_find_ncts_normalizes_and_dedupes():
    text = "Registered as NCT 01234567 (nct01234567); see also NCT-07654321 but not NCT0123456."
    assert find_ncts(text) == ["NCT01234567", "NCT07654321"]
    assert find_ncts(None) == []


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://doi.org/10.1016/S0140-6736(15)60025-3.", "10.1016/s0140-6736(15)60025-3"),
        (
            "Lancet. 2015;385:1748. doi: 10.1016/S0140-6736(15)60025-3. Epub 2015 Apr 20.",
            "10.1016/s0140-6736(15)60025-3",
        ),
        ("(see doi:10.1002/ppul.23547)", "10.1002/ppul.23547"),
        ("10.1002%2Fppul.23547", "10.1002/ppul.23547"),
        (
            "10.1002/1097-4679(198607)42:4<552::AID-JCLP2270420416>3.0.CO;2-8",
            "10.1002/1097-4679(198607)42:4<552::aid-jclp2270420416>3.0.co;2-8",
        ),
        (
            "J Clin Psychol. 1986. doi: 10.1002/1097-4679(198607)42:43.0.co;2-8.",
            "10.1002/1097-4679(198607)42:43.0.co;2-8",
        ),
        ("Pediatr Pulmonol. 2017;52(4):508-515.", None),
        (None, None),
    ],
)
def test_normalize_doi(raw, expected):
    assert normalize_doi(raw) == expected


def test_normalize_pmid():
    assert normalize_pmid(" 0025907158 ") == "25907158"
    assert normalize_pmid(25907158) == "25907158"
    assert normalize_pmid("PMC123") is None
    assert normalize_pmid("0") is None
    assert normalize_pmid(None) is None


def test_doi_key_matches_a_sici_doi_to_its_stripped_citation():
    real = normalize_doi("10.1002/1097-4679(198607)42:4<552::AID-JCLP2270420416>3.0.CO;2-8")
    cited = normalize_doi("J Clin Psychol. 1986. doi: 10.1002/1097-4679(198607)42:43.0.co;2-8.")
    assert real != cited and doi_key(real) == doi_key(cited) == cited
    assert doi_key("10.1002/ppul.23547") == "10.1002/ppul.23547" and doi_key(None) is None
