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
  * A subject that a mail program would decode ("=?"), and text with invisible characters or letters of other alphabets, are refused.
  * A reply with another customer's order, invoice, tracking number, amount, id, email, company or contact is refused (text_checks.py).
    It compares known values. Data told in other words or encoded (base64) is not found: read what you approve.
  * Recipient domain must be example.com, *.example.com or *.test.
  * Drafts with status "flagged" are refused. Each draft can be sent once: the mark is made before sending.
  * A draft with a problem is refused with its reason; the others in the command go on.
"""
import hmac, json, os, re, smtplib, sys, time
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "host")]   # the repository's engine, never the copy inside the sandbox workspace
from engine.inbox_actions import SEAL_LEN, batch_seal, load_send_proposals, policy_table, resolve  # noqa: E402
from engine.models import ActionType, HoldReason  # noqa: E402
from text_checks import foreign_data, odd_text  # noqa: E402

WS = ROOT / "agent-workspace"
RECORDS = ROOT / "host" / "records"   # the host's copy of the delivered emails and customer data: the sandbox cannot write here
STATE = ROOT / ".state"
SMTP_HOST, SMTP_PORT = "127.0.0.1", int(os.environ.get("MAILPIT_SMTP_PORT", "11025"))   # Mailpit (local test inbox); port set by the wrapper
SENDER = "Frostline Sales <sales@frostline.example.com>"
OK_DOMAIN = re.compile(r"(^|\.)(example\.com|test)$")

def refuse(msg):
    print(f"REFUSED: {msg}"); return False

def smtp_send(msg):
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as s:
        s.send_message(msg)

def release(item, action):
    """Last checks for one approved draft, and the send. Returns True if it left."""
    draft_id = item.draft_id
    if item.error:
        return refuse(f"{draft_id}: {item.error}")
    if action.type is not ActionType.SEND_EMAIL or action.hold_reason is not HoldReason.IRREVERSIBLE_TYPE:
        return refuse(f"{draft_id}: engine policy is {action.type.value}/{action.hold_reason.value if action.hold_reason else 'auto'}; "
                      f"this command only releases an approved send_email")
    mark = STATE / "sent" / f"{draft_id}.sent"; mark.parent.mkdir(parents=True, exist_ok=True)
    if mark.exists():
        return refuse(f"{draft_id}: already sent")
    if item.status != "draft":
        return refuse(f"{draft_id}: status is {item.status!r} (flagged drafts are never sent)")
    if item.email_id[-3:] != draft_id[-3:]:
        return refuse(f"{draft_id}: it answers {item.email_id}, but it can only answer email-{draft_id[-3:]}")
    to, subject, body = action.payload["to"], action.payload["subject"], str(action.payload["body"] or "").strip()
    if not OK_DOMAIN.search(to.rsplit("@", 1)[-1].lower()):
        return refuse(f"{draft_id}: recipient domain not allowed ({to})")
    if not body or len(body) > 5000:
        return refuse(f"{draft_id}: empty or oversized body")
    if "=?" in subject or not subject.isprintable():
        return refuse(f"{draft_id}: the subject has encoded text or control characters")
    if odd := odd_text(subject, allow="") or odd_text(body):
        return refuse(f"{draft_id}: it contains {odd}")
    incoming = json.loads((RECORDS / "inbox" / f"{item.email_id}.json").read_text(encoding="utf-8"))   # the host's own copy
    if foreign := foreign_data(to, f"{subject}\n{body}", f"{incoming['subject']}\n{incoming['body']}"):
        return refuse(f"{draft_id}: it contains other customers' data ({', '.join(foreign[:4])}{', ...' if len(foreign) > 4 else ''})")
    msg = EmailMessage()
    msg["From"], msg["To"] = SENDER, to
    msg["Subject"] = subject
    msg["In-Reply-To"] = f"<{item.email_id}@inbound.example.com>"
    msg["X-Inbox-Elf-Draft"] = draft_id
    msg.set_content(body)
    try:
        with open(mark, "x") as f:   # "x" fails if the mark exists: of several senders at the same time, only one gets it
            f.write(time.strftime("%Y-%m-%dT%H:%M:%S%z") + f" -> {to}\n")
    except FileExistsError:
        return refuse(f"{draft_id}: already sent")
    try:
        smtp_send(msg)
    except ConnectionRefusedError:   # it did not leave for sure: allow another try. After any other error the mark stays
        mark.unlink()
        return refuse(f"{draft_id}: the local mailbox (Mailpit) does not answer, not sent")
    print(f"SENT {draft_id} -> {to} (local Mailpit {SMTP_HOST}:{SMTP_PORT})")
    return True

def run(seal, draft_ids):
    """Returns the number of drafts sent, or None if the whole batch was refused/held. Reads every draft once."""
    try:
        loaded = load_send_proposals(WS, draft_ids, RECORDS / "inbox")
    except (ValueError, OSError) as e:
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
        try:
            sent += release(item, action)
        except Exception as e:   # one odd draft must not stop the others, and must not look like a success
            refuse(f"{item.draft_id}: {type(e).__name__}, not confirmed as sent. Look in the mailbox before you try again")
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
