"""Structural checks on the n8n workflow files, and the email-receipt verifier's parsing."""
import json
import re
import sys
from email.message import EmailMessage
from pathlib import Path

from helpers import run_tests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify_email import check_message  # noqa: E402


def _load(name):
    return json.loads((ROOT / "n8n" / name).read_text())


def _check_workflow(wf):
    names = [n["name"] for n in wf["nodes"]]
    assert len(names) == len(set(names)), "duplicate node names"
    assert len({n["id"] for n in wf["nodes"]}) == len(wf["nodes"]), "duplicate node ids"
    for n in wf["nodes"]:
        assert {"id", "name", "type", "typeVersion", "position", "parameters"} <= set(n), n["name"]
        assert n["type"].startswith("n8n-nodes-base."), n["type"]
    for src, outs in wf["connections"].items():
        assert src in names, f"connection from unknown node {src}"
        for branch in outs["main"]:
            for link in branch:
                assert link["node"] in names, f"{src} -> unknown node {link['node']}"


def test_intake_workflow_structure_and_flow():
    wf = _load("helpdesk_intake.json")
    _check_workflow(wf)
    types = {n["name"]: n["type"] for n in wf["nodes"]}
    assert types["Enquiry Webhook"].endswith("webhook")
    assert types["Call helpdesk app"].endswith("httpRequest")
    web = next(n for n in wf["nodes"] if n["name"] == "Enquiry Webhook")
    assert web["parameters"]["httpMethod"] == "POST" and web["parameters"]["responseMode"] == "responseNode"
    assert set(m["node"] for m in wf["connections"]["Call helpdesk app"]["main"][0]) == \
        {"Respond to caller", "Build intake log line"}


def test_result_workflow_emails_approved_and_logs_both_branches():
    wf = _load("helpdesk_result.json")
    _check_workflow(wf)
    branches = wf["connections"]["Approved?"]["main"]
    assert branches[0][0]["node"] == "Email the answer"          # true  -> email
    assert branches[1][0]["node"] == "Log: rejected (no email)"  # false -> log only, NO email
    email = next(n for n in wf["nodes"] if n["type"].endswith("emailSend"))
    assert "Helpdesk #" in email["parameters"]["subject"]        # ticket id in subject -> verifiable
    assert ".answer" in email["parameters"]["text"] and "citations" in email["parameters"]["text"]
    log = next(n for n in wf["nodes"] if n["type"].endswith("readWriteFile"))
    assert log["parameters"]["options"]["append"] is True


def test_workflow_paths_match_what_the_app_calls():
    paths = {json.dumps(n["parameters"]["path"]) for f in ("helpdesk_intake.json", "helpdesk_result.json")
             for n in _load(f)["nodes"] if n["type"].endswith("webhook")}
    assert paths == {'"helpdesk-enquiry"', '"helpdesk-result"'}


def _mail(subject, body):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Date"], m["Message-ID"] = (
        "helpdesk@example.com", "inbox@example.com", subject, "Tue, 08 Dec 2026 10:00:00 +0530", "<abc@example.com>")
    m.set_content(body)
    return m.as_bytes()


def test_email_verifier_accepts_a_real_looking_answer():
    raw = _mail("[Helpdesk #HD-AB12CD34] What is the library fine per day?",
                "Answer:\nAn overdue fine of Rs. 2 per day.\nSources: [Library_Rules_2024.pdf, p.1, §2.2]\n")
    r = check_message(raw, "HD-AB12CD34")
    assert r["ticket_in_subject"] and r["has_citation"] and r["passed"]
    assert r["message_id"] == "<abc@example.com>"


def test_email_verifier_rejects_wrong_ticket_or_missing_citation():
    assert not check_message(_mail("[Helpdesk #HD-OTHER] q", "[Library_Rules_2024.pdf, p.1, §2.2]"),
                             "HD-AB12CD34")["passed"]
    assert not check_message(_mail("[Helpdesk #HD-AB12CD34] q", "no sources here"), "HD-AB12CD34")["passed"]


if __name__ == "__main__":
    run_tests(globals())
