"""End-to-end through the HTTP API: Flask API + real A2A specialist process + n8n webhook stub."""
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from helpers import KB, RETRIEVER, run_tests
from test_a2a import SpecialistProcess

from src.a2a_specialist.client import A2AClient
from src.agents.crew import OfflineCrew
from src.api import create_app
from src.graph.nodes import Deps
from src.graph.runners import OfflineRunner
from src.service import HelpdeskService, N8nNotifier, TicketStore


class N8nStub:
    """Pretends to be the n8n 'result' webhook and records what it receives."""
    def __enter__(self):
        received = self.received = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
                self.wfile.write(b"ok")
            def log_message(self, *a): pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/webhook/helpdesk-result"
        return self

    def __exit__(self, *a):
        self.srv.shutdown()


def make_client(specialist_url, n8n_url):
    tmp = Path(tempfile.mkdtemp())
    deps = Deps(RETRIEVER, A2AClient(specialist_url, log_path=tmp / "a2a.jsonl"), OfflineCrew(), KB,
                ask_human=lambda p: None)
    svc = HelpdeskService(OfflineRunner(deps), TicketStore(tmp / "t.db"), N8nNotifier(n8n_url))
    return create_app(svc).test_client(), tmp


def test_clean_question_flows_through_and_is_sent_to_n8n():
    with SpecialistProcess() as sp, N8nStub() as n8n:
        c, _ = make_client(sp.url, n8n.url)
        t = c.post("/enquiry", json={"question": "What is the library fine per day?",
                                     "student_email": "s@example.com"}).get_json()
        assert t["status"] == "auto_approved" and "Rs. 2 per day" in t["answer"]
        assert t["citations"] == ["[Library_Rules_2024.pdf, p.1, §2.2]"]
        assert len(n8n.received) == 1
        sent = n8n.received[0]
        assert sent["ticket_id"] == t["ticket_id"] and sent["status"] == "auto_approved"
        assert sent["student_email"] == "s@example.com" and sent["citations"]


def test_conflict_waits_for_staff_then_approval_notifies_n8n():
    with SpecialistProcess() as sp, N8nStub() as n8n:
        c, _ = make_client(sp.url, n8n.url)
        t = c.post("/enquiry", json={"question": "What is the minimum attendance required for exams?"}).get_json()
        assert t["status"] == "pending_approval" and n8n.received == []      # nothing sent yet
        assert t["pending"]["conflicts"] and t["pending"]["reasons"]
        assert [p["ticket_id"] for p in c.get("/pending").get_json()] == [t["ticket_id"]]

        d = c.post(f"/tickets/{t['ticket_id']}/decision",
                   json={"decision": "approve", "reviewer": "Dr. Rao", "note": "verified"}).get_json()
        assert d["status"] == "approved" and d["approved_by"] == "Dr. Rao"
        assert c.get("/pending").get_json() == []
        assert n8n.received[0]["status"] == "approved" and "75%" in n8n.received[0]["answer"]
        events = [e["event"] for e in c.get(f"/tickets/{t['ticket_id']}").get_json()["events"]]
        assert events == ["submitted", "pending_approval", "staff_approve", "approved", "n8n_notified"]


def test_rejection_is_recorded_and_notified_without_an_answer():
    with SpecialistProcess() as sp, N8nStub() as n8n:
        c, _ = make_client(sp.url, n8n.url)
        t = c.post("/enquiry", json={"question": "What is the minimum attendance required for exams?"}).get_json()
        d = c.post(f"/tickets/{t['ticket_id']}/decision",
                   json={"decision": "reject", "reviewer": "Dr. Rao", "note": "Circular unclear"}).get_json()
        assert d["status"] == "rejected" and d["answer"] == "" and d["note"] == "Circular unclear"
        assert n8n.received[0]["status"] == "rejected" and n8n.received[0]["answer"] == ""


def test_api_validation_and_double_decision():
    with SpecialistProcess() as sp, N8nStub() as n8n:
        c, _ = make_client(sp.url, n8n.url)
        assert c.post("/enquiry", json={"question": "  "}).status_code == 400
        assert c.get("/tickets/HD-NOPE").status_code == 404
        t = c.post("/enquiry", json={"question": "What is the minimum attendance required for exams?"}).get_json()
        url = f"/tickets/{t['ticket_id']}/decision"
        assert c.post(url, json={"decision": "edit"}).status_code == 400            # edit needs an answer
        assert c.post(url, json={"decision": "approve"}).status_code == 200
        assert c.post(url, json={"decision": "approve"}).status_code == 409         # already decided


def test_n8n_down_does_not_lose_the_ticket():
    with SpecialistProcess() as sp:
        c, _ = make_client(sp.url, "http://127.0.0.1:1/unreachable")
        t = c.post("/enquiry", json={"question": "What is the library fine per day?"}).get_json()
        assert t["status"] == "auto_approved"
        notified = [e for e in c.get(f"/tickets/{t['ticket_id']}").get_json()["events"] if e["event"] == "n8n_notified"]
        assert '"sent": false' in notified[0]["detail"]


def test_specialist_down_ends_up_with_staff_not_auto_approved():
    with N8nStub() as n8n:
        c, _ = make_client("http://127.0.0.1:1", n8n.url)
        t = c.post("/enquiry", json={"question": "What is the library fine per day?"}).get_json()
        assert t["status"] == "pending_approval"
        assert any("unavailable" in r for r in t["escalation_reasons"])


if __name__ == "__main__":
    run_tests(globals())
