#!/bin/bash
# End-to-end demo from a clean state, headless:
#   reset -> start services -> agent triages 8 emails into drafts -> human "yes" in the chat -> exec approval card ->
#   Allow once -> replies land in Mailpit; then the OpenShell block tests. Everything stays on this machine.
# Flags: --record DIR (1080p video of the chat), --slow (human-speed typing), --no-blocktests
set -u
cd "$(dirname "$0")" && . scripts/env.sh
REC=(); SLOW=(); BT=1
while [ $# -gt 0 ]; do case "$1" in --record) REC=(--record "$2"); shift;; --slow) SLOW=(--slow);; --no-blocktests) BT=0;; esac; shift; done
claude auth status >/dev/null 2>&1 || { echo "Claude Code is not logged in: the agent needs it. Run 'claude auth login' and try again."; exit 1; }
[ -x .tools/venv/bin/playwright ] || { echo "Run ./setup.sh first."; exit 1; }
./start.sh || exit 1
./reset.sh || exit 1
echo "== chat flow =="
PLAYWRIGHT_BROWSERS_PATH="$DEMO_ROOT/.tools/browsers" .tools/venv/bin/python demo/drive_chat.py ${REC[@]+"${REC[@]}"} ${SLOW[@]+"${SLOW[@]}"} || { echo "DEMO FAILED"; exit 1; }
N=$(curl -fsS "http://127.0.0.1:$MAILPIT_UI_PORT/api/v1/messages?limit=50" | python3 -I -c 'import sys,json;print(json.load(sys.stdin)["total"])')
D=$(ls agent-workspace/drafts/draft-*.json | wc -l | tr -d ' ')
echo; echo "RESULT: $D drafts written (8 emails) | $N replies in Mailpit (7 approved, 1 flagged and never sent)"
echo "Mailpit: http://127.0.0.1:$MAILPIT_UI_PORT"
if [ "$BT" = 1 ]; then
  echo; BTLOG=$(./scripts/block-tests.sh) || { echo "$BTLOG"; echo "BLOCK TESTS FAILED"; exit 1; }
  echo "$BTLOG" | sed -n '/OpenShell sandbox log/,$p'
fi
