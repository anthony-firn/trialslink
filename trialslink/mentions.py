"""Own trial or citation: where a paper names an NCT ID, and what the words around it say.

A paper names a trial either because it reports it (results, protocol, an analysis of its data)
or because it cites it (a parent trial, the trial a dose went to, the trials a review covers).
A PubMed record has three places to look: the title, the abstract with its section labels, and
the registry field (DataBank). Each mention gets a role from the first rule in `_rule` that
matches, and keeps the rule, the place and the text. README "Own trial or citation" lists the
rules and what they miss.
"""

from __future__ import annotations

import re

from .ids import NCT_RE

OWN, CITED, UNCLEAR = "own", "cited", "unclear"
ROLES = {
    "registration_section": OWN,
    "registration_statement": OWN,
    "review_paper": CITED,
    "this_study": OWN,
    "other_trial": CITED,
    "uses_data": OWN,
    "title": OWN,
    "methods_section": OWN,
    "no_cue": UNCLEAR,
    "registry_field": OWN,
}
REGISTRATION = {"registration_section", "registration_statement"}
# Reviews discuss trials; they don't report them. Meta-Analysis is left out: sponsors file pooled
# analyses of their own trials' data under it.
CITING_TYPES = {"Review", "Systematic Review"}


def _re(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# Labels authors give a registration statement ("TRIAL REGISTRATION", "CLINICALTRIALS.GOV
# IDENTIFIER", "CLINICAL TRIAL NUMBER"). PubMed splits "ClinicalTrials.gov: NCT..." into the
# label CLINICALTRIALS and the text "gov: NCT...", so that label counts too.
REGISTRATION_LABEL = _re(r"regist|identifier|^clinicaltrials|trial numbers?\b")
METHODS_LABEL = _re(r"\b(?:method|design|setting|participants|patients|objective|aims?|purpose)")
# Words before the ID: "registered with ClinicalTrials.gov, number", "identifier:".
REGISTERED = _re(
    r"\bregist(?:ered|ration|er)\b|\bidentifiers?\b|\bNCT (?:number|no\b)"
    r"|clinical ?trials?\W?\s?gov\W{0,3}(?:number|no\b|id\b|#)"
)
# "This open-label extension study (NCT...": the noun phrase ends at the ID. The words between
# can't be verbs or prepositions, so "this dose was used in the phase 3 study (NCT..." fails.
# Words and the gaps between them are possessive (++): a hyphenated word is read one way only,
# so a long run of hyphens can't make the search try every way of splitting it. A cue word may
# still end a hyphenated word ("sub-study").
_WORD = r"(?!(?:is|are|was|were|be|been|has|have|had|for|in|of|to|as|by|with|from|at|on)\b)[\w-]++"
_TAIL = r"(?:[\w-]*?-)?"
THIS_STUDY = _re(
    rf"\b(?:this|our|the present|the current)\W++(?:{_WORD}\W++){{0,8}}?{_TAIL}"
    r"(?:stud(?:y|ies)|trials?|extension|analys[ie]s|substudy|registry|cohort)"
    r"(?:\W+of\W+[\w-]+)?\W*$"
    r"|\b(?:here(?:in)?|in this (?:paper|report|article)),? we\b|\bwe (?:report|present|describe)\b"
)
OTHER_TRIAL = _re(
    r"\b(?:previous(?:ly)?|earlier|preceding|predecessor|original)\b|\bprior\b(?!\W+to\b)"
    rf"|\b(?:parent|other|another)\b(?:\W++[\w-]++){{0,4}}?\W++{_TAIL}(?:stud(?:y|ies)|trials?)\b"
    r"|\bfor (?:example|instance)\b|\be\.g\."
)
# Words after the ID: "(NCT...), which is currently recruiting" is a trial running elsewhere.
OTHER_TRIAL_AFTER = _re(
    r"^[^;]{0,60}?\b(?:currently|(?:is|are) (?:recruiting|ongoing|underway|planned)|will be)\b"
)
USES_DATA = _re(
    r"\bdata\b|\bparticipa(?:nts?|ted|ting)\b|\benrol(?:led|ling|ment)\b|\bsamples?\b"
    r"|\bspecimens?\b|\bpost[- ]hoc\b|\bsub-?stud(?:y|ies)\b|\bas part of\b"
    r"|\b(?:secondary|exploratory|interim|pooled|integrated|baseline|subgroup) analys[ie]s\b"
)
REGISTRY_PREFIX = _re(r"\W*clinical ?trials?\W?\s?gov\W*$")  # "(ClinicalTrials.gov: NCT..."
LIST_GAP = 40  # an ID this close after another, with no cue between, shares its role


def sentences(text: str) -> list[tuple[int, int]]:
    """Sentence spans. A full stop inside brackets ("(Study 103. NCT...)") doesn't end one."""
    spans, start, depth = [], 0, 0
    for i, ch in enumerate(text):
        depth = max(0, depth + (ch in "([") - (ch in ")]"))
        nxt = text[i + 1 : i + 3]
        if ch in ".!?" and not depth and len(nxt) == 2 and nxt[0] == " " and nxt[1].isupper():
            spans.append((start, i + 1))
            start = i + 2
    return spans + [(start, len(text))] if start < len(text) else spans


def quote(text: str, start: int, end: int) -> str:
    """The words around a match: enough to check the decision by eye."""
    a, b = max(0, start - 150), min(len(text), end + 50)
    return ("..." if a else "") + text[a:b].strip() + ("..." if b < len(text) else "")


def in_url(text: str, at: int) -> bool:
    """The ID at `at` sits inside a link ("clinicaltrials.gov/study/NCT...?term=NCT...")."""
    token = text[:at].split()[-1] if at and not text[at - 1].isspace() else ""
    return any(s in token.lower() for s in ("http", "www.", "gov/", "="))


def _rule(where: str, section: str, lead: str, after: str, review: bool, prev: dict | None) -> str:
    """The first rule that matches. `lead` is the text since the sentence start or the previous
    ID, `after` the text up to the next ID or the sentence end."""
    if where == "abstract" and REGISTRATION_LABEL.search(section):
        return "registration_section"
    if REGISTERED.search(lead):
        return "registration_statement"
    if review:
        return "review_paper"
    if THIS_STUDY.search(REGISTRY_PREFIX.sub("", lead)):
        return "this_study"
    if OTHER_TRIAL.search(lead) or OTHER_TRIAL_AFTER.search(after):
        return "other_trial"
    if USES_DATA.search(lead):
        return "uses_data"
    if prev and len(lead) <= LIST_GAP:  # "(NCT... and NCT...)": a list shares one role
        return prev["rule"]
    if where == "title":
        return "title"
    if METHODS_LABEL.search(section):
        return "methods_section"
    return "no_cue"


def _mention(nct: str, where: str, section: str, rule: str, text: str) -> dict:
    return {
        "nct_id": nct,
        "where": where,
        "section": section,
        "rule": rule,
        "role": ROLES[rule],
        "text": text,
    }


def _text_mentions(where: str, section: str, text: str, review: bool) -> list[dict]:
    out: list[dict] = []
    for s, e in sentences(text):
        sentence, prev, last, ids = text[s:e], None, 0, []
        for m in NCT_RE.finditer(sentence):
            # A link that repeats an ID the sentence already named isn't another mention.
            if not (in_url(sentence, m.start()) and m[1] in {i[1] for i in ids}):
                ids.append(m)
        for i, m in enumerate(ids):
            lead = sentence[last : m.start()]
            after = sentence[m.end() : ids[i + 1].start() if i + 1 < len(ids) else None]
            rule = _rule(where, section, lead, after, review, prev)
            prev = _mention("NCT" + m[1], where, section, rule, quote(sentence, m.start(), m.end()))
            out.append(prev)
            last = m.end()
    return out


def find_mentions(
    title: str, sections: list[tuple[str, str]], registry: list[str], pub_types: list[str]
) -> list[dict]:
    """Every NCT ID a PubMed record names, where, and the role the rules give it.

    sections: (label, text) for each part of the abstract; the label is "" when there is none.
    registry: the NCT IDs in PubMed's registry field (DataBank)."""
    review = bool(CITING_TYPES & set(pub_types))
    out = _text_mentions("title", "", title, review)
    for label, text in sections:
        out += _text_mentions("abstract", label, text, review)
    rule = "review_paper" if review else "registry_field"
    return out + [_mention(n, "registry field", "", rule, ", ".join(registry)) for n in registry]


def decide(mentions: list[dict]) -> dict:
    """One decision per (paper, trial): what the text says first, own before cited; then the
    registry field; an unclear mention only when nothing else names the trial."""

    def rank(m: dict) -> int:
        if m["where"] == "registry field":
            return 2
        return {OWN: 0, CITED: 1, UNCLEAR: 3}[m["role"]]

    return min(mentions, key=rank)
