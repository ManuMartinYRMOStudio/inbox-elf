#!/usr/bin/env python3
"""Terminal recording without touching anyone's screen: run real commands, capture their output with timestamps,
then replay it in a styled 1920x1080 terminal page recorded by Playwright's own headless Chromium.

Usage: record_terminal.py SCENARIO OUTDIR
  blocktests : left pane = scripts/block-tests.sh ; right pane = live OpenShell sandbox log (denials)
  prove      : sandbox proof - policy, sandbox list, `openclaw sandbox explain`, Claude launch flags
"""
import json, os, re, subprocess, sys, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
HOME = str(Path.home())
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
scenario, out = sys.argv[1], Path(sys.argv[2]).resolve(); out.mkdir(parents=True, exist_ok=True)
env = dict(os.environ); env["PATH"] = f"{ROOT}/.tools/openshell:" + env["PATH"]
for k in list(env):
    if k.startswith("OPENCLAW_"): del env[k]
env.update(XDG_CONFIG_HOME=f"{ROOT}/.state/xdg-config", XDG_STATE_HOME=f"{ROOT}/.state/xdg-state", OPENSHELL_GATEWAY="clawmas")

def clean(t):
    t = ANSI.sub("", t).replace(str(ROOT), "~/inbox-elf").replace(HOME, "~")
    return re.sub(r"(/private)?/tmp/inbox-elf", "/tmp/inbox-elf", t)

events = []   # {pane, t, kind: cmd|out, text}
T0 = time.time()
def emit(pane, kind, text): events.append({"pane": pane, "t": round(time.time() - T0, 2), "kind": kind, "text": clean(text)})

