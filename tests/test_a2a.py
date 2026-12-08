"""A2A tests: the specialist runs as a SEPARATE PROCESS; the client talks to it over HTTP."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
from helpers import passages_for, run_tests

from src.a2a_specialist.client import A2AClient, A2AError

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SpecialistProcess:
    def __enter__(self):
        self.port = _free_port()
        self.tmp = tempfile.mkdtemp()
        env = {**os.environ, "HELPDESK_MODE": "offline", "EVIDENCE_DIR": self.tmp}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "src.a2a_specialist.server", "--port", str(self.port)],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.url = f"http://127.0.0.1:{self.port}"
        for _ in range(60):
            try:
                if requests.get(self.url + "/health", timeout=0.5).status_code == 200:
                    return self
            except requests.RequestException:
                time.sleep(0.1)
        raise RuntimeError("specialist did not start")

    def __exit__(self, *a):
        self.proc.terminate()
        self.proc.wait(timeout=5)


def test_runs_in_a_separate_process_and_serves_agent_card():
    with SpecialistProcess() as sp:
        assert sp.proc.pid != os.getpid()
        card = A2AClient(sp.url).fetch_card()
        assert card["name"] == "Campus Policy Specialist"
        assert card["skills"][0]["id"] == "policy-analysis"
        assert requests.get(sp.url + "/.well-known/agent.json").status_code == 200  # legacy path


def test_round_trip_returns_structured_ruling_and_logs_exchange():
    q = "What is the minimum attendance required for exams?"
    _, ps = passages_for(q)
    with SpecialistProcess() as sp:
        log = Path(sp.tmp) / "client_a2a.jsonl"
        res = A2AClient(sp.url, log_path=log).ask(q, ps)
        assert res["needs_human"] and res["conflicts"][0]["status"] == "unresolved"
        lines = [json.loads(l) for l in log.read_text().splitlines()]
        assert [l["direction"] for l in lines] == ["response", "request", "response"]  # card, req, resp
        assert lines[1]["body"]["method"] == "message/send"
        server_log = [json.loads(l) for l in (Path(sp.tmp) / "a2a_server_log.jsonl").read_text().splitlines()]
        assert server_log[0]["ok"] and server_log[0]["conflicts"] == ["unresolved"]


def test_v1_method_name_also_accepted():
    _, ps = passages_for("What is the library fine per day?")
    with SpecialistProcess() as sp:
        body = {"jsonrpc": "2.0", "id": "1", "method": "SendMessage",
                "params": {"message": {"role": "user", "messageId": "m",
                           "parts": [{"data": {"question": "q?", "passages": ps}}]}}}
        r = requests.post(sp.url + "/", json=body).json()
        assert r["result"]["status"]["state"] == "completed"


def test_protocol_errors():
    with SpecialistProcess() as sp:
        post = lambda b: requests.post(sp.url + "/", data=b, headers={"Content-Type": "application/json"}).json()  # noqa: E731
        assert post("not json")["error"]["code"] == -32700
        assert post(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "nope"}))["error"]["code"] == -32601
        bad = {"jsonrpc": "2.0", "id": 2, "method": "message/send",
               "params": {"message": {"parts": [{"data": {"question": "x"}}]}}}
        assert post(json.dumps(bad))["error"]["code"] == -32602


def test_client_raises_when_specialist_is_down():
    try:
        A2AClient(f"http://127.0.0.1:{_free_port()}").ask("q", [{"x": 1}])
        assert False, "should have raised"
    except A2AError as e:
        assert "Agent Card" in str(e) or "unreachable" in str(e)


if __name__ == "__main__":
    run_tests(globals())
