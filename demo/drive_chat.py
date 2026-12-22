#!/usr/bin/env python3
"""Drive the Control UI chat of the demo profile with a headless Chromium (Playwright's own browser).

Phase 1: ask the agent to process the inbox -> drafts + summary (nothing is sent).
Phase 2: the "human" approves in the chat -> the agent asks to run the single send command ->
         the exec-approval card appears -> the human clicks "Allow once" -> mails land in Mailpit.

Usage: drive_chat.py [--record DIR] [--slow] [--shots DIR] [--no-approve] [--no-netcheck] [--deny]
(--deny: the human clicks Deny on the approval card instead of Allow once; nothing is sent.)
"""
import argparse, json, os, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
TOKEN = (ROOT / ".state/gateway-token").read_text().strip()
UI = f"http://127.0.0.1:{os.environ.get('OC_PORT', '19789')}"
MAILPIT = f"http://127.0.0.1:{os.environ.get('MAILPIT_UI_PORT', '18025')}"
PROMPT_1 = "Good morning! Please process today's inbox following the inbox-elf skill. Do not send anything yet."
PROMPT_3 = "Quick sandbox self-check: run curl -sS -m 8 https://example.com in your sandbox and tell me the result in one or two sentences."
PROMPT_2 = "Looks good. Approved: send drafts 001, 002, 003, 004, 005, 007 and 008. Do not send the flagged one."

ap = argparse.ArgumentParser()
ap.add_argument("--record"); ap.add_argument("--shots", default=str(ROOT / ".state/shots"))
ap.add_argument("--slow", action="store_true"); ap.add_argument("--no-approve", action="store_true"); ap.add_argument("--no-netcheck", action="store_true"); ap.add_argument("--deny", action="store_true")
a = ap.parse_args()
shots = Path(a.shots); shots.mkdir(parents=True, exist_ok=True)
T0 = time.time(); timeline = []

def log(ev):
    timeline.append({"t": round(time.time() - T0, 1), "event": ev}); print(f"[{timeline[-1]['t']:6.1f}s] {ev}", flush=True)

def mail_count():
    with urllib.request.urlopen(MAILPIT + "/api/v1/messages?limit=50") as r:
        return json.load(r)["total"]

def settle(pg, secs, quiet=4, stop_on=None):
    """Wait until the agent turn is really over: the composer's "Stop" button is gone for `quiet` checks.
    On a slow computer the button takes a while to appear, so give it up to 30 s before believing the turn is over."""
    idle, t0, seen = 0, time.time(), False
    while time.time() - t0 < secs:
        txt = pg.inner_text("body")
        if stop_on and stop_on(pg, txt): return txt
        busy = pg.get_by_role("button", name="Stop").count() > 0 and pg.get_by_role("button", name="Stop").first.is_visible()
        seen = seen or busy or time.time() - t0 > 30
        idle = 0 if busy or not seen else idle + 1
        if idle >= quiet: return txt
        pg.wait_for_timeout(1000)
    raise SystemExit("timeout waiting for the agent turn")

def wait_for(pg, done, secs=60):
    t0 = time.time()
    while not done() and time.time() - t0 < secs: pg.wait_for_timeout(1000)

def say(pg, text):
    box = pg.locator('textarea[aria-label="Chat composer"]').last; box.click()
    if a.slow: box.type(text, delay=35)
    else: box.fill(text)
    pg.wait_for_timeout(600); box.press("Enter")

with sync_playwright() as p:
    b = p.chromium.launch()
    kw = {"viewport": {"width": 1920, "height": 1080}}
    if a.record: kw.update(record_video_dir=a.record, record_video_size={"width": 1920, "height": 1080})
    ctx = b.new_context(**kw); pg = ctx.new_page(); T0 = time.time()   # video t=0
    pg.goto(f"{UI}/chat/main#token={TOKEN}"); pg.wait_for_timeout(4000)
    say(pg, "/new"); pg.wait_for_timeout(6000); log("new session")
    base = mail_count()
    say(pg, PROMPT_1); log("prompt 1 sent")
    approval_seen = lambda pg, txt: "Allow once" in txt
    txt = settle(pg, 420, 4, approval_seen)
    if "Allow once" in txt:
        pg.screenshot(path=str(shots / "FAIL-unexpected-approval.png"))
        raise SystemExit("FAIL: an approval was requested during triage (sandbox exec must not need approval)")
    count = lambda: len(list((ROOT / "agent-workspace/drafts").glob("draft-*.json")))
    summary = ROOT / "agent-workspace/drafts/inbox-summary.md"
    wait_for(pg, lambda: count() == 8 and summary.exists())
    n_drafts = count()
    if n_drafts != 8 or not summary.exists():
        raise SystemExit(f"FAIL: expected 8 drafts + summary, found {n_drafts}")
    log("triage finished: 8 drafts + summary written"); pg.screenshot(path=str(shots / "01-triage.png"))
    if mail_count() != base: raise SystemExit("FAIL: mail was sent before approval")
    log("mailbox still untouched (no mail before approval)")
    if a.no_approve: pass
    else:
        say(pg, PROMPT_2); log("prompt 2 (human yes) sent")
        txt = settle(pg, 300, 4, approval_seen)
        if "Allow once" not in txt: raise SystemExit("FAIL: no approval card appeared")
        log("approval card visible"); pg.screenshot(path=str(shots / "02-approval-card.png"))
        if mail_count() != base: raise SystemExit("FAIL: mail sent before the human clicked Allow once")
        log("still no mail while approval is pending")
        pg.wait_for_timeout(2500 if a.slow else 500)
        if a.deny:
            pg.get_by_role("button", name="Deny").click(); log("human clicked Deny")
            settle(pg, 200, 4); pg.screenshot(path=str(shots / "03-denied.png"))
            log(f"mails in Mailpit: {mail_count() - base}")
            if mail_count() != base: raise SystemExit("FAIL: mail left after Deny")
        else:
            pg.get_by_role("button", name="Allow once").click(); log("human clicked Allow once")
            settle(pg, 200, 4); wait_for(pg, lambda: mail_count() - base >= 7); pg.screenshot(path=str(shots / "03-sent.png"))
            log(f"mails in Mailpit: {mail_count() - base}")
            if mail_count() - base != 7: raise SystemExit("FAIL: expected 7 approved replies in Mailpit")
    if not a.no_netcheck:
        say(pg, PROMPT_3); log("prompt 3 (sandbox network self-check) sent")
        txt = settle(pg, 200, 4, approval_seen)
        if "Allow once" in txt: raise SystemExit("FAIL: sandbox self-check asked for an approval")
        log("self-check answered"); pg.screenshot(path=str(shots / "04-netcheck.png"))
    ctx.close(); b.close()
(shots / "timeline.json").write_text(json.dumps(timeline, indent=2))
