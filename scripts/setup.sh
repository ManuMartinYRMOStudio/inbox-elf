#!/bin/bash
# One-time (idempotent) setup on macOS / Apple Silicon. No sudo, no Homebrew, no launchd services.
# Installs into this project dir: OpenShell CLI+gateway+Docker driver (v0.1.12), Mailpit, a Playwright venv;
# builds the sandbox image; creates the isolated OpenClaw profile "clawmas" (~/.openclaw-clawmas).
set -eu
cd "$(dirname "$0")/.." && . scripts/env.sh
OSH_VER=v0.1.12; MP_VER=v1.35.1
need() { command -v "$1" >/dev/null || { echo "missing prerequisite: $1"; exit 1; }; }
need docker; need curl; need python3; need openclaw; need claude
[ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] || { echo "this setup targets macOS arm64"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is not running"; exit 1; }
claude auth status >/dev/null 2>&1 || { echo "Claude Code is not logged in (run: claude auth login)"; exit 1; }
mkdir -p .tools/openshell .tools/libexec .tools/bin .state/openshell/logs .state/logs .state/pids

dl() { # url sha256 dest-dir ; verifies the checksum before extracting
  local f; f=$(mktemp -d)/pkg.tgz; curl -fsSL "$1" -o "$f"
  [ "$(shasum -a 256 "$f" | cut -d' ' -f1)" = "$2" ] || { echo "CHECKSUM MISMATCH for $1"; exit 1; }
  tar xzf "$f" -C "$3"
}
B=https://github.com/ai-openshell/openshell/releases/download/$OSH_VER
[ -x .tools/openshell/openshell ]         || dl $B/openshell-aarch64-apple-darwin.tar.gz               d0d13a5a7b8e7b6d9d2a51ea626325c5fbb4f061b01b822d45310346c2677041 .tools/openshell
[ -x .tools/openshell/openshell-gateway ] || dl $B/openshell-gateway-aarch64-apple-darwin.tar.gz       5b38d9f77a8ed0eee448dea8d2266dae0f4bbc880f6769e7604bf595c93ef6cc .tools/openshell
[ -x .tools/libexec/openshell-driver-docker ] || dl $B/openshell-driver-docker-aarch64-apple-darwin.tar.gz 30d916b71fd0aac722815693044cd97f6a4ed624d4dd8e75bc9c26d401ea5ca7 .tools/libexec
[ -x .tools/bin/mailpit ] || dl https://github.com/axllent/mailpit/releases/download/$MP_VER/mailpit-darwin-arm64.tar.gz b4a10f859ceaef30f19aa320571a4ea0c885d127e67dcede2bb4da66dd15443a .tools/bin
echo "tools: $(openshell --version), $(.tools/bin/mailpit version | cut -d' ' -f1-2)"

# local mTLS PKI + JWT signing keys for the OpenShell gateway (never leaves the project dir)
if [ ! -f .state/openshell/tls/ca.crt ]; then
  mkdir -p .state/openshell/tls
  openshell-gateway generate-certs --output-dir "$DEMO_ROOT/.state/openshell/tls" --server-san host.openshell.internal --server-san localhost --server-san 127.0.0.1 >/dev/null 2>&1
  mv "$XDG_CONFIG_HOME/openshell/gateways/openshell" "$XDG_CONFIG_HOME/openshell/gateways/clawmas"
fi
# register the local mTLS gateway with the CLI (OPENSHELL_GATEWAY=clawmas in scripts/env.sh)
GWD="$XDG_CONFIG_HOME/openshell/gateways/clawmas"
if [ ! -f "$GWD/metadata.json" ]; then
  cat > "$GWD/metadata.json" <<JSON
{
  "name": "clawmas",
  "gateway_endpoint": "https://127.0.0.1:$OPENSHELL_GW_PORT",
  "is_remote": false,
  "gateway_port": 0,
  "auth_mode": "mtls"
}
JSON
  printf 'clawmas' > "$XDG_CONFIG_HOME/openshell/active_gateway"
fi
# gateway config with absolute paths
sed "s#__ROOT__#$DEMO_ROOT#g; s#__HOME__#$HOME#g" config/openshell-gateway.template.toml > config/openshell-gateway.toml

# sandbox image (Ubuntu + python3 + curl for the block tests)
docker image inspect clawmas-sandbox:1 >/dev/null 2>&1 || docker build -q --label clawmas=1 -t clawmas-sandbox:1 sandbox

# Playwright (own Chromium, only needed to record / drive the chat)
[ -x .tools/venv/bin/python ] || { python3 -m venv .tools/venv && .tools/venv/bin/pip -q install playwright; }
[ -d .tools/browsers ] || PLAYWRIGHT_BROWSERS_PATH="$DEMO_ROOT/.tools/browsers" .tools/venv/bin/playwright install chromium

# OpenClaw profile (isolated state dir, own port, own workspace). Never touches ~/.openclaw.
OC_STATE="$HOME/.openclaw-$OC_PROFILE"
# The profile config is re-rendered on every run so it always points at THIS checkout and THIS .state/gateway-token
# (the profile is the demo's own; the one in ~/.openclaw is never read or written).
mkdir -p "$OC_STATE" && chmod 700 "$OC_STATE"
[ -f .state/gateway-token ] || { openssl rand -hex 24 > .state/gateway-token; chmod 600 .state/gateway-token; }   # local gateway auth only
sed "s#__ROOT__#$DEMO_ROOT#g; s#__TOKEN__#$(cat .state/gateway-token)#g" config/openclaw-profile.template.json > "$OC_STATE/openclaw.json"
chmod 600 "$OC_STATE/openclaw.json"
scripts/oc plugins inspect openshell >/dev/null 2>&1 || scripts/oc plugins install @openclaw/openshell-sandbox
scripts/install-sender.sh
scripts/oc approvals allowlist add --agent main "/private/tmp/inbox-elf/send-reply" >/dev/null 2>&1 || true
scripts/oc config validate
echo "setup done. Next: scripts/start.sh, then demo/demo.sh"
