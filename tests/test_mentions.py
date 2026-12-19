"""The own-or-cited rules, one test per rule plus the hard cases. Sentences are written for the
tests in the style of real abstracts; none is copied from a paper."""

import time

import pytest

from trialslink.mentions import decide, find_mentions, sentences

A, B, C = "NCT01234567", "NCT07654321", "NCT05555555"


def rules(text, label="", types=("Journal Article",), registry=()):
    """(ID, rule, role) for each mention in a one-section abstract."""
    found = find_mentions("", [(label, text)], list(registry), list(types))
    return [(m["nct_id"], m["rule"], m["role"]) for m in found]


@pytest.mark.parametrize(
    "label", ["TRIAL REGISTRATION", "CLINICAL TRIAL NUMBER", "CLINICALTRIALS", "REGISTRATION"]
)
def test_registration_section(label):
    # "ClinicalTrials.gov: NCT..." reaches PubMed as the label CLINICALTRIALS and "gov: NCT...".
    assert rules(f"gov: {A}.", label) == [(A, "registration_section", "own")]


@pytest.mark.parametrize(
    "text",
    [
        f"This trial is registered with ClinicalTrials.gov, number {A}.",
        f"ClinicalTrials.gov identifier: {A}.",
        f"(Funded by the Foundation; ClinicalTrials.gov number, {A}.)",
        f"The study was registered at ClinicalTrials.gov ({A}) and is complete.",
        f"Participants came from the intervention arm (Clinicaltrials. gov # {A}).",
    ],
)
def test_registration_statement(text):
    assert rules(text) == [(A, "registration_statement", "own")]


def test_this_study():
    text = f"This randomized, double-blind, placebo-controlled phase 2 study ({A}) assessed safety."
    assert rules(text) == [(A, "this_study", "own")]
    text = f"Here we report the open-label phase 2 trial of drug X ({A})."
    assert rules(text) == [(A, "this_study", "own")]


def test_this_needs_the_noun_phrase_to_end_at_the_id():
    # "This" starts the sentence but the trial is somewhere else.
    assert rules(f"This dose was used in the phase 3 study ({A}).") == [(A, "no_cue", "unclear")]


@pytest.mark.parametrize(
    "text",
    [
        f"Results agree with a previously published trial ({A}).",
        f"The safety profile was consistent with other gene therapy trials ({A}).",
        f"For example, a trial of drug X ({A}) reported one death.",
        f"A phase 2 trial ({A}, Sponsor Inc.) is currently recruiting patients.",
        f"The dose was chosen for a clinical study ({A}), which will be completed in 2027.",
    ],
)
def test_other_trial(text):
    assert rules(text) == [(A, "other_trial", "cited")]


@pytest.mark.parametrize(
    "text",
    [
        f"In this post hoc analysis of the PHOENIX trial ({A}), we examined lung function.",
        f"Serum samples from boys enrolled in a trial of drug X ({A}) were analysed.",
        f"MRI data were obtained as part of a clinical study ({A}) of drug X.",
    ],
)
def test_uses_data_covers_secondary_analyses(text):
    assert rules(text) == [(A, "uses_data", "own")]


def test_title_and_methods_section():
    found = find_mentions(f"Drug X in boys with DMD ({A})", [("METHODS", f"Boys ({B}).")], [], [])
    assert [(m["nct_id"], m["rule"]) for m in found] == [(A, "title"), (B, "methods_section")]
    assert rules(f"Boys ({A}).", "CONCLUSIONS") == [(A, "no_cue", "unclear")]


def test_protocol_paper_is_own():
    found = rules(f"{A}.", "TRIAL REGISTRATION", types=["Clinical Trial Protocol"])
    assert found == [(A, "registration_section", "own")]


def test_systematic_review_citing_many_trials():
    text = f"Included trials: {A}, {B} and {C}. Results of {A} were pooled."
    found = rules(text, types=["Systematic Review"], registry=[A])
    assert {(n, role) for n, _, role in found} == {(A, "cited"), (B, "cited"), (C, "cited")}
    assert {rule for _, rule, _ in found} == {"review_paper"}


def test_a_review_still_reports_its_own_registration():
    assert rules(f"Trial registration: {A}.", types=["Review"]) == [
        (A, "registration_statement", "own")
    ]


def test_paper_reporting_two_trials():
    assert rules(f"Clinicaltrials.gov identifiers: {A} and {B}.") == [
        (A, "registration_statement", "own"),
        (B, "registration_statement", "own"),
    ]
    # A short gap with no cue: the second ID shares the first one's rule.
    assert rules(f"Data from two trials ({A}; {B}) were combined.") == [
        (A, "uses_data", "own"),
        (B, "uses_data", "own"),
    ]


def test_extension_names_its_parent():
    text = f"This extension ({B}) enrolled boys who completed the previous 24-week trial ({A})."
    assert rules(text) == [(B, "this_study", "own"), (A, "other_trial", "cited")]


def test_cue_does_not_reach_past_the_sentence():
    text = f"Earlier work was limited. The phase 2 trial ({A}) tested drug X."
    assert rules(text) == [(A, "no_cue", "unclear")]


def test_a_link_repeating_an_id_is_not_another_mention():
    text = f"{A} (https://clinicaltrials.gov/study/{A}?term={A})."
    assert rules(text, "TRIAL REGISTRATION") == [(A, "registration_section", "own")]
    # ...but a link that is the only place the ID appears still counts.
    text = f"Clinical trial registration: https://clinicaltrials.gov/ct2/show/{A}."
    assert rules(text) == [(A, "registration_statement", "own")]


def test_registry_field():
    assert rules("", registry=[A]) == [(A, "registry_field", "own")]


def test_sentences_do_not_split_inside_brackets():
    text = "Two trials (Study 101. Study 102) ended. The third began."
    assert [text[s:e] for s, e in sentences(text)] == [
        "Two trials (Study 101. Study 102) ended.",
        "The third began.",
    ]


def test_every_mention_quotes_its_id_and_place():
    found = find_mentions("", [("METHODS", "x " * 200 + f"previous trial ({A}).")], [B], [])
    assert all(m["nct_id"] in m["text"] for m in found)
    assert [(m["where"], m["section"]) for m in found] == [
        ("abstract", "METHODS"),
        ("registry field", ""),
    ]
    assert found[0]["text"].startswith("...") and len(found[0]["text"]) < 220


def test_decide_prefers_the_text_and_own_over_cited():
    own, cited, unclear, registry = (
        {"where": w, "role": r}
        for w, r in [
            ("abstract", "own"),
            ("abstract", "cited"),
            ("abstract", "unclear"),
            ("registry field", "own"),
        ]
    )
    assert decide([cited, own]) is own
    assert decide([registry, cited]) is cited
    assert decide([unclear, registry]) is registry
    assert decide([unclear]) is unclear


@pytest.mark.parametrize(
    "lead",
    [
        "this " + "a-" * 400 + " ",  # once 40 of these took 33 s: every way to split the hyphens
        "this " + "a-b " * 400,
        ("this " + "ab cd " * 4) * 200,
        "another " + "a-" * 400 + " ",
    ],
)
def test_long_hyphen_runs_are_read_in_linear_time(lead):
    start = time.perf_counter()
    assert rules(lead + f"({A}).") == [(A, "no_cue", "unclear")]
    assert time.perf_counter() - start < 1


def test_a_cue_word_can_end_a_hyphenated_word():
    assert rules(f"Results of this sub-study ({A}) are given.")[0][1] == "this_study"
    assert rules(f"Unlike other sub-studies ({A}), we...")[0][1] == "other_trial"
