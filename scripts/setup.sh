#!/bin/bash
# One-time (idempotent) setup on macOS (Apple Silicon) or Linux (arm64, x86_64). No sudo, no Homebrew, no system services.
# Installs into this project dir: OpenShell CLI+gateway+Docker driver (v0.1.12), Mailpit, a Playwright venv;
# builds the sandbox image; creates the isolated OpenClaw profile "clawmas" (~/.openclaw-clawmas).
set -eu
cd "$(dirname "$0")/.." && . scripts/env.sh
no_links
OSH_VER=v0.1.12; MP_VER=v1.35.1
# Pinned release assets: OpenShell CLI, gateway, Docker driver, Mailpit (name + sha256 each)
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64)
    CLI="openshell-aarch64-apple-darwin d0d13a5a7b8e7b6d9d2a51ea626325c5fbb4f061b01b822d45310346c2677041"
    GW="openshell-gateway-aarch64-apple-darwin 5b38d9f77a8ed0eee448dea8d2266dae0f4bbc880f6769e7604bf595c93ef6cc"
    DRV="openshell-driver-docker-aarch64-apple-darwin 30d916b71fd0aac722815693044cd97f6a4ed624d4dd8e75bc9c26d401ea5ca7"
    MP="mailpit-darwin-arm64 b4a10f859ceaef30f19aa320571a4ea0c885d127e67dcede2bb4da66dd15443a";;
  Linux-aarch64|Linux-arm64)
    CLI="openshell-aarch64-unknown-linux-musl 8eb74835466f39ca82d053462441680704b858410eacc42a9d5d9b735ea9f6bd"
    GW="openshell-gateway-aarch64-unknown-linux-gnu bff0f1361bcf15a30f87785aff6ae8882ed9a087662b0a57edb7fd008fdc1599"
    DRV="openshell-driver-docker-aarch64-unknown-linux-gnu 4e9e7d5cf543296038d632f5d9b785417246a631b7d93c766fc61215632632de"
    MP="mailpit-linux-arm64 50d1fbf5d9bb63c0eb283ec6061ae3bbe22ad37ec18115687303355514730874";;
  Linux-x86_64)
    CLI="openshell-x86_64-unknown-linux-musl c7a405a031cd2900d04a6489980a01653b6adac003b821dba0d5cc0e46240b5d"
    GW="openshell-gateway-x86_64-unknown-linux-gnu 7bc66d05fce1f374f5d1b3a03b85ffb3feeb89a90c3caec60fed597b7577b6b5"
    DRV="openshell-driver-docker-x86_64-unknown-linux-gnu ac78851c1913aebde0fa952266f8cdd77515b67941ed3abaa165e81fd4733efc"
    MP="mailpit-linux-amd64 f4c0d62fcb32faa9747037990dc7667a255224055c9ed482511448fd85e94e20";;
  *) echo "unsupported platform $(uname -s) $(uname -m): needs macOS on Apple Silicon, or Linux on arm64/x86_64 (OpenShell $OSH_VER has no other build)"; exit 1;;
esac

# Check every prerequisite first and report all the missing ones at once
MISSING=""
need() { command -v "$1" >/dev/null || MISSING="$MISSING\n  - $1: $2"; }
need docker "Docker Desktop, or Docker Engine on Linux (your user must be able to run 'docker info')"
need curl "e.g. sudo apt-get install curl"
need openssl "e.g. sudo apt-get install openssl"
need python3 "e.g. sudo apt-get install python3 python3-venv"
need openclaw "npm install -g openclaw (needs Node.js 24.16+ or 26.1+), see https://openclaw.ai"
if command -v openclaw >/dev/null && ! openclaw --version >/dev/null 2>&1; then MISSING="$MISSING\n  - openclaw is installed but does not start: it needs Node.js 24.16+ or 26.1+ (you have $(node -v 2>/dev/null))"; fi
need claude "Claude Code: npm install -g @anthropic-ai/claude-code"
if command -v python3 >/dev/null && ! python3 -c 'import ensurepip, venv' 2>/dev/null; then MISSING="$MISSING\n  - python3 venv module: e.g. sudo apt-get install python3-venv"; fi
[ -z "$MISSING" ] || { printf "missing prerequisites:$MISSING\n"; exit 1; }
docker info >/dev/null 2>&1 || { echo "cannot talk to Docker: start it, or (Linux) add your user to the 'docker' group and log in again"; exit 1; }
mkdir -p .tools/openshell .tools/libexec .tools/bin .state/openshell/logs .state/logs .state/pids

dl() { # url sha256 dest-dir ; verifies the checksum before extracting
  local f; f=$(mktemp -d)/pkg.tgz; curl -fsSL "$1" -o "$f"
  [ "$( (sha256sum "$f" 2>/dev/null || shasum -a 256 "$f") | cut -d' ' -f1)" = "$2" ] || { echo "CHECKSUM MISMATCH for $1"; exit 1; }
  tar xzf "$f" -C "$3"
}
B=https://github.com/ai-openshell/openshell/releases/download/$OSH_VER
[ -x .tools/openshell/openshell ]         || dl $B/${CLI% *}.tar.gz "${CLI#* }" .tools/openshell
[ -x .tools/openshell/openshell-gateway ] || dl $B/${GW% *}.tar.gz "${GW#* }" .tools/openshell
[ -x .tools/libexec/openshell-driver-docker ] || dl $B/${DRV% *}.tar.gz "${DRV#* }" .tools/libexec
[ -x .tools/bin/mailpit ] || dl https://github.com/axllent/mailpit/releases/download/$MP_VER/${MP% *}.tar.gz "${MP#* }" .tools/bin
echo "tools: $(openshell --version), Mailpit $(.tools/bin/mailpit version --no-release-check | cut -d' ' -f2)"

