"""Checklist for LIVE mode (real LLM + CrewAI + LangGraph + n8n). Run this first on your machine.

    python scripts/check_live_setup.py            # configuration checklist
    python scripts/check_live_setup.py --smoke    # also push one real question through the
                                                  # real LangGraph + CrewAI stack

The offline test-suite cannot exercise CrewAI, LangGraph or a real LLM, so --smoke is your
proof that those parts work in your environment.
"""
import argparse
import importlib
import os
import sys
import tempfile
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.config import get_settings  # noqa: E402

failures = 0


def check(label, ok, hint=""):
    global failures
    failures += 0 if ok else 1
    print(f"[{'OK' if ok else '!!'}] {label}" + ("" if ok else f"\n      -> {hint}"))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    print(f"Mode: {s.mode} | provider: {s.llm_provider} | model: {s.llm_model}\n")
    check("HELPDESK_MODE is 'live'", not s.offline, "set HELPDESK_MODE=live in .env")
    for pkg in ("crewai", "langgraph", "flask", "gradio", "requests"):
        try:
            importlib.import_module(pkg)
            check(f"python package: {pkg}", True)
        except ImportError:
            check(f"python package: {pkg}", False, f"pip install {pkg}")

    if s.llm_provider == "gemini":
        check("GEMINI_API_KEY set", bool(s.gemini_api_key), "create a key at aistudio.google.com")
    if s.llm_provider in ("gemini", "ollama"):
        from src.llm import LLMError, llm_from_settings
        try:
            reply = llm_from_settings(s).generate("Answer with one word.", "Say OK.")
            check("LLM responds", bool(reply.strip()))
        except LLMError as e:
            check("LLM responds", False, f"{e}  (check LLM_MODEL against the provider's current model list)")

    try:
        card = requests.get(f"{s.a2a_url}/.well-known/agent-card.json", timeout=5).json()
        check(f"A2A specialist reachable ({card['name']})", True)
    except Exception as e:  # noqa: BLE001
        check("A2A specialist reachable", False, f"start it: python -m src.a2a_specialist.server  ({e})")

    check("N8N_RESULT_WEBHOOK set", bool(s.n8n_result_webhook), "set it to the production URL of the Result workflow")
    check("IMAP_USER / IMAP_PASSWORD set (email verification)",
          bool(os.getenv("IMAP_USER") and os.getenv("IMAP_PASSWORD")), "use the test inbox + app password")

    if args.smoke:
        print("\n--- smoke test: real LangGraph + CrewAI, temp database ---")
        os.environ["HELPDESK_DB"] = str(Path(tempfile.mkdtemp()) / "smoke.db")
        from src.api import build_service
        svc = build_service()
        t = svc.submit("What is the library fine per day?")
        print("status:", t["status"], "\nanswer:", t["answer"], "\ntrace:")
        print("\n".join("  " + x for x in t["trace"]))
        check("smoke ticket finished or paused cleanly", t["status"] in {"auto_approved", "pending_approval"})
        t2 = svc.submit("What is the minimum attendance required for exams?")
        check("conflict question pauses for staff (LangGraph interrupt works)", t2["status"] == "pending_approval")
        if t2["status"] == "pending_approval":
            d = svc.decide(t2["ticket_id"], "approve", "smoke-test", "resume check")
            check("staff decision resumes the paused run", d["status"] == "approved")
    print(f"\n{'ALL CHECKS PASSED' if not failures else str(failures) + ' CHECK(S) FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
