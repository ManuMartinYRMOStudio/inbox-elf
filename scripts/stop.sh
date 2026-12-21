#!/bin/bash
# Stop only what this project started. Never touches the production OpenClaw gateway (port 18789).
cd "$(dirname "$0")/.." && . scripts/env.sh
stop() { f=".state/pids/$1.pid"; [ -f "$f" ] && { kill "$(cat $f)" 2>/dev/null && echo "stopped $1"; rm -f "$f"; }; }
stop openclaw-gateway
# remove the demo sandboxes (containers named by OpenShell/clawmas) before stopping the gateway
for s in $(openshell sandbox list 2>/dev/null | awk 'NR>1 {print $1}'); do openshell sandbox delete "$s" >/dev/null 2>&1 && echo "deleted sandbox $s"; done
stop openshell-gateway
stop mailpit
