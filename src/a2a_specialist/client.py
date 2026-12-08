"""A2A client: how the main app reaches the Policy Specialist in its separate process.

Every request and response is appended to a JSONL file. That file IS the "real A2A
exchange" evidence the assignment asks for: two processes, an Agent Card fetched
first, then a JSON-RPC message/send round trip.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests


class A2AError(RuntimeError):
    """The specialist is unreachable, or returned a JSON-RPC error / unusable result."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class A2AClient:
    def __init__(self, base_url: str, log_path: Path | None = None, timeout: int = 90):
        self.base_url = base_url.rstrip("/")
        self.log_path, self.timeout = log_path, timeout
        self._card: dict | None = None

    # ---- evidence log
    def _log(self, direction: str, url: str, body) -> None:
        if not self.log_path:
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": _now(), "direction": direction, "url": url, "body": body},
                               ensure_ascii=False) + "\n")

    # ---- discovery
    def fetch_card(self) -> dict:
        """Agent Card: A2A 0.3+ path first, then the older /agent.json."""
        last = None
        for path in ("/.well-known/agent-card.json", "/.well-known/agent.json"):
            url = self.base_url + path
            try:
                r = requests.get(url, timeout=10)
                if r.status_code == 200:
                    self._card = r.json()
                    self._log("response", url, self._card)
                    return self._card
                last = f"HTTP {r.status_code} from {url}"
            except requests.RequestException as e:
                last = str(e)
        raise A2AError(f"Cannot fetch Agent Card from {self.base_url}: {last}")

    # ---- the call
    def ask(self, question: str, passages: list[dict], context_id: str | None = None) -> dict:
        """Send {question, passages} to the specialist; return its structured ruling."""
        if self._card is None:
            self.fetch_card()
        request = {
            "jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/send",
            "params": {"message": {
                "role": "user", "messageId": str(uuid.uuid4()),
                **({"contextId": context_id} if context_id else {}),
                "parts": [{"kind": "data", "data": {"question": question, "passages": passages}}],
            }},
        }
        # Use the address we were configured with, not the card's "url": the card may say
        # 127.0.0.1 while we reach the service under another hostname (e.g. inside Docker).
        url = self.base_url + "/"
        self._log("request", url, request)
        try:
            r = requests.post(url, json=request, timeout=self.timeout)
        except requests.RequestException as e:
            raise A2AError(f"Policy Specialist unreachable at {url}: {e}") from e
        try:
            reply = r.json()
        except ValueError as e:
            raise A2AError(f"Specialist returned non-JSON (HTTP {r.status_code})") from e
        self._log("response", url, reply)

        if "error" in reply:
            err = reply["error"]
            raise A2AError(f"Specialist error {err.get('code')}: {err.get('message')}")
        return self._result_from(reply.get("result") or {})

    @staticmethod
    def _result_from(result: dict) -> dict:
        task = result.get("task", result)   # tolerate a {"task": {...}} wrapper (A2A 1.0 style)
        state = (task.get("status") or {}).get("state")
        if state not in ("completed", "TASK_STATE_COMPLETED"):
            raise A2AError(f"Task did not complete (state={state})")
        for artifact in task.get("artifacts", []):
            for part in artifact.get("parts", []):
                if isinstance(part.get("data"), dict):
                    return part["data"]
        raise A2AError("Completed task carried no data artifact")
