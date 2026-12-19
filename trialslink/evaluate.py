"""Measure the own-or-cited rules (mentions.py) against labelled (paper, trial) pairs.

The labels must cover every pair where a paper names a trial, no more and no fewer, so a rate
can't come from a convenient subset. Labels: own (the paper reports the trial: results,
protocol, or an analysis of its data, samples or participants), cited (it names the trial for
another reason), unsure (left out of the rates, and counted).
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Callable
from pathlib import Path

from .link import connect
from .report import md_table

PAIRS = """SELECT nct_id, pmid, confidence, role, role_rule, role_where FROM links
    WHERE role IS NOT NULL ORDER BY pmid, nct_id"""
ROLES = ("own", "cited", "unclear")


def wilson(k: int, n: int, z: float = 1.96) -> str:
    """95% Wilson interval for k of n."""
    if not n:
        return "n/a"
    p, d = k / n, 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return f"{max(0.0, centre - half):.0%}-{min(1.0, centre + half):.0%}"


def rate(rows: list[dict], hit: Callable[[dict], bool]) -> list:
    """How many rows `hit`, of how many."""
    k = sum(map(hit, rows))
    return [k, len(rows), f"{k / len(rows):.0%}" if rows else "n/a", wilson(k, len(rows))]


def agrees(r: dict) -> bool:
    return r["label"] == r["role"]


def evaluate(data_dir: Path, labels_path: Path) -> tuple[str, bool]:
    """A Markdown report, and False if the labels don't match the pairs in the tables."""
    m = json.loads((data_dir / "manifest.json").read_text())
    cur = connect(data_dir).execute(PAIRS)
    cols = [d[0] for d in cur.description]
    pairs = {(r[0], r[1]): dict(zip(cols, r, strict=True)) for r in cur.fetchall()}
    labels = {(r["nct_id"], r["pmid"]): r for r in csv.DictReader(labels_path.open())}
    unlabelled, unknown = sorted(pairs.keys() - labels.keys()), sorted(labels.keys() - pairs.keys())
    bad = sorted(k for k, r in labels.items() if r["label"] not in ("own", "cited", "unsure"))
    if unlabelled or unknown or bad:
        return (
            f"labels don't match the tables: {len(unlabelled)} pairs unlabelled {unlabelled[:5]}; "
            f"{len(unknown)} labels for pairs not in the tables {unknown[:5]}; "
            f"{len(bad)} labels not own, cited or unsure {bad[:5]}"
        ), False

    rows = [p | {"label": labels[k]["label"], "why": labels[k]["why"]} for k, p in pairs.items()]
    judged = [r for r in rows if r["label"] != "unsure"]
    unsure = len(rows) - len(judged)
    confusion = [
        [label, *(sum(r["label"] == label and r["role"] == role for r in judged) for role in ROLES)]
        for label in ("own", "cited")
    ]
    scores = []
    for role in ("own", "cited"):
        said = [r for r in judged if r["role"] == role]
        truly = [r for r in judged if r["label"] == role]
        scores += [[role, "precision", *rate(said, agrees)], [role, "recall", *rate(truly, agrees)]]
    rules = sorted({r["role_rule"] for r in judged})
    by_rule = [[x, *rate([r for r in judged if r["role_rule"] == x], agrees)] for x in rules]
    tiers = [
        [t, *rate([r for r in judged if r["confidence"] == t], lambda r: r["label"] == "own")]
        for t in ("high", "medium", "low")
    ]
    misses = [
        [r["pmid"], r["nct_id"], r["label"], r["role"], r["role_rule"], r["role_where"], r["why"]]
        for r in judged
        if r["label"] != r["role"]
    ]
    text = f"""# Own trial or citation: {m["condition"]}

Ingest finished {m["finished_at"]}. {len(rows)} (paper, trial) pairs where the paper names the
trial in its title, abstract or PubMed registry field: {len(judged)} judged, {unsure} labelled
unsure. Labels: `{labels_path.name}`. Intervals are 95% Wilson intervals.

Rules against labels (rows: the label; columns: what the rules said):

{md_table(["label", *ROLES], confusion)}

{md_table(["role", "measure", "right", "of", "rate", "95% interval"], scores)}

By rule (right: the rule's role matches the label):

{md_table(["rule", "right", "of", "rate", "95% interval"], by_rule)}

By confidence tier after linking (own: the paper reports the trial):

{md_table(["tier", "own", "of", "rate", "95% interval"], tiers)}

Every disagreement:

{md_table(["pmid", "nct_id", "label", "rules said", "rule", "where", "label note"], misses)}
"""
    return text, True
