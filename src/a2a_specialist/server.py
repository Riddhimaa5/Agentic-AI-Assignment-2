"""Policy Specialist as an A2A server - its own process, its own port, its own copy of the
policy documents.

Protocol (A2A, JSON-RPC 2.0 over HTTP)
  GET  /.well-known/agent-card.json   discovery (also served at the older /agent.json)
  POST /                              JSON-RPC: method "message/send" (A2A 0.3)
                                      or "SendMessage" (A2A 1.0) - both accepted

Why hand-written instead of the official SDK? The a2a-sdk Python API changed between
releases (constructor arguments and type names differ across versions), while the wire
protocol is stable. Speaking the protocol directly keeps this project independent of the
SDK version you happen to install, and it is the same traffic an SDK client/server sends.

Run:  python -m src.a2a_specialist.server --port 9001
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..analysis.policy_logic import KnowledgeBase
from ..config import get_settings
from ..llm import LLMClient, llm_from_settings
from .core import analyze

PROTOCOL_VERSION = "0.3.0"
SEND_METHODS = {"message/send", "SendMessage"}
CARD_PATHS = {"/.well-known/agent-card.json", "/.well-known/agent.json"}
REQUIRED_PASSAGE_KEYS = {"citation", "doc", "text", "issued", "ref", "score"}

# JSON-RPC error codes
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = (
    -32700, -32600, -32601, -32602, -32603)


def agent_card(url: str) -> dict:
    return {
        "name": "Campus Policy Specialist",
        "description": "Interprets college policy passages: detects conflicting circulars, "
                       "decides which rule prevails, flags requests needing staff approval, "
                       "and drafts a cited ruling.",
        "version": "1.0.0",
        "protocolVersion": PROTOCOL_VERSION,
        "url": url,
        "preferredTransport": "JSONRPC",
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["application/json", "text/plain"],
        "skills": [{
            "id": "policy-analysis",
            "name": "Policy analysis",
            "description": "Input: a data part {question, passages[]}. Output: an artifact "
                           "with {ruling, cited, conflicts, superseded, exceptional, "
                           "needs_human, escalation_reasons, confidence}.",
            "tags": ["policy", "conflict-detection", "rag"],
            "examples": ["What is the minimum attendance required for exams?"],
        }],
    }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _extract_payload(message: dict) -> dict:
    """Accept the structured input as a data part (preferred) or JSON inside a text part."""
    for part in message.get("parts", []):
        if isinstance(part.get("data"), dict):
            return part["data"]
        if isinstance(part.get("text"), str):
            try:
                obj = json.loads(part["text"])
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    raise ValueError("message has no data part (or JSON text part) with {question, passages}")


def _validate(payload: dict) -> None:
    if not isinstance(payload.get("question"), str) or not payload["question"].strip():
        raise ValueError("'question' must be a non-empty string")
    passages = payload.get("passages")
    if not isinstance(passages, list) or not passages:
        raise ValueError("'passages' must be a non-empty list")
    for i, p in enumerate(passages):
        missing = REQUIRED_PASSAGE_KEYS - set(p) if isinstance(p, dict) else REQUIRED_PASSAGE_KEYS
        if missing:
            raise ValueError(f"passages[{i}] is missing: {sorted(missing)}")


class Handler(BaseHTTPRequestHandler):
    # set by make_server()
    kb: KnowledgeBase
    llm: LLMClient | None
    public_url: str
    log_path: Path | None

    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quieter default logging
        sys.stderr.write(f"[a2a-specialist] {self.address_string()} {fmt % args}\n")

    # ---- helpers
    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _rpc_error(self, rid, code: int, message: str) -> None:
        self._json(200, {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})

    def _audit(self, **fields) -> None:
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": _now(), **fields}, ensure_ascii=False) + "\n")

    # ---- routes
    def do_GET(self):
        if self.path in CARD_PATHS:
            self._json(200, agent_card(self.public_url))
        elif self.path == "/health":
            self._json(200, {"status": "ok"})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path not in ("/", "/a2a"):
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            return self._rpc_error(None, PARSE_ERROR, "Parse error: body is not valid JSON")
        rid = req.get("id") if isinstance(req, dict) else None
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or "method" not in req:
            return self._rpc_error(rid, INVALID_REQUEST, "Invalid JSON-RPC 2.0 request")
        if req["method"] not in SEND_METHODS:
            return self._rpc_error(rid, METHOD_NOT_FOUND, f"Method not found: {req['method']}")

        started = time.time()
        try:
            message = (req.get("params") or {}).get("message") or {}
            payload = _extract_payload(message)
            _validate(payload)
        except ValueError as e:
            self._audit(rpc_id=rid, method=req["method"], ok=False, error=str(e))
            return self._rpc_error(rid, INVALID_PARAMS, str(e))

        try:
            result = analyze(payload["question"], payload["passages"], self.kb, self.llm)
        except Exception as e:  # noqa: BLE001 - report as JSON-RPC internal error
            self._audit(rpc_id=rid, method=req["method"], ok=False, error=repr(e))
            return self._rpc_error(rid, INTERNAL_ERROR, f"Specialist failed: {e}")

        ctx = message.get("contextId") or str(uuid.uuid4())
        task = {
            "kind": "task", "id": str(uuid.uuid4()), "contextId": ctx,
            "status": {"state": "completed", "timestamp": _now()},
            "artifacts": [{
                "artifactId": str(uuid.uuid4()), "name": "policy-ruling",
                "parts": [{"kind": "data", "data": result},
                          {"kind": "text", "text": result["ruling"]}],
            }],
        }
        self._audit(rpc_id=rid, method=req["method"], ok=True, question=payload["question"],
                    n_passages=len(payload["passages"]), mode=result["mode"],
                    needs_human=result["needs_human"],
                    conflicts=[c["status"] for c in result["conflicts"]],
                    duration_ms=round((time.time() - started) * 1000))
        self._json(200, {"jsonrpc": "2.0", "id": rid, "result": task})


def make_server(host: str, port: int, kb: KnowledgeBase | None = None,
                llm: LLMClient | None = None, log_path: Path | None = None) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), Handler)
    Handler.kb = kb or KnowledgeBase()
    Handler.llm = llm
    Handler.log_path = log_path
    Handler.public_url = f"http://{host}:{server.server_address[1]}/"
    return server


def main() -> None:
    ap = argparse.ArgumentParser(description="Campus Policy Specialist (A2A server)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9001)
    args = ap.parse_args()
    s = get_settings()
    server = make_server(args.host, args.port, llm=llm_from_settings(s),
                         log_path=s.evidence_dir / "a2a_server_log.jsonl")
    print(f"Policy Specialist listening on {Handler.public_url}  "
          f"(mode: {'LLM + rules' if Handler.llm else 'rules-only'})", flush=True)
    print(f"Agent Card: {Handler.public_url}.well-known/agent-card.json", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")


if __name__ == "__main__":
    main()
