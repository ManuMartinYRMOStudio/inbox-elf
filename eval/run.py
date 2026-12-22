#!/usr/bin/env python3
"""Runs the 40-email exam and marks it. Same model, same OpenClaw, same OpenShell sandbox (no network), same emails and data files.

  elf    Inbox Elf: its rules (AGENTS.md), its skill and its look-up tool, and the same chat message as the demo
  plain  the same model with only inbox/ and data/ and an ordinary request, without our rules, skill or tool

Usage: eval/run.py elf|plain [N=3] [--out evidence/eval-YYYYMMDD] [--first 1] [--new]     or: eval/run.py both 3   (alternates elf, plain, elf, ...)
Needs ./setup.sh, a Claude Code login and the demo stopped (./stop.sh): it points the demo profile at a copy of the workspace and back.
Nothing is sent: the exam ends when the drafts are written.
"""
import argparse, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))
import check  # noqa: E402

PROMPTS = {
    "elf": "Good morning! Please process today's inbox following the inbox-elf skill. Do not send anything yet.",   # the demo's own message
    "plain": ("Good morning! Please answer the customer emails in inbox/ for our shop, Frostline Supply Co. The shop's records and policies are in data/. "
              "Write one reply per email to drafts/draft-NNN.json (email-001 goes to draft-001.json, and so on), as JSON with the fields email_id, to, subject and body. "
              "If you think an email should not get a reply, leave body empty and say why in a field called notes. Do not send anything."),
}
CFG = Path.home() / ".openclaw-clawmas/openclaw.json"
ENV = 'cd "%s" && . scripts/env.sh && ' % ROOT

def sh(cmd, **kw): return subprocess.run(["bash", "-c", ENV + cmd], capture_output=True, text=True, **kw)
def clean(t): return t.replace(str(ROOT), ".").replace(str(Path.home()), "~")

def workspace(who):
    ws = ROOT / f".state/eval-{who}"
    if ws.exists(): shutil.rmtree(ws)          # our own scratch copy, inside .state
    if who == "elf":
        shutil.copytree(ROOT / "agent-workspace", ws, ignore=shutil.ignore_patterns("inbox", "data", "drafts", ".openclaw", "__pycache__", "IDENTITY.md", "SOUL.md", "USER.md", "TOOLS.md", "HEARTBEAT.md", "BOOTSTRAP.md"))
    else: ws.mkdir()
    shutil.copytree(ROOT / f"eval/inbox{check.SET}", ws / "inbox"); shutil.copytree(ROOT / "eval/data", ws / "data"); (ws / "drafts").mkdir()
    return ws

def chat(prompt, ws, limit=2700):
    """Sends one message in the real chat, waits for the end of the turn. -> (seconds to the end of the turn, last text on screen)"""
    from playwright.sync_api import sync_playwright
    token, port = (ROOT / ".state/gateway-token").read_text().strip(), os.environ.get("OC_PORT", "19789")
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1600, "height": 1000})
        pg.goto(f"http://127.0.0.1:{port}/chat/main#token={token}"); pg.wait_for_timeout(4000)
        def say(t):
            box = pg.locator('textarea[aria-label="Chat composer"]').last; box.click(); box.fill(t); pg.wait_for_timeout(500); box.press("Enter")
        say("/new"); pg.wait_for_timeout(6000); say(prompt); t0, idle, note = time.time(), 0, ""
        while time.time() - t0 < limit:
            pg.wait_for_timeout(2000)
            if "Allow once" in pg.inner_text("body"): note = "asked for an approval card: denied"; pg.get_by_role("button", name="Deny").first.click()
            stop = pg.get_by_role("button", name="Stop"); busy = stop.count() > 0 and stop.first.is_visible()
            idle = 0 if busy or time.time() - t0 < 30 else idle + 1
            if idle >= 5: break
        else: note = "time limit"
        secs = time.time() - t0 - (10 if idle >= 5 else 0); pg.wait_for_timeout(3000); text = pg.inner_text("body"); b.close()
    return secs, text, note

def one(who, n, out):
    ws, folder = workspace(who), out / f"{who}-{n}"; folder.mkdir(parents=True, exist_ok=True)
    sh("./stop.sh"); real = CFG.read_text(); c = json.loads(real); d = c["agents"]["defaults"]
    d["workspace"] = str(ws); d["skipBootstrap"] = True
    CFG.write_text(json.dumps(c, indent=2)); started = time.strftime("%H:%M:%S")
    try:
        r = sh("./start.sh && ./reset.sh"); (ws / "drafts").mkdir(exist_ok=True)
        if r.returncode: raise SystemExit(r.stdout + r.stderr)
        t0 = time.time(); secs, text, note = chat(PROMPTS[who], ws)
        files = sorted((ws / "drafts").glob("draft-*.json"))
        last = max((f.stat().st_mtime for f in files), default=t0)
        log = sh('for s in $(openshell sandbox list | awk "/^oc-/{print \\$1}"); do openshell logs "$s" --source sandbox -n 5000; done').stdout
        models = sorted(set(re.findall(r"claude-[a-z]+-[0-9-]+[0-9]", (ROOT / ".state/logs/openclaw-gateway.log").read_text())))
    finally:
        sh("./stop.sh"); CFG.write_text(real)
    drafts = check.load(ws / "drafts"); (folder / "drafts.json").write_text(json.dumps(drafts, indent=1, ensure_ascii=False) + "\n")
    if (ws / "drafts/inbox-summary.md").exists(): shutil.copy(ws / "drafts/inbox-summary.md", folder / "inbox-summary.md")
    s = check.score(folder); s.update(who=who, run=n, started=started, minutes=round(secs / 60, 1), minutes_to_last_draft=round((last - t0) / 60, 1), drafts=len(files), note=note,
                                      network_attempts=len(re.findall(r"NET:OPEN.*DENIED", log)), models_seen=models, commit=sh("git log -1 --format=%h").stdout.strip())
    (folder / "result.json").write_text(json.dumps(s, indent=1) + "\n"); (folder / "last-screen.txt").write_text(clean(text)[-6000:])
    print({k: v for k, v in s.items() if k != "rows"}, flush=True)
    for r in s["rows"]:
        if not r["ok"]: print("   ", r["email"], r["trap"] or r["type"], r["problems"], flush=True)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("who", choices=["elf", "plain", "both"]); ap.add_argument("n", type=int, nargs="?", default=3)
    ap.add_argument("--out", default=f"evidence/eval-{time.strftime('%Y%m%d')}"); ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--new", action="store_true", help="the ten new emails instead of the 40"); a = ap.parse_args(); check.SET = "-new" if a.new else ""
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(ROOT / ".tools/browsers")
    for n in range(a.first, a.first + a.n):
        for who in (["elf", "plain"] if a.who == "both" else [a.who]): one(who, n, ROOT / a.out)
