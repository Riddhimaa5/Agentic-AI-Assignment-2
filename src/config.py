"""Central configuration. Everything comes from environment variables (.env file).

HELPDESK_MODE
  live     real stack: CrewAI agents + LangGraph + an LLM (Gemini or Ollama). Default.
  offline  deterministic dry run: no LLM, no CrewAI; used by the test-suite and for
           checking the plumbing without an API key. NEVER use offline output as
           your submission evidence - it is not the real LLM/agent behaviour.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    mode: str
    llm_provider: str          # gemini | ollama | none
    llm_model: str
    gemini_api_key: str
    ollama_url: str
    a2a_url: str
    n8n_result_webhook: str
    db_path: Path
    evidence_dir: Path
    max_revisions: int

    @property
    def offline(self) -> bool:
        return self.mode == "offline"


def get_settings() -> Settings:
    """Read the environment on every call, so tests can change it."""
    mode = os.getenv("HELPDESK_MODE", "live").lower()
    provider = "none" if mode == "offline" else os.getenv("LLM_PROVIDER", "gemini").lower()
    return Settings(
        mode=mode,
        llm_provider=provider,
        llm_model=os.getenv("LLM_MODEL", "gemini-3-flash-preview"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        ollama_url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
        a2a_url=os.getenv("A2A_SPECIALIST_URL", "http://localhost:9001"),
        n8n_result_webhook=os.getenv("N8N_RESULT_WEBHOOK", ""),
        db_path=Path(os.getenv("HELPDESK_DB", str(ROOT / "data" / "tickets.db"))),
        evidence_dir=Path(os.getenv("EVIDENCE_DIR", str(ROOT / "evidence"))),
        max_revisions=int(os.getenv("MAX_REVISIONS", "2")),
    )
