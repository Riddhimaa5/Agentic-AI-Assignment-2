"""REST API. n8n calls POST /enquiry; the staff panel calls /pending and /tickets/<id>/decision.

Run:  python -m src.api          (default http://localhost:8000)
"""
from __future__ import annotations

from flask import Flask, jsonify, request

from .config import get_settings
from .service import HelpdeskService


def create_app(service: HelpdeskService) -> Flask:
    app = Flask(__name__)

    def err(message: str, code: int):
        return jsonify({"error": message}), code

    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})

    @app.post("/enquiry")
    def enquiry():
        body = request.get_json(silent=True) or {}
        try:
            return jsonify(service.submit(body.get("question", ""), body.get("student_email", "")))
        except ValueError as e:
            return err(str(e), 400)

    @app.get("/pending")
    def pending():
        return jsonify(service.pending())

    @app.get("/tickets")
    def tickets():
        return jsonify(service.store.list(limit=100))

    @app.get("/tickets/<ticket_id>")
    def ticket(ticket_id):
        t = service.get(ticket_id)
        return jsonify(t) if t else err("ticket not found", 404)

    @app.post("/tickets/<ticket_id>/decision")
    def decision(ticket_id):
        body = request.get_json(silent=True) or {}
        try:
            return jsonify(service.decide(ticket_id, body.get("decision", ""),
                                          body.get("reviewer", "staff"), body.get("note", ""),
                                          body.get("answer", "")))
        except KeyError:
            return err("ticket not found", 404)
        except ValueError as e:
            return err(str(e), 409 if "not awaiting" in str(e) else 400)

    return app


def build_service() -> HelpdeskService:
    """Assemble the real dependencies from the environment."""
    from .a2a_specialist.client import A2AClient
    from .agents.crew import make_crew
    from .analysis.policy_logic import KnowledgeBase
    from .graph.nodes import Deps
    from .graph.runners import LangGraphRunner, OfflineRunner
    from .rag.ingest import INDEX_PATH, build_index
    from .rag.retriever import Retriever
    from .service import N8nNotifier, TicketStore

    s = get_settings()
    if not INDEX_PATH.exists():
        build_index()
    deps = Deps(retriever=Retriever.from_index(),
                a2a=A2AClient(s.a2a_url, log_path=s.evidence_dir / "a2a_exchange.jsonl"),
                crew=make_crew(s), kb=KnowledgeBase(), ask_human=lambda p: None,
                max_revisions=s.max_revisions)
    runner = OfflineRunner(deps) if s.offline else LangGraphRunner(deps)
    return HelpdeskService(runner, TicketStore(s.db_path), N8nNotifier(s.n8n_result_webhook))


def main() -> None:
    s = get_settings()
    print(f"Helpdesk API starting in {s.mode.upper()} mode "
          f"(specialist: {s.a2a_url}, n8n webhook: {s.n8n_result_webhook or 'not set'})")
    create_app(build_service()).run(host="0.0.0.0", port=8000, threaded=True)


if __name__ == "__main__":
    main()
