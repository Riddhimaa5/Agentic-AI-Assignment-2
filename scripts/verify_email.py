"""Prove an email was actually RECEIVED (not merely 'sent' by n8n).

A green n8n Send Email node only means the SMTP server accepted the message. This script logs
into the TEST INBOX over IMAP, finds the message by its ticket id, checks it, and writes a
receipt file you can submit as evidence.

    python scripts/verify_email.py HD-AB12CD34            # polls up to 120 s
    python scripts/verify_email.py HD-AB12CD34 --timeout 30

Environment (.env):  IMAP_HOST (default imap.gmail.com), IMAP_USER, IMAP_PASSWORD (app password)
Also take a screenshot of the email in the inbox and put it in evidence/.
"""
from __future__ import annotations

import argparse
import email
import imaplib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from email import policy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CITATION_RE = re.compile(r"\[[^\[\]]+?\.pdf, pp?\.\d+(?:-\d+)?, §[\d.]+\]")


def check_message(raw: bytes, ticket_id: str) -> dict:
    """Pure function (unit-tested): inspect one raw RFC-822 message."""
    msg = email.message_from_bytes(raw, policy=policy.default)
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content() if body_part else ""
    subject = str(msg["Subject"] or "")
    result = {
        "ticket_in_subject": f"#{ticket_id}]" in subject,
        "has_citation": bool(CITATION_RE.search(body)),
        "from": str(msg["From"]), "to": str(msg["To"]), "subject": subject,
        "date": str(msg["Date"]), "message_id": str(msg["Message-ID"]),
        "body_excerpt": body.strip()[:600],
    }
    result["passed"] = result["ticket_in_subject"] and result["has_citation"]
    return result


def find_in_mailbox(ticket_id: str, folders=("INBOX", "[Gmail]/Spam")) -> bytes | None:
    host = os.getenv("IMAP_HOST", "imap.gmail.com")
    user, password = os.getenv("IMAP_USER"), os.getenv("IMAP_PASSWORD")
    if not user or not password:
        sys.exit("Set IMAP_USER and IMAP_PASSWORD in .env (use an app password).")
    with imaplib.IMAP4_SSL(host) as imap:
        imap.login(user, password)
        for folder in folders:
            if imap.select(f'"{folder}"', readonly=True)[0] != "OK":
                continue
            status, data = imap.search(None, "SUBJECT", f'"#{ticket_id}]"')
            ids = data[0].split() if status == "OK" else []
            if ids:
                status, msgdata = imap.fetch(ids[-1], "(RFC822)")
                if status == "OK":
                    return msgdata[0][1]
    return None


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("ticket_id")
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args()

    deadline, raw = time.time() + args.timeout, None
    while time.time() < deadline:
        raw = find_in_mailbox(args.ticket_id)
        if raw:
            break
        print("not in inbox yet, retrying in 10 s ...")
        time.sleep(10)
    if not raw:
        print(f"FAIL: no email for {args.ticket_id} arrived within {args.timeout}s")
        return 1

    receipt = {"verified_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "ticket_id": args.ticket_id, **check_message(raw, args.ticket_id)}
    out = ROOT / "evidence" / f"email_receipt_{args.ticket_id}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    print(f"\n{'PASS' if receipt['passed'] else 'FAIL'}: receipt written to {out}")
    return 0 if receipt["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
