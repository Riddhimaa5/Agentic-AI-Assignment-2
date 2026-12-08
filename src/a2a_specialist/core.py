"""The Policy Specialist's brain (Agent #3, reached over A2A).

Pipeline
  1. build_findings()   deterministic: conflicts, which side prevails, exceptional case
  2. compose_ruling()   deterministic wording of the ruling, always correct and cited
  3. (optional) LLM     nicer wording - but ONLY accepted if it passes the same hard gate
                        (review_logic.review_draft). Otherwise the deterministic ruling is used.

So the LLM can improve style but can never introduce an invented figure or fake citation.
"""
from __future__ import annotations

from ..analysis.policy_logic import KnowledgeBase, build_findings
from ..analysis.review_logic import CITATION_RE, review_draft
from ..llm import LLMClient, LLMError

SYSTEM = (
    "You are the Policy Specialist of a college helpdesk. Answer ONLY from the passages "
    "provided. Copy citation tags such as [File.pdf, p.1, §1.1] exactly, right after the "
    "sentence they support. Never state a number that is not in a cited passage. "
    "If findings list an UNRESOLVED conflict, present both rules with their citations and "
    "say staff must confirm which applies. If a rule is SUPERSEDED, apply the newer rule "
    "and say the older one was replaced (cite both). If the passages do not state what was "
    "asked, say so plainly. Maximum 110 words. Plain text, no markdown."
)


def _by_citation(passages: list[dict]) -> dict[str, dict]:
    return {p["citation"]: p for p in passages}


def compose_ruling(passages: list[dict], findings: dict) -> str:
    """Deterministic, fully-cited ruling. Written so that every sentence that contains a
    figure also carries its citation (the reviewer checks exactly this)."""
    by = _by_citation(passages)
    out: list[str] = []
    unresolved = [c for c in findings["conflicts"] if c["status"] == "unresolved"]
    resolved = [c for c in findings["conflicts"] if c["status"] == "resolved"]

    if unresolved:
        out.append("The college documents give conflicting rules on this point.")
        seen: set[str] = set()
        for c in unresolved:
            for cit in (c["a"], c["b"]):
                if cit in seen:
                    continue
                seen.add(cit)
                p = by[cit]
                out.append(f"{p['ref']} (issued {p['issued']}) states: {p['text']} {p['citation']}")
        out.append("The newer document does not state that it replaces the older one, so the "
                   "documents alone cannot settle which rule applies.")
    elif resolved:
        c = resolved[0]
        new, old = by[c["prevailing"]], by[c["superseded"]]
        out.append(f"The newer rule applies: {new['ref']} (issued {new['issued']}) states: "
                   f"{new['text']} {new['citation']}")
        out.append(f"This replaces the earlier rule {old['citation']}.")
    else:
        usable = [p for p in passages if p["citation"] not in findings["superseded"]]
        top = usable[0] if usable else passages[0]
        out.append(f"{top['text']} {top['citation']}")

    if findings["exceptional"]:
        out.append("This is a request that depends on discretionary approval, so staff will "
                   "confirm the outcome.")
    return " ".join(out)


def analyze(question: str, passages: list[dict], kb: KnowledgeBase,
            llm: LLMClient | None = None) -> dict:
    findings = build_findings(question, passages, kb)
    ruling = compose_ruling(passages, findings)
    mode = "rules-only"

    if llm is not None:
        prompt = (f"Question: {question}\n\nPassages:\n" +
                  "\n".join(f"{p['citation']} (issued {p['issued']}, {p['ref']}): {p['text']}"
                            for p in passages) +
                  "\n\nFindings (computed by code, treat as facts):\n"
                  f"- conflicts: {[(c['a'], c['b'], c['status']) for c in findings['conflicts']]}\n"
                  f"- superseded rules: {findings['superseded']}\n"
                  f"- exceptional/discretionary request: {findings['exceptional']}\n")
        try:
            candidate = llm.generate(SYSTEM, prompt).strip()
            gate = review_draft(candidate, question, passages, findings, kb)
            # specialist-level gate ignores 'missing_specific' (that is the reviewer agent's job)
            hard = [i for i in gate["issues"] if i["code"] != "missing_specific"]
            if candidate and not hard:
                ruling, mode = candidate, "llm-gated"
        except LLMError:
            pass  # fall back to the deterministic ruling

    if findings["needs_human"]:
        confidence = "low"
    else:
        confidence = "high" if passages and passages[0]["score"] >= 0.3 else "medium"

    cited = list(dict.fromkeys(CITATION_RE.findall(ruling)))
    return {
        "question": question,
        "ruling": ruling,
        "cited": cited,
        "conflicts": findings["conflicts"],
        "superseded": findings["superseded"],
        "exceptional": findings["exceptional"],
        "exceptional_reason": findings["exceptional_reason"],
        "needs_human": findings["needs_human"],
        "escalation_reasons": findings["escalation_reasons"],
        "confidence": confidence,
        "mode": mode,
    }
