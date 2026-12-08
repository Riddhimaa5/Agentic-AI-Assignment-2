"""Tests for the RAG layer (ingestion + retrieval).

Run either way:
    python tests/test_rag.py        # no extra dependencies
    pytest tests/test_rag.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.rag.ingest import DOCS_DIR, INDEX_PATH, build_index, parse_pdf  # noqa: E402
from src.rag.retriever import Retriever  # noqa: E402

if not INDEX_PATH.exists():
    build_index()
RETRIEVER = Retriever.from_index()


def _top_ids(question: str, k: int = 3) -> list[str]:
    return [p.chunk.id for p in RETRIEVER.retrieve(question).passages[:k]]


# ---------- ingestion ----------
def test_clause_counts_and_pages():
    chunks = parse_pdf(DOCS_DIR / "Attendance_Regulations_2022.pdf")
    assert len(chunks) == 9
    by_clause = {c.clause: c for c in chunks}
    assert by_clause["1.1"].page_start == 1
    assert by_clause["2.1"].page_start == 2          # page break before Section 2
    assert by_clause["1.1"].issued == "01 Aug 2022"
    assert by_clause["1.1"].citation == "[Attendance_Regulations_2022.pdf, p.1, §1.1]"


# ---------- retrieval: clean answers ----------
def test_library_fine():
    assert _top_ids("What is the library fine per day?")[0] == "Library_Rules_2024.pdf::2.2"


def test_revaluation_fee():
    assert _top_ids("How much is the revaluation fee?")[0] == "Examination_Rules_2024.pdf::4.2"


def test_late_fee_old_and_new_rule_both_retrieved():
    ids = _top_ids("What is the late fee for paying tuition after the due date?")
    assert "Fee_Policy_2024.pdf::2.1" in ids                 # Rs. 100/day
    assert "Notice_Late_Fee_Revision_2024.pdf::1.2" in ids   # Rs. 150/day


# ---------- retrieval: conflicting circulars must BOTH surface ----------
def test_conflicting_attendance_rules_both_retrieved():
    ids = _top_ids("What is the minimum attendance required for exams?")
    assert "Attendance_Regulations_2022.pdf::1.1" in ids   # says 75%
    assert "Circular_ATT_2024_12.pdf::1.1" in ids          # says 70%


# ---------- retrieval: exceptional cases ----------
def test_medical_condonation():
    ids = _top_ids("I have a medical certificate, can I get condonation?")
    assert ids[0] == "Attendance_Regulations_2022.pdf::2.2"
    assert "Circular_ATT_2024_12.pdf::1.2" in ids


def test_scholarship_deferment():
    ids = _top_ids("Can I defer my fees because my scholarship is delayed?")
    assert ids[0] == "Fee_Policy_2024.pdf::4.1"
    assert "Fee_Policy_2024.pdf::4.2" in ids               # 60-day principal approval


# ---------- missing evidence ----------
def test_uncovered_topic_is_flagged_weak():
    r = RETRIEVER.retrieve("What are the hostel mess charges?")
    assert r.weak
    assert "hostel" in r.unknown_terms


def test_covered_questions_are_not_flagged_weak():
    for q in ["What is the library fine per day?",
              "What is the minimum attendance required for exams?",
              "How much is the revaluation fee?",
              "Can I defer my fees because my scholarship is delayed?"]:
        assert not RETRIEVER.retrieve(q).weak, q


def test_partial_gap_retrieves_related_clause_but_no_fee():
    """Supplementary exams are mentioned (4.4) but NO document states their fee.
    Retrieval cannot know that; the Response Reviewer agent must catch it (next step)."""
    r = RETRIEVER.retrieve("What is the fee for a supplementary exam?")
    assert r.passages[0].chunk.id == "Examination_Rules_2024.pdf::4.4"
    assert "Rs." not in r.passages[0].chunk.text


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {name}  {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
