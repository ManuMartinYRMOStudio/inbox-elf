#!/usr/bin/env python3
"""Show the reversibility policy for the drafts you want to send and print their SEAL (runs in the sandbox, read-only).

Usage: python3 tools/seal.py draft-001 draft-002 ...

The policy comes from the engine (tools/engine/, a copy of the repository's engine/): sending an email is irreversible,
so it is HELD until a human approves. The seal is a short hash of exactly what would be sent (type, recipient, subject, body).
Put it in the send command; the host recomputes it from the real files and refuses to send if anything changed.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine.inbox_actions import load_send_proposals, policy_table, resolve, batch_seal  # noqa: E402

WS = Path(__file__).resolve().parent.parent

def main(ids):
    if not ids:
        print(__doc__); return 2
    try:
        loaded = load_send_proposals(WS, ids)
    except (ValueError, OSError) as e:
        print(f"ERROR: {e}"); return 1
    actions = resolve(loaded)
    print(policy_table(ids, actions))
    for item in loaded:
        if item.error:
            print(f"PROBLEM: {item.draft_id}: {item.error}. It cannot be sent.")
    print("\nwrite_draft / write_summary: reversible, already done in the workspace.")
    print("send_email: irreversible -> held until the human approves the exec card.")
    print(f"\nseal: {batch_seal(actions)}")
    print(f"command: /tmp/inbox-elf/send-reply --seal {batch_seal(actions)} {' '.join(ids)}")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