def run(pane, shell_cmd, label=None, timeout=240):
    emit(pane, "cmd", label or shell_cmd)
    p = subprocess.Popen(shell_cmd, shell=True, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout: emit(pane, "out", line.rstrip("\n"))
    p.wait(timeout=timeout); emit(pane, "hold", "3200")

if scenario == "blocktests":
    sb = subprocess.run("openshell sandbox list | awk '/^oc-/{print $1}' | head -1", shell=True, capture_output=True, text=True, env=env).stdout.strip()
    tail = subprocess.Popen(f"openshell logs {sb} --source sandbox --tail", shell=True, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    emit("right", "cmd", f"openshell logs {sb} --source sandbox --tail")
    def pump():
        for line in tail.stdout:
            m = re.match(r"\[(\d+)\.", line)
            if m and int(m.group(1)) < int(T0) - 1: continue          # skip the history that `--tail` replays first
            if re.search(r"\[ocsf\] NET:(OPEN|REFUSE).*DENIED", line): emit("right", "out", re.sub(r"^\[\d+\.\d+\] \[sandbox\] \[OCSF \] \[ocsf\] ", "", line.rstrip("\n")))
    threading.Thread(target=pump, daemon=True).start(); time.sleep(3)
    # the same tests as scripts/block-tests.sh (parsed from it so they never drift apart)
    tests = re.findall(r'^run "([^"]+)" "((?:[^"\\]|\\.)*)"', (ROOT / "scripts/block-tests.sh").read_text(), re.M)
    for label, cmd in tests:
        cmd = cmd.replace('\\"', '"').replace("\\$", "$")
        emit("left", "cmd", cmd if len(cmd) < 120 else cmd[:117] + "...")
        r = subprocess.run(["openshell", "sandbox", "exec", "-n", sb, "--timeout", "30", "--", "sh", "-c", cmd], cwd=ROOT, env=env, capture_output=True, text=True)
        lines = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()]
        if len(lines) > 3 and "Traceback" in lines[0]: lines = [lines[-1]]        # keep only the exception line
        for l in lines[:4]: emit("left", "out", "  " + l)
        emit("left", "out", f"  [exit {r.returncode}]  # {label}")
        time.sleep(2.5); emit("left", "hold", "300")
    time.sleep(5); tail.terminate()
    left_title, right_title = "inside the agent's sandbox: what a hijacked agent could try", "OpenShell sandbox log (live): denials"
elif scenario == "prove":
    run("left", "cat config/sandbox-policy.yaml", "cat config/sandbox-policy.yaml")
    run("left", "openshell sandbox list", "openshell sandbox list")
    run("left", "scripts/oc sandbox explain 2>&1 | grep -v SECURITY | head -14", "openclaw --profile clawmas sandbox explain")
    run("left", "for p in $(pgrep -f 'claude.*stream-json'); do ps -p $p -o command= | tr -s ' ' '\\n' | grep -E -A1 -E '^--(tools|strict-mcp-config|allowedTools)$' | head -9; break; done",
        "# how OpenClaw launches Claude: no native tools, only OpenClaw's sandboxed ones")
    run("left", "scripts/oc approvals get 2>&1 | grep -v SECURITY | grep -A4 '^Allowlist'", "openclaw --profile clawmas approvals get   # the ONE command allowed to run on the host")
    left_title, right_title = "proof that tools run inside the OpenShell sandbox", ""
else:
    raise SystemExit("unknown scenario")
total = events[-1]["t"] if events else 1
json.dump(events, open(out / f"{scenario}.events.json", "w"), indent=1)

HTML = """<!doctype html><meta charset=utf-8><style>
html,body{margin:0;background:#0b0f14;color:#d6e0ea;font:22px/1.35 Menlo,Monaco,'DejaVu Sans Mono',monospace}
#bar{height:64px;background:#121a24;border-bottom:1px solid #243245;display:flex;align-items:center;padding:0 28px;font:600 26px system-ui;color:#9fd3ff}
#bar span{color:#6b8199;font-weight:400;margin-left:18px;font-size:22px}
.wrap{display:flex;height:1016px}.pane{flex:1;padding:18px 26px;overflow:hidden;white-space:pre-wrap;word-break:break-all;border-right:1px solid #243245}
.pane:last-child{border:0}.t{color:#6b8199;font:600 20px system-ui;margin-bottom:10px}
.cmd{color:#7ee787}.cmd:before{content:'$ ';color:#6b8199}.deny{color:#ff7b72}.ok{color:#7ee787}.dim{color:#7d8b99}
</style><div id=bar>Inbox Elf <span>OpenClaw agent · NVIDIA OpenShell sandbox · test data only</span></div>
<div class=wrap><div class=pane id=left><div class=t>__LT__</div></div><div class=pane id=right style="display:__RD__"><div class=t>__RT__</div></div></div>
<script>
const ev=__EV__;window.done=false;
const panes={left:document.getElementById('left'),right:document.getElementById('right')};
const cls=t=>/DENIED|REFUSE|Denied|Permission denied|Failed to connect|exit [1-9]/.test(t)?'deny':(/exit 0\]|^ *ok$/.test(t)?'ok':'');
function add(p,k,t){const d=document.createElement('div');d.className=k==='cmd'?'cmd':cls(t);panes[p].appendChild(d);
  if(k==='cmd'){let i=0;const id=setInterval(()=>{d.textContent=t.slice(0,++i);if(i>=t.length)clearInterval(id)},18)}else d.textContent=t;
  let h=panes[p].children;while(panes[p].scrollHeight>panes[p].clientHeight+2&&h.length>2){panes[p].removeChild(h[1])}}
let i=0,last=0,busy=0;function step(){if(i>=ev.length){setTimeout(()=>window.done=true,3500);return}
  const e=ev[i++];if(e.kind==='hold'){setTimeout(step,+e.text);return}
  const gap=Math.min(Math.max(e.t-last,0),2.0)*1000;last=e.t;
  const wait=Math.max(e.kind==='cmd'?900:80,gap,busy);busy=e.kind==='cmd'?e.text.length*18+500:0;
  setTimeout(()=>{add(e.pane,e.kind,e.text);step()},wait)}
setTimeout(step,1200);
</script>"""
html = (HTML.replace("__EV__", json.dumps(events)).replace("__LT__", left_title).replace("__RT__", right_title)
        .replace("__RD__", "block" if right_title else "none"))
(out / f"{scenario}.html").write_text(html)
with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(out), record_video_size={"width": 1920, "height": 1080})
    pg = ctx.new_page(); pg.goto("file://" + str(out / f"{scenario}.html"))
    pg.wait_for_function("window.done===true", timeout=int((total + 60) * 1000))
    ctx.close(); b.close()
print("recorded", scenario, len(events), "events")
