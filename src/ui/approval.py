"""Staff approval panel (Gradio). Talks to the backend API only.

Run:  python -m src.ui.approval        -> http://localhost:7860
Staff see the question, the drafted answer, WHY it was escalated, and the evidence passages,
then Approve / Edit & approve / Reject. The decision resumes the paused workflow.
"""
from __future__ import annotations

import os

import gradio as gr
import requests

BACKEND = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")


def _pending() -> list[dict]:
    return requests.get(f"{BACKEND}/pending", timeout=15).json()


def _choices(tickets):
    return [(f"{t['ticket_id']}  |  {t['question'][:70]}", t["ticket_id"]) for t in tickets]


def refresh():
    try:
        tickets = _pending()
    except requests.RequestException as e:
        return gr.update(choices=[], value=None), f"Cannot reach backend: {e}"
    return gr.update(choices=_choices(tickets), value=None), f"{len(tickets)} ticket(s) awaiting approval"


def show(ticket_id):
    if not ticket_id:
        return "", "", "", ""
    t = requests.get(f"{BACKEND}/tickets/{ticket_id}", timeout=15).json()
    p = t.get("pending") or {}
    reasons = "\n".join(f"• {r}" for r in p.get("reasons", []))
    evidence = "\n\n".join(f"{e['citation']}  (issued {e['issued']})\n{e['text']}" for e in p.get("evidence", []))
    return t["question"], p.get("draft", ""), reasons, evidence


def decide(ticket_id, action, reviewer, note, edited):
    if not ticket_id:
        return "Select a ticket first."
    decision = {"Approve": "approve", "Edit & approve": "edit", "Reject": "reject"}[action]
    r = requests.post(f"{BACKEND}/tickets/{ticket_id}/decision", timeout=60,
                      json={"decision": decision, "reviewer": reviewer or "staff",
                            "note": note, "answer": edited})
    if r.status_code != 200:
        return f"Error: {r.json().get('error', r.text)}"
    t = r.json()
    return f"Ticket {ticket_id} -> {t['status']} (by {t['approved_by']}). n8n will email/log the outcome."


with gr.Blocks(title="Campus Helpdesk - Staff Approval") as demo:
    gr.Markdown("# Campus Helpdesk: staff approval queue")
    with gr.Row():
        queue = gr.Dropdown(label="Tickets awaiting approval", choices=[], interactive=True, scale=4)
        refresh_btn = gr.Button("Refresh", scale=1)
    status = gr.Markdown()
    question = gr.Textbox(label="Student question", interactive=False)
    reasons = gr.Textbox(label="Why this needs a human", lines=4, interactive=False)
    draft = gr.Textbox(label="Drafted answer", lines=5, interactive=False)
    evidence = gr.Textbox(label="Evidence retrieved from the college documents", lines=8, interactive=False)
    gr.Markdown("### Your decision")
    reviewer = gr.Textbox(label="Your name")
    action = gr.Radio(["Approve", "Edit & approve", "Reject"], label="Decision", value="Approve")
    edited = gr.Textbox(label="Edited answer (only for 'Edit & approve')", lines=4)
    note = gr.Textbox(label="Note (recorded in the audit log)")
    submit = gr.Button("Submit decision", variant="primary")
    result = gr.Markdown()

    refresh_btn.click(refresh, outputs=[queue, status])
    demo.load(refresh, outputs=[queue, status])
    queue.change(show, inputs=queue, outputs=[question, draft, reasons, evidence])
    submit.click(decide, inputs=[queue, action, reviewer, note, edited], outputs=result)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=7860)
