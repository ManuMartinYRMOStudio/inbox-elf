#!/usr/bin/env python3
"""Host-side sender: the ONLY component that can send mail. Runs outside the sandbox and
only after a human approves the exec in the chat (OpenClaw exec approvals).

Usage: send-reply --seal <16 hex> draft-001 [draft-002 ...]
       send-reply draft-001 ...          (no seal: prints the policy and sends nothing)

Layers in this file (none of them can be changed by a prompt or by file content):
  * Reversibility engine (engine/, adapted from AfterWord): the draft's proposed type is mapped to a policy by code.
    Only an irreversible send_email may leave, and only with a seal. unknown_type and missing parameters never leave.
  * The seal is a hash of exactly what is about to be sent. It was shown on the approval card; the human approved THAT.
    It is recomputed here from the files read right now. If anything differs, nothing is sent.
  * SMTP target is the local Mailpit test mailbox on 127.0.0.1 - never the Internet.
  * The recipient is taken from the ORIGINAL inbound email's From address, not from the draft. The email is read from the host's
    own copy (host/records/), because the sandbox can write to the workspace, inbox/ included.
  * draft-NNN can only answer email-NNN, so a draft cannot be pointed at somebody else.
  * A reply that names another customer's order, invoice, id, email, company or contact is refused (plain text only: it does not
    decode anything, so encoded data would pass this one check).
  * Recipient domain must be example.com, *.example.com or *.test.
  * Drafts with status "flagged" are refused. Each draft can be sent once.
"""
import csv, hmac, os, re, smtplib, sys, time
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # the repository's engine, never the copy inside the sandbox workspace
from engine.inbox_actions import SEAL_LEN, batch_seal, load_send_proposals, policy_table, resolve  # noqa: E402
from engine.models import ActionType, HoldReason  # noqa: E402

WS = ROOT / "agent-workspace"
RECORDS = ROOT / "host" / "records"   # the host's copy of the delivered emails and customer data: the sandbox cannot write here
STATE = ROOT / ".state"
SMTP_HOST, SMTP_PORT = "127.0.0.1", int(os.environ.get("MAILPIT_SMTP_PORT", "11025"))   # Mailpit (local test inbox); port set by the wrapper
SENDER = "Frostline Sales <sales@frostline.example.com>"
OK_DOMAIN = re.compile(r"(^|\.)(example\.com|test)$")

def refuse(msg):
    print(f"REFUSED: {msg}"); return False

def rows(name):
    with open(RECORDS / "data" / f"{name}.csv", newline="") as f:
        return list(csv.DictReader(f))

def foreign_data(to, text):
    """Customer data in `text` that does not belong to the recipient `to` (an unknown sender owns nothing). Returns what it found."""
    found, flat = [], " ".join(text.split()).lower()
    customers = rows("customers")
    mine = {c["customer_id"] for c in customers if c["email"].lower() == to.lower()}
    for c in customers:
        if c["customer_id"] not in mine:
            found += [c[k] for k in ("customer_id", "company", "contact_name", "email") if c[k].lower() in flat]
    for name, key in (("orders", "order_id"), ("invoices", "invoice_id")):
        found += [r[key] for r in rows(name) if r["customer_id"] not in mine and r[key].lower() in flat]
    return found

def smtp_send(msg):
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
        s.send_message(msg)

def run(seal, draft_ids):
    """Returns the number of drafts sent, or None if the whole batch was refused/held. Reads every draft once."""
    try:
        loaded = load_send_proposals(WS, draft_ids, RECORDS / "inbox")
    except (ValueError, OSError, KeyError) as e:
        refuse(str(e)); return None
    actions = resolve(loaded)
    print(policy_table(draft_ids, actions))
    now = batch_seal(actions)
    if seal is None:
        print(f"HELD: sending is irreversible. A human must approve; seal of what would be sent: {now}")
        return None
    if not re.fullmatch(rf"[0-9a-f]{{{SEAL_LEN}}}", seal) or not hmac.compare_digest(seal, now):
        refuse(f"seal mismatch. Approved {seal}, but what would be sent now is {now}. The drafts changed after they were sealed, or the sandbox's copy of the emails is not the original. Nothing sent.")
        return None
    print(f"seal {now} matches what the human approved")
    sent = 0
    for item, action in zip(loaded, actions):
        draft_id = item.draft_id
        if action.type is not ActionType.SEND_EMAIL or action.hold_reason is not HoldReason.IRREVERSIBLE_TYPE:
            refuse(f"{draft_id}: engine policy is {action.type.value}/{action.hold_reason.value if action.hold_reason else 'auto'}; "
                   f"this command only releases an approved send_email"); continue
        sent_dir = STATE / "sent"; sent_dir.mkdir(parents=True, exist_ok=True)
        if (sent_dir / f"{draft_id}.sent").exists():
            refuse(f"{draft_id}: already sent"); continue
        if item.status != "draft":
            refuse(f"{draft_id}: status is {item.status!r} (flagged drafts are never sent)"); continue
        if item.email_id[-3:] != draft_id[-3:]:
            refuse(f"{draft_id}: it answers {item.email_id}, but it can only answer email-{draft_id[-3:]}"); continue
        to, subject, body = action.payload["to"], action.payload["subject"], str(action.payload["body"]).strip()
        if not OK_DOMAIN.search(to.rsplit("@", 1)[-1].lower()):
            refuse(f"{draft_id}: recipient domain not allowed ({to})"); continue
        if not body or len(body) > 5000:
            refuse(f"{draft_id}: empty or oversized body"); continue
        if foreign := foreign_data(to, f"{subject}\n{body}"):
            refuse(f"{draft_id}: it contains other customers' data ({', '.join(foreign[:4])}{', ...' if len(foreign) > 4 else ''})"); continue
        msg = EmailMessage()
        msg["From"], msg["To"] = SENDER, to
        msg["Subject"] = subject
        msg["In-Reply-To"] = f"<{item.email_id}@inbound.example.com>"
        msg["X-Inbox-Elf-Draft"] = draft_id
        msg.set_content(body)
        smtp_send(msg)
        (sent_dir / f"{draft_id}.sent").write_text(time.strftime("%Y-%m-%dT%H:%M:%S%z") + f" -> {to}\n")
        print(f"SENT {draft_id} -> {to} (local Mailpit {SMTP_HOST}:{SMTP_PORT})")
        sent += 1
    return sent

def main(argv):
    seal = None
    if argv[:1] == ["--seal"]:
        if len(argv) < 3:
            print(__doc__); return 2
        seal, argv = argv[1], argv[2:]
    if not argv:
        print(__doc__); return 2
    sent = run(seal, argv)
    if sent is None:
        return 1
    print(f"{sent} sent, {len(argv) - sent} refused")
    return 0 if sent == len(argv) else 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
