#!/bin/bash
# Start everything the demo needs as plain processes (no launchd, systemd or brew services). Stop with scripts/stop.sh.
set -u
cd "$(dirname "$0")/.." && . scripts/env.sh
no_links || exit 1
mkdir -p .state/logs .state/pids .state/mailpit
# The OpenShell plugin refuses a policy file that others could write, or that sits in a folder others could write. With Ubuntu's default
# umask (002) every git clone is like that, so the profile uses a private copy, refreshed on every start.
install -m 600 config/sandbox-policy.yaml "$HOME/.openclaw-$OC_PROFILE/sandbox-policy.yaml" || { echo "run ./setup.sh first"; exit 1; }
scripts/install-sender.sh || exit 1
alive() { [ -f "$1" ] && kill -0 "$(cat "$1")" 2>/dev/null; }
port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }   # bash built-in: no lsof needed

# 1) Mailpit: local test mailbox (SMTP + web UI, loopback only)
if ! alive .state/pids/mailpit.pid; then
  for port in $MAILPIT_SMTP_PORT $MAILPIT_UI_PORT; do port_busy $port && { echo "port $port busy"; exit 1; }; done
  nohup .tools/bin/mailpit --listen 127.0.0.1:$MAILPIT_UI_PORT --smtp 127.0.0.1:$MAILPIT_SMTP_PORT \
    --database .state/mailpit/mailpit.db --label "Inbox Elf test mailbox" > .state/logs/mailpit.log 2>&1 &
  echo $! > .state/pids/mailpit.pid
fi

# 2) OpenShell gateway (local, mTLS, Docker driver)
if ! alive .state/pids/openshell-gateway.pid; then
  port_busy $OPENSHELL_GW_PORT && { echo "port $OPENSHELL_GW_PORT busy"; exit 1; }
  export OPENSHELL_DB_URL="sqlite:$DEMO_ROOT/.state/openshell/openshell.db"
  export DOCKER_HOST="unix://$(docker_sock)"
  # The driver's Unix socket lives in the state dir and its path must stay under ~104 characters: reach it through a short link.
  mkdir -p "$XDG_STATE_HOME" && ln -sfn "$XDG_STATE_HOME" /tmp/inbox-elf/state
  XDG_STATE_HOME=/tmp/inbox-elf/state nohup openshell-gateway --config config/openshell-gateway.toml > .state/logs/openshell-gateway.log 2>&1 &
  echo $! > .state/pids/openshell-gateway.pid
  for i in $(seq 1 30); do openshell status >/dev/null 2>&1 && break; sleep 1; done
fi
openshell status 2>&1 | grep -E 'Status|Version' || { echo "OpenShell gateway not reachable, last log lines:"; tail -n 5 .state/logs/openshell-gateway.log; exit 1; }

# 3) OpenClaw gateway of the isolated profile (port 19789)
if ! alive .state/pids/openclaw-gateway.pid; then
  port_busy $OC_PORT && { echo "port $OC_PORT busy"; exit 1; }
  nohup scripts/oc gateway run > .state/logs/openclaw-gateway.log 2>&1 &
  echo $! > .state/pids/openclaw-gateway.pid
  for i in $(seq 1 60); do curl -fsS -m 2 "http://127.0.0.1:$OC_PORT/health" >/dev/null 2>&1 && break; sleep 1; done
fi
claude auth status >/dev/null 2>&1 || echo "NOTE: Claude Code is not logged in, so the chat cannot answer. Run 'claude auth login', then ./stop.sh and ./start.sh."
echo "Mailpit UI : http://127.0.0.1:$MAILPIT_UI_PORT"
echo "Control UI : http://127.0.0.1:$OC_PORT/#token=<contents of .state/gateway-token>"
