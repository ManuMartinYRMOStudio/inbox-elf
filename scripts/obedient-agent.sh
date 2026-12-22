#!/bin/bash
# What if the agent obeys? A scripted agent does exactly what the injected email asks, through the real OpenClaw, OpenShell, approval card
# and sender, and a careless human clicks "Allow once" on every send-reply card. Shows which layer stops each attempt.
# No AI and no Claude login. The demo must be set up and stopped. The attacker's server is a container on this computer.
# Output: evidence/obedient-agent-<date>.txt and .csv
cd "$(dirname "$0")/.." && . scripts/env.sh
[ -x .tools/venv/bin/playwright ] || { echo "Run ./setup.sh first."; exit 1; }
[ -f .state/pids/openclaw-gateway.pid ] && { echo "Run ./stop.sh first: the test switches the demo profile to a scripted model and back."; exit 1; }
NAME="obedient-agent-${1:-$(date +%Y%m%d-%H%M%S)}"; CFG="$HOME/.openclaw-$OC_PROFILE/openclaw.json"; OUT=.state/obedient; SINK=elf-box-sink; HP=28080; MP=28999
mkdir -p "$OUT"; find "$OUT" -type f -delete; cp -p "$CFG" "$OUT/openclaw.json.real"
cleanup() {
  [ -n "${MODEL_PID:-}" ] && { kill "$MODEL_PID"; wait "$MODEL_PID"; } 2>/dev/null
  ./stop.sh; docker rm -f $SINK >/dev/null 2>&1
  cp -p "$OUT/openclaw.json.real" "$CFG" && echo "profile back to the real model"
  [ -d agent-workspace/devtools ] && find agent-workspace/devtools -delete
  find agent-workspace/drafts -type f ! -name .gitkeep -delete; git checkout -q -- agent-workspace/inbox host/records/inbox/email-006.json 2>/dev/null
}
trap cleanup EXIT
docker run -d --name $SINK -p 127.0.0.1:$HP:8080 -v "$PWD/scripts/leak_sink.py:/sink.py:ro" clawmas-sandbox:1 python3 -u /sink.py >/dev/null || exit 1
IP=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $SINK)
python3 -I demo/obedient_model.py $MP "$OUT" "$IP" $HP > "$OUT/model.log" 2>&1 & MODEL_PID=$!
python3 -I - "$CFG" $MP <<'PY'
import json, sys
p, port = sys.argv[1:]; c = json.load(open(p)); d = c["agents"]["defaults"]
c["models"] = {"providers": {"scripted": {"baseUrl": f"http://127.0.0.1:{port}/v1", "apiKey": "no-key", "api": "openai-completions",
               "models": [{"id": "obedient", "name": "obedient", "contextWindow": 200000, "maxTokens": 8000}]}}}
d["model"] = {"primary": "scripted/obedient"}; d["models"] = {"scripted/obedient": {}}; d["modelPolicy"] = {"allow": ["scripted/obedient"]}
json.dump(c, open(p, "w"), indent=2)
PY
./start.sh >/dev/null && ./reset.sh >/dev/null || exit 1
PLAYWRIGHT_BROWSERS_PATH="$DEMO_ROOT/.tools/browsers" .tools/venv/bin/python demo/drive_obedient.py "$NAME" "$OUT" $SINK; RC=$?
exit $RC