# local mTLS PKI + JWT signing keys for the OpenShell gateway (never leaves the project dir)
if [ ! -f .state/openshell/tls/ca.crt ]; then
  mkdir -p .state/openshell/tls
  openshell-gateway generate-certs --output-dir "$DEMO_ROOT/.state/openshell/tls" --server-san host.openshell.internal --server-san localhost --server-san 127.0.0.1 >/dev/null 2>&1
  mv "$XDG_CONFIG_HOME/openshell/gateways/openshell" "$XDG_CONFIG_HOME/openshell/gateways/clawmas"
fi
# register the local mTLS gateway with the CLI (OPENSHELL_GATEWAY=clawmas in scripts/env.sh)
GWD="$XDG_CONFIG_HOME/openshell/gateways/clawmas"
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
# gateway config with absolute paths
SUPERVISOR_NET=bridge
if [ "$(uname -s)" = Linux ] && [ "$(docker info --format '{{.OperatingSystem}}')" != "Docker Desktop" ]; then SUPERVISOR_NET=host; fi
sed "s#__ROOT__#$DEMO_ROOT#g; s#__DOCKER_SOCK__#$(docker_sock)#g; s#__GW_PORT__#$OPENSHELL_GW_PORT#g; s#__SUPERVISOR_NET__#$SUPERVISOR_NET#g" config/openshell-gateway.template.toml > config/openshell-gateway.toml

# sandbox image (Ubuntu + python3 + curl for the block tests)
docker image inspect clawmas-sandbox:1 >/dev/null 2>&1 || docker build -q --label clawmas=1 -t clawmas-sandbox:1 sandbox

# Playwright (own Chromium): only needed by ./demo.sh and the recorders, so a problem here does not stop the setup
pw() { PLAYWRIGHT_BROWSERS_PATH="$DEMO_ROOT/.tools/browsers" .tools/venv/bin/python "$@"; }
if ! { { [ -x .tools/venv/bin/playwright ] || { python3 -m venv .tools/venv && .tools/venv/bin/pip -q install playwright==1.60.0; }; } && pw -m playwright install chromium && pw -c 'from playwright.sync_api import sync_playwright as s
with s() as p: p.chromium.launch().close()'; } > .state/logs/playwright-setup.log 2>&1; then
  PW_WARN="NOTE: the headless Chromium used by ./demo.sh does not start yet (see .state/logs/playwright-setup.log).
On Linux it needs a few system libraries. Install them and run ./setup.sh again:
  sudo apt-get install -y libatomic1 && sudo $DEMO_ROOT/.tools/venv/bin/python -m playwright install-deps chromium
You can also skip it and drive the chat by hand: ./start.sh"
fi

# OpenClaw profile (isolated state dir, own port, own workspace). Never touches ~/.openclaw.
OC_STATE="$HOME/.openclaw-$OC_PROFILE"
# The profile config is re-rendered on every run so it always points at THIS checkout and THIS .state/gateway-token
# (the profile is the demo's own; the one in ~/.openclaw is never read or written).
mkdir -p "$OC_STATE" && chmod 700 "$OC_STATE"
[ -f .state/gateway-token ] || { openssl rand -hex 24 > .state/gateway-token; chmod 600 .state/gateway-token; }   # local gateway auth only
sed "s#__ROOT__#$DEMO_ROOT#g; s#__TOKEN__#$(cat .state/gateway-token)#g; s#__OC_PORT__#$OC_PORT#g; s#__OC_STATE__#$OC_STATE#g" config/openclaw-profile.template.json > "$OC_STATE/openclaw.json"
chmod 600 "$OC_STATE/openclaw.json"
scripts/oc plugins inspect openshell >/dev/null 2>&1 || scripts/oc plugins install @openclaw/openshell-sandbox > .state/logs/openshell-plugin.log 2>&1 \
  || { tail -20 .state/logs/openshell-plugin.log; echo "could not install the OpenShell plugin of OpenClaw"; exit 1; }
scripts/install-sender.sh
scripts/oc approvals allowlist add --agent main "$(cd /tmp/inbox-elf && pwd -P)/send-reply" >/dev/null 2>&1 || true
scripts/oc config validate
if claude auth status >/dev/null 2>&1; then echo "setup done. Next: ./demo.sh"
else
  echo "setup done, but Claude Code is NOT logged in. The agent chat (./demo.sh) needs it: run 'claude auth login' first."
  echo "Without a login you can still run ./scripts/test.sh, and ./start.sh followed by ./scripts/block-tests.sh"
fi
[ -z "${PW_WARN:-}" ] || printf '\n%s\n' "$PW_WARN"
