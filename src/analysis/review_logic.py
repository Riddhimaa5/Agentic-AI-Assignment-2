"""Deterministic checks used by the Response Reviewer agent.

The LLM reviewer (CrewAI) judges tone and completeness; THIS module is the hard gate.
It cannot be talked out of a verdict, which is what makes "every claim is grounded"
a property of the system instead of a hope.

Checks (each issue says whether redrafting can fix it):
  no_citation               answer cites nothing                              fixable
  invalid_citation          cites a source that was never retrieved           fixable
  uncited_number            text with numbers is not followed by a citation   fixable
  ungrounded_number         a number is not in the passage that cites it      fixable

A citation covers all the text since the previous citation (a clause often has two
sentences and the tag follows the last one). Every number in that stretch must appear in
the cited passage's text, issue date or reference.
  conflict_not_disclosed    unresolved conflict, but draft cites only one side fixable
  cites_superseded          relies on a rule that a newer notice replaced     fixable
  missing_specific          question asks for an amount that no document
                            states for the thing asked about                  NOT fixable
                            -> redrafting cannot invent evidence; escalate.
"""
from __future__ import annotations

import re

from .policy_logic import KnowledgeBase

CITATION_RE = re.compile(r"\[[^\[\]]+?\.pdf, pp?\.\d+(?:-\d+)?, §[\d.]+\]")
NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")

# Does the question ask for an amount ("how much", "what is the ... fee")?
AMOUNT_QUESTION_RE = re.compile(
    r"\bhow much\b|\bwhat(?:'s| is| are)\b[^?]{0,40}?\b(?:fees?|fines?|charges?|cost|penalty|amount)\b"
    r"|\b(?:cost|price)\b", re.I)
_GENERIC = {"what", "much", "many", "fee", "fees", "fine", "fines", "charge", "charges", "cost",
            "amount", "penalty", "price", "per", "the", "for", "are", "how", "does", "when"}


def _issue(code: str, detail: str, fixable: bool = True) -> dict:
    return {"code": code, "detail": detail, "fixable": fixable}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUMBER_RE.findall(CITATION_RE.sub(" ", text))}


def _segments(draft: str) -> tuple[list[tuple[str, list[str]]], str]:
    """Split a draft into (text, citation-cluster) pairs plus any trailing uncited text."""
    matches = list(CITATION_RE.finditer(draft))
    segments, pos, i = [], 0, 0
    while i < len(matches):
        text = draft[pos:matches[i].start()]
        tags, end, j = [matches[i].group(0)], matches[i].end(), i + 1
        while j < len(matches) and not draft[end:matches[j].start()].strip():
            tags.append(matches[j].group(0))
            end, j = matches[j].end(), j + 1
        segments.append((text, tags))
        pos, i = end, j
    return segments, draft[pos:]


def unanswered_specifics(question: str, passages: list[dict], kb: KnowledgeBase) -> list[str]:
    """Specific words in the question (those that occur in only 1-2 clauses of the whole
    corpus, e.g. 'supplementary') that no amount-stating passage mentions.

    Example: "What is the fee for a supplementary exam?" -> 'supplementary' occurs only in
    Examination Rules 4.4, which states no fee. The only Rs. figure nearby (4.2) is for
    revaluation. Keyword retrieval cannot see that; this check can.
    """
    if not AMOUNT_QUESTION_RE.search(question):
        return []
    terms = [t for t in re.findall(r"[a-z]{4,}", question.lower()) if t not in _GENERIC]
    specific = [t for t in dict.fromkeys(terms) if 1 <= kb.df(t) <= 2]
    money_texts = [p["text"].lower() for p in passages if "rs." in p["text"].lower()]
    missing = []
    for t in specific:
        stem = t[:5]
        if not any(stem in mt for mt in money_texts):
            missing.append(t)
    return missing


def review_draft(draft: str, question: str, passages: list[dict], specialist: dict,
                 kb: KnowledgeBase, retrieval_weak: bool = False) -> dict:
    issues: list[dict] = []
    by_cit = {p["citation"]: p for p in passages}
    cited = CITATION_RE.findall(draft)

    if retrieval_weak:
        # An honest "not covered" notice needs no citation; it must not contain figures.
        if NUMBER_RE.findall(CITATION_RE.sub(" ", draft)):
            issues.append(_issue("ungrounded_number", "Not-found notice contains figures."))
        return _verdict(issues)

    if not cited:
        issues.append(_issue("no_citation", "The answer cites no source."))

    for tag in dict.fromkeys(cited):
        if tag not in by_cit:
            issues.append(_issue("invalid_citation", f"{tag} was not among the retrieved passages."))

    # citation-scoped grounding of numbers
    segments, tail = _segments(draft)
    for text, tags in segments:
        nums = _numbers(text)
        if not nums:
            continue
        allowed: set[str] = set()
        for t in tags:
            p = by_cit.get(t)
            if p:
                allowed |= _numbers(p["text"]) | _numbers(p["issued"]) | _numbers(p["ref"])
        stray = sorted(nums - allowed)
        if stray:
            issues.append(_issue("ungrounded_number",
                                 f"Figure(s) {', '.join(stray)} do not appear in the passage(s) "
                                 f"cited for: '{text.strip()[:80]}'"))
    if _numbers(tail):
        issues.append(_issue("uncited_number",
                             f"Text with figures is not followed by a citation: '{tail.strip()[:80]}'"))

    for c in specialist.get("conflicts", []):
        if c["status"] == "unresolved" and not (c["a"] in draft and c["b"] in draft):
            issues.append(_issue("conflict_not_disclosed",
                                 f"Sources {c['a']} and {c['b']} conflict and the conflict is "
                                 f"unresolved, but the draft does not cite both."))

    for sup in specialist.get("superseded", []):
        if sup in draft and not re.search(r"supersed|replac|earlier|older|previous", draft, re.I):
            issues.append(_issue("cites_superseded",
                                 f"{sup} was replaced by a newer notice; say so or cite only the newer rule."))

    missing = unanswered_specifics(question, passages, kb)
    if missing:
        issues.append(_issue("missing_specific",
                             "No document states an amount for: " + ", ".join(missing) + ".",
                             fixable=False))
    return _verdict(issues)


def _verdict(issues: list[dict]) -> dict:
    return {"passed": not issues,
            "fixable": all(i["fixable"] for i in issues),
            "issues": issues,
            "feedback": "\n".join(f"- [{i['code']}] {i['detail']}" for i in issues)}
