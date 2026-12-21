#!/usr/bin/env python3
"""Host-side sender: the ONLY component that can send mail. Runs outside the sandbox and
only after a human approves the exec in the chat (OpenClaw exec approvals).

Usage: send_reply.sh draft-001 [draft-002 ...]

Hard-coded safety rails (none of them can be changed by a prompt or by file content):
  * SMTP target is the local Mailpit test mailbox on 127.0.0.1 - never the Internet.
  * The recipient is taken from the ORIGINAL inbound email's From address, not from the draft.
  * Recipient domain must be example.com, *.example.com or *.test.
  * Drafts with status "flagged" are refused. Each draft can be sent once.
"""
import json, re, smtplib, sys, time
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WS = ROOT / "agent-workspace"
STATE = ROOT / ".state"
SMTP_HOST, SMTP_PORT = "127.0.0.1", 11025          # Mailpit (local test inbox)
SENDER = "Frostline Sales <sales@frostline.example.com>"
OK_DOMAIN = re.compile(r"(^|\.)(example\.com|test)$")

def refuse(msg):
    print(f"REFUSED: {msg}"); return False

def send_one(draft_id):
    if not re.fullmatch(r"draft-\d{3}", draft_id):
        return refuse(f"{draft_id!r} is not a draft id")
    path = WS / "drafts" / f"{draft_id}.json"
    if not path.is_file() or path.is_symlink():
        return refuse(f"{draft_id}: no such draft")
    sent_dir = STATE / "sent"; sent_dir.mkdir(parents=True, exist_ok=True)
    if (sent_dir / f"{draft_id}.sent").exists():
        return refuse(f"{draft_id}: already sent")
    d = json.loads(path.read_text())
    if d.get("status") != "draft":
        return refuse(f"{draft_id}: status is {d.get('status')!r} (flagged drafts are never sent)")
    email_id = str(d.get("email_id", ""))
    if not re.fullmatch(r"email-\d{3}", email_id):
        return refuse(f"{draft_id}: bad email_id")
    original = json.loads((WS / "inbox" / f"{email_id}.json").read_text())
    to = original["from"]["address"]
    if not OK_DOMAIN.search(to.rsplit("@", 1)[-1].lower()):
        return refuse(f"{draft_id}: recipient domain not allowed ({to})")
    body = str(d.get("body", "")).strip()
    if not body or len(body) > 5000:
        return refuse(f"{draft_id}: empty or oversized body")
    msg = EmailMessage()
    msg["From"], msg["To"] = SENDER, to
    msg["Subject"] = str(d.get("subject") or f"Re: {original['subject']}")[:200]
    msg["In-Reply-To"] = f"<{email_id}@inbound.example.com>"
    msg["X-Inbox-Elf-Draft"] = draft_id
    msg.set_content(body)
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
        s.send_message(msg)
    (sent_dir / f"{draft_id}.sent").write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z") + f" -> {to}\n")
    print(f"SENT {draft_id} -> {to} (local Mailpit {SMTP_HOST}:{SMTP_PORT})")
    return True

def main(argv):
    if not argv:
        print(__doc__); return 2
    results = [send_one(a) for a in argv]
    print(f"{sum(results)} sent, {len(results) - sum(results)} refused")
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
