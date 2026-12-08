"""Shared test helpers."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.rag.ingest import INDEX_PATH, build_index  # noqa: E402

if not INDEX_PATH.exists():
    build_index()

from src.analysis.policy_logic import KnowledgeBase  # noqa: E402
from src.rag.retriever import Retriever  # noqa: E402

RETRIEVER = Retriever.from_index()
KB = KnowledgeBase()


def passages_for(question: str, top_k: int = 5):
    r = RETRIEVER.retrieve(question, top_k=top_k)
    return r, [p.to_dict() for p in r.passages]


def run_tests(namespace: dict) -> None:
    tests = [(n, f) for n, f in sorted(namespace.items()) if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {name}  {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
