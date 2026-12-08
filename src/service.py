"""Ticket service: ties the workflow, storage and n8n together.

  submit()   run the workflow for a new question
             -> finished (auto-approved)  or  paused for staff (pending_approval)
  decide()   staff approve / edit / reject a paused ticket -> workflow resumes and finishes
  Every finished ticket is pushed to n8n, which emails the approved answer and logs the outcome.

All tickets and an audit trail are kept in SQLite (data/tickets.db).
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

from .graph.nodes import citations_in

FINAL_STATUSES = {"auto_approved", "approved", "approved_edited", "rejected"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TicketStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS tickets(
                    ticket_id TEXT PRIMARY KEY, created_at TEXT, updated_at TEXT,
                    status TEXT, question TEXT, student_email TEXT, state_json TEXT);
                CREATE TABLE IF NOT EXISTS events(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_id TEXT, ts TEXT,
                    event TEXT, detail TEXT);""")

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def create(self, ticket_id, question, email) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?)",
                      (ticket_id, _now(), _now(), "processing", question, email or "", "{}"))

    def update(self, ticket_id, status, state: dict) -> None:
        with self._conn() as c:
            c.execute("UPDATE tickets SET status=?, updated_at=?, state_json=? WHERE ticket_id=?",
                      (status, _now(), json.dumps(state, ensure_ascii=False), ticket_id))

    def get(self, ticket_id) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
        return self._public(row) if row else None

    def list(self, status: str | None = None, limit: int = 50) -> list[dict]:
        q, args = "SELECT * FROM tickets", []
        if status:
            q, args = q + " WHERE status=?", [status]
        with self._conn() as c:
            rows = c.execute(q + " ORDER BY created_at DESC LIMIT ?", args + [limit]).fetchall()
        return [self._public(r) for r in rows]

    def event(self, ticket_id, event, detail="") -> None:
        with self._conn() as c:
            c.execute("INSERT INTO events(ticket_id, ts, event, detail) VALUES (?,?,?,?)",
                      (ticket_id, _now(), event, detail))

    def events(self, ticket_id) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT ts, event, detail FROM events WHERE ticket_id=? ORDER BY id",
                             (ticket_id,)).fetchall()
        return [dict(r) for r in rows]

    @staticmethod
    def _public(row) -> dict:
        s = json.loads(row["state_json"] or "{}")
        return {"ticket_id": row["ticket_id"], "created_at": row["created_at"],
                "updated_at": row["updated_at"], "status": row["status"],
                "question": row["question"], "student_email": row["student_email"],
                "answer": s.get("final_answer", ""), "approved_by": s.get("approved_by", ""),
                "note": (s.get("human") or {}).get("note", ""),
                "citations": citations_in(s.get("final_answer", "")),
                "escalation_reasons": s.get("escalation_reasons", []),
                "pending": s.get("pending_review") if row["status"] == "pending_approval" else None,
                "trace": s.get("trace", [])}


class N8nNotifier:
    """POSTs a finished ticket to the n8n 'result' webhook (n8n emails + logs it)."""

    def __init__(self, url: str = "", timeout: int = 15):
        self.url, self.timeout = url, timeout

    def notify(self, payload: dict) -> dict:
        if not self.url:
            return {"sent": False, "reason": "N8N_RESULT_WEBHOOK not configured"}
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout)
            return {"sent": r.ok, "http_status": r.status_code}
        except requests.RequestException as e:
            return {"sent": False, "reason": str(e)}


class HelpdeskService:
    def __init__(self, runner, store: TicketStore, notifier: N8nNotifier):
        self.runner, self.store, self.notifier = runner, store, notifier

    def submit(self, question: str, student_email: str = "") -> dict:
        question = (question or "").strip()
        if not question:
            raise ValueError("question must not be empty")
        tid = "HD-" + uuid.uuid4().hex[:8].upper()
        self.store.create(tid, question, student_email)
        self.store.event(tid, "submitted", question)
        try:
            res = self.runner.start(tid, {"ticket_id": tid, "question": question,
                                          "student_email": student_email, "trace": []})
        except Exception as e:  # noqa: BLE001 - never lose a ticket
            self.store.update(tid, "error", {"trace": [f"ERROR: {e}"]})
            self.store.event(tid, "error", repr(e))
            raise
        return self._after_run(tid, res)

    def decide(self, ticket_id: str, decision: str, reviewer: str = "staff",
               note: str = "", answer: str = "") -> dict:
        t = self.store.get(ticket_id)
        if t is None:
            raise KeyError(ticket_id)
        if t["status"] != "pending_approval":
            raise ValueError(f"Ticket {ticket_id} is not awaiting approval (status: {t['status']}).")
        if decision not in {"approve", "edit", "reject"}:
            raise ValueError("decision must be approve, edit or reject")
        if decision == "edit" and not (answer or "").strip():
            raise ValueError("an edited approval needs the edited answer")
        self.store.event(ticket_id, f"staff_{decision}", f"{reviewer}: {note}")
        res = self.runner.resume(ticket_id, {"decision": decision, "reviewer": reviewer or "staff",
                                             "note": note, "answer": answer})
        return self._after_run(ticket_id, res)

    def get(self, ticket_id: str) -> dict | None:
        t = self.store.get(ticket_id)
        if t:
            t["events"] = self.store.events(ticket_id)
        return t

    def pending(self) -> list[dict]:
        return self.store.list("pending_approval")

    # ------------------------------------------------------------------
    def _after_run(self, tid: str, res) -> dict:
        if res.status == "waiting":
            self.store.update(tid, "pending_approval", res.state)
            self.store.event(tid, "pending_approval", "; ".join(res.state.get("escalation_reasons", [])))
        else:
            status = res.state["status"]
            self.store.update(tid, status, res.state)
            self.store.event(tid, status, res.state.get("approved_by", ""))
            n = self.notifier.notify(self._payload(tid, res.state))
            self.store.event(tid, "n8n_notified", json.dumps(n))
        return self.get(tid)

    def _payload(self, tid: str, s: dict) -> dict:
        return {"ticket_id": tid, "status": s["status"], "question": s["question"],
                "answer": s.get("final_answer", ""), "approved_by": s.get("approved_by", ""),
                "note": (s.get("human") or {}).get("note", ""),
                "student_email": s.get("student_email", ""),
                "citations": citations_in(s.get("final_answer", "")),
                "escalation_reasons": s.get("escalation_reasons", []),
                "conflicts": [{"a": c["a"], "b": c["b"], "status": c["status"]}
                              for c in s.get("specialist", {}).get("conflicts", [])],
                "decided_at": _now()}
