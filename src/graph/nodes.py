"""Workflow nodes and routing functions - plain Python, independent of LangGraph.

Each node takes the state and returns a PARTIAL update. Dependencies (retriever, A2A client,
crew, human-approval callable) are injected, which is what lets the same node code run
inside LangGraph in production and inside a simple loop in the tests.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..a2a_specialist.client import A2AError
from ..analysis.policy_logic import KnowledgeBase
from ..analysis.review_logic import CITATION_RE, review_draft

NOT_FOUND_TEXT = ("I could not find this in the college documents I have access to, so I cannot "
                  "answer it reliably. I have passed your question to the college staff, who "
                  "will get back to you.")
SPECIALIST_DOWN_TEXT = ("I could not complete the automated policy check for your question, so I "
                        "have passed it to the college staff, who will get back to you.")
VALID_DECISIONS = {"approve", "edit", "reject"}


@dataclass
class Deps:
    retriever: object              # .retrieve(question, top_k) -> RetrievalResult
    a2a: object                    # .ask(question, passages) -> specialist dict
    crew: object                   # .run(question, passages, specialist, feedback) -> dict
    kb: KnowledgeBase
    ask_human: Callable[[dict], dict]   # LangGraph: interrupt(); tests: scripted/pausing
    max_revisions: int = 2


def make_nodes(d: Deps) -> dict[str, Callable[[dict], dict]]:

    def retrieve(state):
        r = d.retriever.retrieve(state["question"], top_k=5)
        reasons = [f"Missing evidence: {r.reason}"] if r.weak else []
        top = r.passages[0].citation if r.passages else "none"
        return {"passages": [p.to_dict() for p in r.passages], "retrieval_weak": r.weak,
                "retrieval_reason": r.reason, "escalation_reasons": reasons, "drafts": 0,
                "trace": [f"retrieve: {len(r.passages)} passages, top={top}, "
                          f"{'WEAK evidence' if r.weak else 'evidence ok'}"]}

    def no_evidence(state):
        return {"draft": NOT_FOUND_TEXT,
                "review": {"passed": False, "fixable": False, "issues": [], "feedback": ""},
                "specialist": {"conflicts": [], "superseded": [], "needs_human": True,
                               "escalation_reasons": [], "ruling": ""},
                "trace": ["no_evidence: holding reply prepared, specialist and drafting skipped"]}

    def specialist(state):
        try:
            sp = d.a2a.ask(state["question"], state["passages"])
        except A2AError as e:
            return {"specialist_error": str(e), "draft": SPECIALIST_DOWN_TEXT,
                    "escalation_reasons": state["escalation_reasons"] + [f"Policy Specialist unavailable: {e}"],
                    "trace": [f"specialist(A2A): FAILED - {e}"]}
        states = [c["status"] for c in sp["conflicts"]] or ["none"]
        return {"specialist": sp,
                "trace": [f"specialist(A2A): conflicts={states}, exceptional={sp['exceptional']}, "
                          f"needs_human={sp['needs_human']}, mode={sp['mode']}"]}

    def draft(state):
        out = d.crew.run(state["question"], state["passages"], state["specialist"],
                         state.get("feedback", ""))
        n = state.get("drafts", 0) + 1
        return {"draft": out["draft"], "crew_verdict": out["crew_verdict"], "drafts": n,
                "trace": [f"draft #{n} ({d.crew.name} crew)"]}

    def review(state):
        v = review_draft(state["draft"], state["question"], state["passages"],
                         state["specialist"], d.kb, state.get("retrieval_weak", False))
        cv = state.get("crew_verdict")
        if cv and cv.get("approved") is False:
            v["issues"].append({"code": "llm_reviewer", "fixable": True,
                                "detail": "Reviewer agent rejected: " + "; ".join(map(str, cv.get("issues", [])))})
            v["passed"] = False
        v["feedback"] = "\n".join(f"- [{i['code']}] {i['detail']}" for i in v["issues"])
        codes = [i["code"] for i in v["issues"]] or ["none"]
        return {"review": v, "feedback": v["feedback"],
                "trace": [f"review: {'PASS' if v['passed'] else 'FAIL'} issues={codes} "
                          f"fixable={v['fixable']}"]}

    def prepare_escalation(state):
        sp = state.get("specialist", {})
        reasons = list(state.get("escalation_reasons", []))
        reasons += sp.get("escalation_reasons", [])
        reasons += [f"Reviewer: {i['detail']}" for i in state.get("review", {}).get("issues", [])]
        reasons = list(dict.fromkeys(reasons)) or ["Flagged for staff review."]
        pending = {"ticket_id": state["ticket_id"], "question": state["question"],
                   "draft": state["draft"], "reasons": reasons,
                   "conflicts": sp.get("conflicts", []),
                   "evidence": [{"citation": p["citation"], "issued": p["issued"], "text": p["text"]}
                                for p in state.get("passages", [])],
                   "review_issues": state.get("review", {}).get("issues", [])}
        return {"escalation_reasons": reasons, "pending_review": pending,
                "trace": [f"escalate: {len(reasons)} reason(s) -> waiting for staff decision"]}

    def human_review(state):
        decision = d.ask_human(state["pending_review"])   # LangGraph: pauses here (interrupt)
        if not isinstance(decision, dict) or decision.get("decision") not in VALID_DECISIONS:
            raise ValueError(f"Invalid staff decision: {decision!r}")
        return {"human": decision,
                "trace": [f"human_review: {decision['decision']} by {decision.get('reviewer', 'staff')}"]}

    def finalize(state):
        h = state.get("human")
        if not h:
            status, answer, by = "auto_approved", state["draft"], "auto (all automated checks passed)"
        elif h["decision"] == "approve":
            status, answer, by = "approved", state["draft"], h.get("reviewer", "staff")
        elif h["decision"] == "edit":
            status, answer, by = "approved_edited", (h.get("answer") or "").strip(), h.get("reviewer", "staff")
            if not answer:
                raise ValueError("An edited approval needs a non-empty answer.")
        else:
            status, answer, by = "rejected", "", h.get("reviewer", "staff")
        return {"status": status, "final_answer": answer, "approved_by": by,
                "trace": [f"finalize: {status}"]}

    return {"retrieve": retrieve, "no_evidence": no_evidence, "specialist": specialist,
            "draft": draft, "review": review, "prepare_escalation": prepare_escalation,
            "human_review": human_review, "finalize": finalize}


def make_routes(max_revisions: int) -> dict[str, Callable[[dict], str]]:

    def after_retrieve(state):
        return "no_evidence" if state["retrieval_weak"] else "specialist"

    def after_specialist(state):
        return "prepare_escalation" if state.get("specialist_error") else "draft"

    def after_review(state):
        v, sp = state["review"], state["specialist"]
        if v["passed"]:
            return "prepare_escalation" if sp["needs_human"] else "finalize"
        if v["fixable"] and state["drafts"] <= max_revisions:
            return "draft"                      # revision loop
        return "prepare_escalation"             # cannot be fixed by redrafting

    return {"after_retrieve": after_retrieve, "after_specialist": after_specialist,
            "after_review": after_review}


def citations_in(text: str) -> list[str]:
    return list(dict.fromkeys(CITATION_RE.findall(text or "")))
