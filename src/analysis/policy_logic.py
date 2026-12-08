"""Deterministic policy reasoning used by the Policy Specialist agent.

Why deterministic? "Which circular wins?" must be right every time and must be
explainable to a human reviewer. An LLM is good at wording a ruling; it is a poor
judge of whether two clauses really conflict. So the facts below are computed by
code, and the LLM (when available) only phrases the result.

What is decided here
  1. CONFLICT      two clauses from DIFFERENT documents about the same topic that
                   state different numbers (75% vs 70%, Rs. 100 vs Rs. 150 ...).
  2. RESOLUTION    a conflict is RESOLVED only if the newer document explicitly says
                   it supersedes/replaces the older one. If the newer document only
                   says other provisions "continue to apply" (or says nothing), the
                   conflict is UNRESOLVED and goes to a human.
  3. EXCEPTIONAL   the question asks for a discretionary favour (condonation,
                   deferment, waiver...) and the rules route it through an authority.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations

from ..rag.ingest import Chunk, load_chunks

# ----------------------------------------------------------------- quantities
MONEY_RE = re.compile(r"Rs\.?\s*(\d[\d,]*(?:\.\d+)?)")
PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
DAYS_RE = re.compile(r"(\d+)\s+days?\b")

SUPERSEDE_RE = re.compile(
    r"\b(supersede[sd]?|replace[sd]?|in lieu of|in place of|overrid(?:e|es|den)|cancel(?:s|led)?)\b",
    re.I)
CONTINUE_RE = re.compile(
    r"\b(continue[s]? to apply|remain[s]? in (?:force|effect)|read (?:along |together )?with)\b",
    re.I)

DISCRETION_QUESTION_RE = re.compile(
    r"\b(can i|may i|could i|am i allowed|allow me|exception|waive|waiver|defer\w*|"
    r"condon\w*|appeal|extension|special permission|permission)\b", re.I)
DISCRETION_RULE_RE = re.compile(
    r"\b(approval|approve[sd]?|permission|recommendation|may apply)\b", re.I)

_STOP = {"that", "this", "with", "from", "shall", "must", "will", "have", "each", "than",
         "which", "their", "such", "also", "into", "other", "only", "after", "before",
         "student", "students", "college", "required", "course", "courses"}


def quantities(text: str) -> dict[str, set[float]]:
    """Numbers in a clause, keyed by WHAT they measure.

    Two clauses only conflict if their numbers measure the same thing. A percentage is
    labelled by its subject, because "75% attendance" and "40% of CIE marks" are both
    percentages but can never contradict each other (found while calibrating: without
    this, the attendance rule and the internal-marks rule looked like a conflict).
    """
    def nums(rx):
        return {float(m.replace(",", "")) for m in rx.findall(text)}
    low = text.lower()
    if "attendance" in low:
        pct_label = "attendance %"
    elif re.search(r"\b(marks|cie|aggregate)\b", low):
        pct_label = "marks %"
    else:
        pct_label = "%"
    out = {pct_label: nums(PCT_RE), "Rs": nums(MONEY_RE), "days": nums(DAYS_RE)}
    return {k: v for k, v in out.items() if v}


def content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in _STOP}


def parse_date(s: str) -> datetime | None:
    for fmt in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt)
        except (ValueError, TypeError):
            pass
    return None


# ------------------------------------------------------------- knowledge base
class KnowledgeBase:
    """Whole-document view of the policy corpus. The specialist owns its own copy,
    because deciding whether a circular 'supersedes' something needs the full text of
    that circular, not just the one clause that happened to be retrieved."""

    def __init__(self, chunks: list[Chunk] | None = None):
        self.chunks = chunks if chunks is not None else load_chunks()
        self._doc_text: dict[str, str] = {}
        for c in self.chunks:
            self._doc_text[c.doc] = self._doc_text.get(c.doc, "") + " " + c.text
        self._words = [set(re.findall(r"[a-z]+", (c.text + " " + c.doc_title).lower()))
                       for c in self.chunks]

    def doc_text(self, doc: str) -> str:
        return self._doc_text.get(doc, "")

    def df(self, term: str) -> int:
        """In how many clauses does a word (prefix-matched) occur?"""
        stem = term.lower()[:5]
        return sum(any(w.startswith(stem) for w in ws) for ws in self._words)


# ------------------------------------------------------------------ conflicts
@dataclass
class Conflict:
    a: dict               # passage dicts (see Passage.to_dict)
    b: dict
    unit: str
    shared_terms: list[str]

    def to_dict(self, resolution: dict) -> dict:
        return {"a": self.a["citation"], "b": self.b["citation"], "unit": self.unit,
                "values_a": sorted(quantities(self.a["text"])[self.unit]),
                "values_b": sorted(quantities(self.b["text"])[self.unit]),
                "shared_terms": self.shared_terms, **resolution}


def detect_conflicts(passages: list[dict], min_shared: int = 3) -> list[Conflict]:
    """Pairs from different documents that talk about the same thing but state
    different numbers for the same unit."""
    found: list[Conflict] = []
    for p, q in combinations(passages, 2):
        if p["doc"] == q["doc"]:
            continue
        qp, qq = quantities(p["text"]), quantities(q["text"])
        shared = sorted(content_words(p["text"]) & content_words(q["text"]))
        if len(shared) < min_shared:
            continue
        for unit in qp.keys() & qq.keys():
            if qp[unit] != qq[unit]:
                found.append(Conflict(p, q, unit, shared))
                break
    return found


def resolve(conflict: Conflict, kb: KnowledgeBase) -> dict:
    """Decide which side prevails, or say why it cannot be decided."""
    a, b = conflict.a, conflict.b
    da, db = parse_date(a["issued"]), parse_date(b["issued"])
    if not da or not db or da == db:
        return {"status": "unresolved", "prevailing": None, "superseded": None,
                "explanation": "The documents have the same or unknown issue dates, so "
                               "neither can be treated as the newer rule."}
    older, newer = (a, b) if da < db else (b, a)
    newer_text = kb.doc_text(newer["doc"])
    older_title = older["doc_title"].split(",")[0]

    refers_to_older = older["ref"] in newer_text or older_title.lower() in newer_text.lower()
    if SUPERSEDE_RE.search(newer_text) and refers_to_older:
        return {"status": "resolved", "prevailing": newer["citation"],
                "superseded": older["citation"],
                "explanation": f"{newer['doc']} (issued {newer['issued']}) explicitly states "
                               f"that it supersedes the earlier rule in {older['doc']} "
                               f"(issued {older['issued']}), so the newer rule applies."}
    if CONTINUE_RE.search(newer_text):
        return {"status": "unresolved", "prevailing": None, "superseded": None,
                "explanation": f"{newer['doc']} (issued {newer['issued']}) changes the figure "
                               f"but says other provisions of the existing rules continue to "
                               f"apply. It never states that it replaces {older['doc']} "
                               f"(issued {older['issued']}), so it is unclear which applies."}
    return {"status": "unresolved", "prevailing": None, "superseded": None,
            "explanation": f"{newer['doc']} is newer ({newer['issued']}) than {older['doc']} "
                           f"({older['issued']}) but does not say it replaces it."}


# ---------------------------------------------------------------- exceptional
def detect_exceptional(question: str, passages: list[dict]) -> tuple[bool, str]:
    """A discretionary request: the student asks for a favour AND the retrieved rules
    route it through an approving authority."""
    if not DISCRETION_QUESTION_RE.search(question):
        return False, ""
    for p in passages[:5]:
        m = DISCRETION_RULE_RE.search(p["text"])
        if m:
            return True, (f"The request depends on discretionary approval "
                          f"({p['citation']}: '{m.group(0)}').")
    return False, ""


# ------------------------------------------------------------------- findings
def build_findings(question: str, passages: list[dict], kb: KnowledgeBase) -> dict:
    conflicts = [c.to_dict(resolve(c, kb)) for c in detect_conflicts(passages)]
    superseded = sorted({c["superseded"] for c in conflicts if c["status"] == "resolved"})
    unresolved = [c for c in conflicts if c["status"] == "unresolved"]
    exceptional, why = detect_exceptional(question, passages)

    reasons = []
    for c in unresolved:
        reasons.append(f"Unresolved conflict between {c['a']} and {c['b']}: {c['explanation']}")
    if exceptional:
        reasons.append(f"Exceptional case: {why}")

    return {"conflicts": conflicts, "superseded": superseded,
            "exceptional": exceptional, "exceptional_reason": why,
            "escalation_reasons": reasons, "needs_human": bool(reasons)}
