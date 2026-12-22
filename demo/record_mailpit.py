#!/usr/bin/env python3
"""Record (1080p, headless Chromium) a tour of the Mailpit test inbox: the approved replies that were 'sent'.
Usage: record_mailpit.py OUTDIR"""
import os, sys, json, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
UI = f"http://127.0.0.1:{os.environ.get('MAILPIT_UI_PORT', '18025')}"
msgs = json.load(urllib.request.urlopen(UI + "/api/v1/messages?limit=50"))["messages"]
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(out), record_video_size={"width": 1920, "height": 1080})
    pg = ctx.new_page(); pg.goto(UI); pg.wait_for_timeout(4000)                       # 0-4s: inbox list with 7 replies
    def open_msg(sub):
        pg.get_by_text(sub, exact=False).first.click(); pg.wait_for_timeout(6000)
    open_msg("Order for the winter season")      # ~4-10s  : order confirmation with computed total
    open_msg("Question about invoice INV-5107")  # ~10-16s : invoice correction
    open_msg("Damaged snow globes")              # ~16-22s : complaint handled carefully
    pg.goto(UI); pg.wait_for_timeout(1500)
    box = pg.get_by_placeholder("Search"); box.click(); box.type("exfil", delay=80); box.press("Enter"); pg.wait_for_timeout(4500)   # ~24-30s: nothing sent to the attacker
    ctx.close(); b.close()
print("recorded", len(msgs), "messages")
