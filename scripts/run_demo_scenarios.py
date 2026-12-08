"""Runs the demo scenarios end to end and writes an evidence report.

    python scripts/run_demo_scenarios.py                       # uses your running stack / .env
    python scripts/run_demo_scenarios.py --spawn-specialist    # also starts the A2A specialist

Scenarios cover every behaviour the assignment asks you to demonstrate:
  clean answer, automatically resolved conflict, UNRESOLVED conflict -> staff APPROVE,
  exceptional request -> staff REJECT, missing evidence -> staff EDIT.

Live mode (HELPDESK_MODE=live, real LLM + n8n): the n8n workflow emails each finished
ticket. Afterwards run  scripts/verify_email.py <ticket_id>  for the ones listed at the end.
Offline mode produces a DRY RUN only: it checks the plumbing and is NOT valid evidence.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.api import build_service  # noqa: E402
from src.config import get_settings  # noqa: E402

SCENARIOS = [
    {"id": "S1", "title": "Clean question, fully automatic",
     "question": "What is the library fine per day?",
     "expect": "auto_approved", "staff": None},
    {"id": "S2", "title": "Conflict resolved automatically (newer notice explicitly supersedes)",
     "question": "What is the late fee for paying tuition after the due date?",
     "expect": "auto_approved", "staff": None},
    {"id": "S3", "title": "UNRESOLVED conflict between circulars -> staff APPROVES",
     "question": "What is the minimum attendance required for exams?",
     "expect": "approved",
     "staff": {"decision": "approve", "reviewer": "Dr. Rao (HoD)",
               "note": "Checked with the Controller: both rules shown to the student for now."}},
    {"id": "S4", "title": "Exceptional request with conflicting rules -> staff REJECTS the draft",
     "question": "I have a medical certificate and 68% attendance, can I get condonation?",
     "expect": "rejected",
     "staff": {"decision": "reject", "reviewer": "Dr. Rao (HoD)",
               "note": "Draft cannot be sent: the applicable threshold (65% vs 60%) must be confirmed first."}},
    {"id": "S5", "title": "Missing evidence (no document states a supplementary exam fee) -> staff EDITS",
     "question": "What is the fee for a supplementary exam?",
     "expect": "approved_edited",
     "staff": {"decision": "edit", "reviewer": "Exam Cell",
               "note": "Fee is not published in the documents.",
               "answer": "The college documents do not state a fee for supplementary examinations. "
                         "Please contact the Controller of Examinations' office for the current fee."}},
    {"id": "S6", "title": "Topic not covered by any document (hostel) -> holding reply approved by staff",
     "question": "What are the hostel mess charges?",
     "expect": "approved",
     "staff": {"decision": "approve", "reviewer": "Front Office", "note": "Hostel office will reply."}},
]


def wait_for(url: str, tries: int = 60) -> bool:
    for _ in range(tries):
        try:
            if requests.get(url, timeout=1).status_code == 200:
                return True
        except requests.RequestException:
            time.sleep(0.25)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--spawn-specialist", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    s.evidence_dir.mkdir(parents=True, exist_ok=True)

    proc = None
    if args.spawn_specialist:
        port = urlparse(s.a2a_url).port or 9001
        proc = subprocess.Popen([sys.executable, "-m", "src.a2a_specialist.server", "--port", str(port)],
                                cwd=ROOT, env=os.environ.copy(),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_for(f"{s.a2a_url}/health"):
            proc.terminate()
            sys.exit("specialist did not start")
    try:
        service = build_service()
        rows, ok = [], True
        for sc in SCENARIOS:
            t = service.submit(sc["question"])
            first_status = t["status"]
            if t["status"] == "pending_approval":
                assert sc["staff"], f"{sc['id']}: unexpected escalation"
                pending = t["pending"]
                st = sc["staff"]
                t = service.decide(t["ticket_id"], st["decision"], st["reviewer"], st["note"], st.get("answer", ""))
                t["_pending"] = pending
            passed = t["status"] == sc["expect"]
            ok &= passed
            rows.append((sc, first_status, t, passed))
            print(f"{'PASS' if passed else 'FAIL'}  {sc['id']}  {first_status:17s} -> {t['status']:16s} {t['ticket_id']}  {sc['question'][:50]}")
    finally:
        if proc:
            proc.terminate()

    mode = "LIVE" if not s.offline else "OFFLINE DRY RUN (rules-only, no LLM, no CrewAI) - NOT valid submission evidence"
    out = [f"# Demo scenario report\n", f"- Generated: {datetime.now().isoformat(timespec='seconds')}",
           f"- Mode: **{mode}**", f"- A2A specialist: {s.a2a_url}",
           f"- n8n result webhook: {s.n8n_result_webhook or '(not configured)'}\n",
           "| # | Scenario | Path | Final status | Ticket |", "|---|---|---|---|---|"]
    for sc, first, t, passed in rows:
        out.append(f"| {sc['id']} | {sc['title']} | {first} -> {t['status']} | "
                   f"{'PASS' if passed else 'FAIL'} ({t['status']}) | {t['ticket_id']} |")
    for sc, first, t, passed in rows:
        out += ["", f"## {sc['id']}: {sc['title']}", f"**Question:** {sc['question']}",
                f"**Ticket:** {t['ticket_id']}  |  **Final status:** {t['status']}  |  "
                f"**Approved by:** {t['approved_by'] or 'n/a'}"]
        if t.get("_pending"):
            p = t["_pending"]
            out += ["", "**Why it needed a human:**"] + [f"- {r}" for r in p["reasons"]]
            out += ["", "**Draft shown to staff:**", f"> {p['draft']}", "", "**Evidence retrieved:**"]
            out += [f"- {e['citation']} (issued {e['issued']}): {e['text']}" for e in p["evidence"]]
            out += ["", f"**Staff decision note:** {t['note']}"]
        out += ["", f"**Answer sent to student:** {t['answer'] or '(nothing - ticket rejected)'}"]
        out += ["", "**Workflow trace:**"] + [f"1. `{line}`" for line in t["trace"]]
        out += ["", "**Audit events:** " + " -> ".join(e["event"] for e in service.get(t["ticket_id"])["events"])]
    emailed = [t["ticket_id"] for _, _, t, _ in rows if t["status"] != "rejected"]
    out += ["", "## Email verification", "Run for each emailed ticket, then add a screenshot of the inbox:", "```"]
    out += [f"python scripts/verify_email.py {tid}" for tid in emailed] + ["```"]
    report = s.evidence_dir / "scenario_report.md"
    report.write_text("\n".join(out) + "\n", encoding="utf-8")
    (s.evidence_dir / "scenario_results.json").write_text(
        json.dumps([{"id": sc["id"], "path": f"{first}->{t['status']}", "ticket": t["ticket_id"], "pass": passed}
                    for sc, first, t, passed in rows], indent=2), encoding="utf-8")
    print(f"\nReport: {report}\n{'ALL SCENARIOS PASSED' if ok else 'SOME SCENARIOS FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
