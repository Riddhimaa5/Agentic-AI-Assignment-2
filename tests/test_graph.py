"""Workflow tests: every route through the graph, using the real node code.

The OfflineRunner executes the same nodes and the same topology that LangGraph executes.
(LangGraph itself is exercised only when you run the live stack - see README.)
"""
from helpers import KB, RETRIEVER, run_tests

from src.a2a_specialist.client import A2AError
from src.a2a_specialist.core import analyze
from src.agents.crew import OfflineCrew
from src.graph.nodes import NOT_FOUND_TEXT, Deps
from src.graph.runners import OfflineRunner


class InProcessA2A:
    """Stands in for the network hop (the real hop is tested in test_a2a.py)."""
    def __init__(self):
        self.calls = 0

    def ask(self, question, passages):
        self.calls += 1
        return analyze(question, passages, KB)


class DownA2A:
    def ask(self, question, passages):
        raise A2AError("Policy Specialist unreachable")


class SloppyCrew:
    """First draft invents a number; after reviewer feedback it behaves."""
    name = "sloppy"

    def run(self, question, passages, specialist, feedback=""):
        if not feedback:
            return {"draft": f"The revaluation fee is Rs. 999 per paper. {passages[0]['citation']}",
                    "crew_verdict": None}
        return {"draft": specialist["ruling"], "crew_verdict": None}


class StubbornCrew:
    name = "stubborn"

    def run(self, question, passages, specialist, feedback=""):
        return {"draft": "The fee is Rs. 999.", "crew_verdict": None}


def runner(a2a=None, crew=None, max_revisions=2):
    deps = Deps(RETRIEVER, a2a or InProcessA2A(), crew or OfflineCrew(), KB,
                ask_human=lambda p: None, max_revisions=max_revisions)
    return OfflineRunner(deps)


def start(r, q, tid="T1"):
    return r.start(tid, {"ticket_id": tid, "question": q, "trace": []})


# ---------------------------------------------------------------- happy path
def test_clean_question_is_auto_approved_without_a_human():
    res = start(runner(), "What is the library fine per day?")
    assert res.status == "done" and res.state["status"] == "auto_approved"
    assert "Rs. 2 per day" in res.state["final_answer"]
    assert not any("escalate" in t for t in res.state["trace"])


def test_resolved_conflict_applies_newer_rule_automatically():
    res = start(runner(), "What is the late fee for paying tuition after the due date?")
    assert res.status == "done" and res.state["status"] == "auto_approved"
    assert "Rs. 150" in res.state["final_answer"] and "Rs. 100" not in res.state["final_answer"]


# ------------------------------------------------- unresolved conflict -> human
def test_unresolved_conflict_pauses_for_staff_then_approve():
    r = runner()
    res = start(r, "What is the minimum attendance required for exams?")
    assert res.status == "waiting"
    pending = res.state["pending_review"]
    assert any("Unresolved conflict" in x for x in pending["reasons"])
    assert pending["conflicts"][0]["status"] == "unresolved" and pending["evidence"]
    assert "status" not in res.state                          # nothing final before the decision
    done = r.resume("T1", {"decision": "approve", "reviewer": "Dr. Rao", "note": "ok"})
    assert done.status == "done" and done.state["status"] == "approved"
    assert done.state["approved_by"] == "Dr. Rao"
    assert "75%" in done.state["final_answer"] and "70%" in done.state["final_answer"]


def test_staff_rejection_closes_ticket_with_no_answer():
    r = runner()
    start(r, "What is the minimum attendance required for exams?")
    done = r.resume("T1", {"decision": "reject", "reviewer": "Dr. Rao", "note": "needs circular check"})
    assert done.state["status"] == "rejected" and done.state["final_answer"] == ""


def test_staff_can_edit_the_answer():
    r = runner()
    res = start(r, "Can I defer my fees because my scholarship is delayed?")
    assert res.status == "waiting"                            # exceptional case
    done = r.resume("T1", {"decision": "edit", "reviewer": "Accounts", "answer": "Deferred up to 60 days."})
    assert done.state["status"] == "approved_edited"
    assert done.state["final_answer"] == "Deferred up to 60 days."


def test_invalid_decision_is_rejected():
    r = runner()
    start(r, "What is the minimum attendance required for exams?")
    try:
        r.resume("T1", {"decision": "maybe"})
        assert False
    except ValueError:
        pass


# ------------------------------------------------------------ missing evidence
def test_uncovered_topic_skips_specialist_and_escalates():
    a2a = InProcessA2A()
    res = start(runner(a2a), "What are the hostel mess charges?")
    assert res.status == "waiting" and a2a.calls == 0
    assert res.state["draft"] == NOT_FOUND_TEXT
    assert any("Missing evidence" in x for x in res.state["pending_review"]["reasons"])


def test_partial_gap_is_caught_by_reviewer_and_escalated():
    res = start(runner(), "What is the fee for a supplementary exam?")
    assert res.status == "waiting"
    reasons = " ".join(res.state["pending_review"]["reasons"])
    assert "supplementary" in reasons
    assert res.state["drafts"] == 1                           # unfixable -> no pointless redraft loop


# ------------------------------------------------------------- revision loop
def test_reviewer_rejects_hallucination_and_agent_revises():
    res = start(runner(crew=SloppyCrew()), "How much is the revaluation fee?")
    assert res.status == "done" and res.state["status"] == "auto_approved"
    assert res.state["drafts"] == 2
    assert "Rs. 999" not in res.state["final_answer"] and "Rs. 800" in res.state["final_answer"]
    assert any("review: FAIL" in t for t in res.state["trace"])


def test_revision_budget_exhausted_escalates_to_staff():
    res = start(runner(crew=StubbornCrew(), max_revisions=2), "How much is the revaluation fee?")
    assert res.status == "waiting"
    assert res.state["drafts"] == 3                           # 1 draft + 2 redrafts, then stop
    assert any("Reviewer:" in x for x in res.state["pending_review"]["reasons"])


# --------------------------------------------------------------- fail-safe
def test_specialist_outage_never_auto_approves():
    res = start(runner(a2a=DownA2A()), "What is the library fine per day?")
    assert res.status == "waiting"
    assert any("Policy Specialist unavailable" in x for x in res.state["pending_review"]["reasons"])


if __name__ == "__main__":
    run_tests(globals())
