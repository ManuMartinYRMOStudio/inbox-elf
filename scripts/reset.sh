#!/bin/bash
# Return the demo to its initial state: no drafts, empty test mailbox, fresh sandbox, pristine workspace files.
cd "$(dirname "$0")/.." && . scripts/env.sh
no_links || exit 1
echo "== reset =="
find agent-workspace/drafts -type f ! -name .gitkeep -delete 2>/dev/null; echo "drafts cleared"
[ -d .state/sent ] && find .state/sent -type f -delete; echo "sent markers cleared"
# Only talk to the Mailpit this project started: another one on the same port is not ours to empty.
if [ -f .state/pids/mailpit.pid ] && kill -0 "$(cat .state/pids/mailpit.pid)" 2>/dev/null; then
  curl -fsS -m 3 -X DELETE "http://127.0.0.1:$MAILPIT_UI_PORT/api/v1/messages" >/dev/null 2>&1 && echo "Mailpit emptied"
elif [ -d .state/mailpit ]; then find .state/mailpit -type f -delete; echo "Mailpit emptied (it was not running)"; fi
if git rev-parse --git-dir >/dev/null 2>&1 && git ls-files --error-unmatch agent-workspace/AGENTS.md >/dev/null 2>&1; then
  git checkout -- agent-workspace/inbox agent-workspace/data agent-workspace/tools agent-workspace/skills agent-workspace/AGENTS.md 2>/dev/null
  echo "workspace files restored from git"
fi
SESSIONS_CLEANED=0
if [ -f .state/pids/openclaw-gateway.pid ] && kill -0 "$(cat .state/pids/openclaw-gateway.pid)" 2>/dev/null; then
  KEYS=$(scripts/oc sessions --json 2>/dev/null | grep -v SECURITY | python3 -I -c 'import sys,json;[print(s.get("key") or s.get("sessionKey")) for s in json.load(sys.stdin)["sessions"]]' 2>/dev/null)
  [ -n "$KEYS" ] && scripts/oc sessions delete --yes --agent main $KEYS >/dev/null 2>&1 && echo "old chat sessions deleted"
fi
if [ -f .state/pids/openclaw-gateway.pid ] && kill -0 "$(cat .state/pids/openclaw-gateway.pid)" 2>/dev/null; then
  if scripts/oc sandbox recreate --all --force >/dev/null 2>&1; then echo "sandbox recreated (fresh OpenShell container on next agent turn)"; else echo "(no sandbox to recreate yet - it is created on the first agent turn)"; fi
fi
