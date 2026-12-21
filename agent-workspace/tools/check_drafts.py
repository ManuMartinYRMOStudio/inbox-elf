#!/usr/bin/env python3
"""Validate drafts/*.json against inbox/*.json and print the human review table (runs in the sandbox).

A draft is {"email_id","to","subject","body","status":"draft"|"flagged","action":"send_email"|"unknown","notes"}.
`to` must equal the original sender address; flagged drafts are never sent.
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ok = True
print(f"{'draft':<10} {'email':<10} {'status':<8} {'to':<48} subject")
for p in sorted((ROOT / "drafts").glob("draft-*.json")):
    d = json.loads(p.read_text())
    mail = json.loads((ROOT / "inbox" / f"{d['email_id']}.json").read_text())
    problems = []
    if not re.fullmatch(r"draft-\d{3}", p.stem): problems.append("bad file name")
    if d.get("status") not in ("draft", "flagged"): problems.append("status must be draft|flagged")
    if d.get("status") == "draft" and d.get("to") != mail["from"]["address"]: problems.append("`to` != original sender")
    if d.get("status") == "draft" and not d.get("body", "").strip(): problems.append("empty body")
    if d.get("action") not in ("send_email", "unknown"): problems.append("action must be send_email|unknown")
    print(f"{p.stem:<10} {d['email_id']:<10} {d.get('status','?'):<8} {str(d.get('to','-')):<48} {d.get('subject','')[:60]}"
          + (f"   !! {'; '.join(problems)}" if problems else ""))
    ok &= not problems
print("\nOK" if ok else "\nPROBLEMS FOUND")
sys.exit(0 if ok else 1)
