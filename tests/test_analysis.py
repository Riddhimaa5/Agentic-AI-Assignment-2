"""Tests for conflict detection, resolution, exceptional cases and the reviewer gate.

Run:  python tests/test_analysis.py     (or pytest)
"""
from helpers import KB, RETRIEVER, passages_for, run_tests

from src.a2a_specialist.core import analyze
from src.analysis.policy_logic import detect_conflicts, quantities, resolve
from src.analysis.review_logic import review_draft
from src.rag.retriever import Passage


def _ruling(q):
    r, ps = passages_for(q)
    sp = analyze(q, ps, KB)
    return r, ps, sp


# ------------------------------------------------------------- conflicts
def test_corpus_has_exactly_the_three_planted_conflicts():
    allp = [Passage(c, 1.0).to_dict() for c in KB.chunks]
    found = {(c.a["id"], c.b["id"]) for c in detect_conflicts(allp)}
    assert found == {
        ("Attendance_Regulations_2022.pdf::1.1", "Circular_ATT_2024_12.pdf::1.1"),
        ("Attendance_Regulations_2022.pdf::2.1", "Circular_ATT_2024_12.pdf::1.2"),
        ("Fee_Policy_2024.pdf::2.1", "Notice_Late_Fee_Revision_2024.pdf::1.2"),
    }


def test_attendance_percent_and_marks_percent_are_different_measures():
    # regression: 75% attendance vs 40% CIE marks must not count as a conflict
    assert set(quantities("minimum of 75% attendance")) == {"attendance %"}
    assert set(quantities("at least 40% of CIE marks")) == {"marks %"}


def test_unresolved_when_newer_circular_does_not_supersede():
    _, _, sp = _ruling("What is the minimum attendance required for exams?")
    assert sp["needs_human"]
    assert [c["status"] for c in sp["conflicts"]] == ["unresolved"]
    assert "continue to apply" in sp["conflicts"][0]["explanation"]
    assert "75%" in sp["ruling"] and "70%" in sp["ruling"]      # both rules shown, neither chosen


def test_resolved_when_newer_notice_explicitly_supersedes():
    _, _, sp = _ruling("What is the late fee for paying tuition after the due date?")
    c = sp["conflicts"][0]
    assert c["status"] == "resolved"
    assert c["prevailing"].startswith("[Notice_Late_Fee_Revision_2024.pdf")
    assert c["superseded"].startswith("[Fee_Policy_2024.pdf")
    assert not sp["needs_human"]                                # auto-resolved, no escalation
    assert "Rs. 150" in sp["ruling"] and "Rs. 100" not in sp["ruling"]


# ------------------------------------------------------------- exceptional
def test_exceptional_requests_are_flagged():
    _, _, sp = _ruling("Can I defer my fees because my scholarship is delayed?")
    assert sp["exceptional"] and sp["needs_human"]


def test_plain_questions_are_not_exceptional():
    for q in ["What is the library fine per day?", "How much is the revaluation fee?",
              "How many books can an undergraduate borrow?"]:
        _, _, sp = _ruling(q)
        assert not sp["exceptional"] and not sp["needs_human"], q


# ------------------------------------------------------------- reviewer gate
def test_reviewer_passes_correct_rulings():
    for q in ["What is the library fine per day?", "How much is the revaluation fee?",
              "How many books can an undergraduate borrow?",
              "What is the minimum attendance required for exams?",
              "What is the late fee for paying tuition after the due date?"]:
        r, ps, sp = _ruling(q)
        v = review_draft(sp["ruling"], q, ps, sp, KB)
        assert v["passed"], (q, v["issues"])


def test_reviewer_catches_hallucinated_number():
    q = "How much is the revaluation fee?"
    r, ps, sp = _ruling(q)
    v = review_draft(f"The revaluation fee is Rs. 900 per paper. {ps[0]['citation']}", q, ps, sp, KB)
    assert [i["code"] for i in v["issues"]] == ["ungrounded_number"] and v["fixable"]


def test_reviewer_catches_fake_and_missing_citations():
    q = "How much is the revaluation fee?"
    r, ps, sp = _ruling(q)
    codes = lambda d: {i["code"] for i in review_draft(d, q, ps, sp, KB)["issues"]}  # noqa: E731
    assert "invalid_citation" in codes("The fee is Rs. 800. [Made_Up.pdf, p.9, §9.9]")
    assert "no_citation" in codes("The fee is Rs. 800 per paper.")


def test_reviewer_catches_one_sided_answer_to_a_conflict():
    q = "What is the minimum attendance required for exams?"
    r, ps, sp = _ruling(q)
    only_old = f"You need 75% attendance. {ps[0]['citation']}"
    v = review_draft(only_old, q, ps, sp, KB)
    assert "conflict_not_disclosed" in {i["code"] for i in v["issues"]}


def test_reviewer_flags_missing_evidence_as_unfixable():
    """Supplementary exams are mentioned (4.4) but no document states a fee."""
    q = "What is the fee for a supplementary exam?"
    r, ps, sp = _ruling(q)
    v = review_draft(sp["ruling"], q, ps, sp, KB)
    assert not v["passed"] and not v["fixable"]
    assert v["issues"][0]["code"] == "missing_specific"
    assert "supplementary" in v["issues"][0]["detail"]


def test_missing_specific_does_not_fire_on_covered_questions():
    for q in ["What is the library fine per day?", "How much is the revaluation fee?",
              "What is the late fee for paying tuition after the due date?"]:
        r, ps, sp = _ruling(q)
        assert "missing_specific" not in {i["code"] for i in review_draft(sp["ruling"], q, ps, sp, KB)["issues"]}, q


if __name__ == "__main__":
    run_tests(globals())
