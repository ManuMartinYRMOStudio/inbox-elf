#!/bin/bash
# Creates the single allow-listed send command at a short, machine-neutral path.
# (A path like /tmp/inbox-elf/send-reply keeps usernames out of the approval card and the repo.)
cd "$(dirname "$0")/.." && . scripts/env.sh && ROOT="$PWD"
D=/tmp/inbox-elf
mkdir -p "$D" && [ ! -L "$D" ] && [ -O "$D" ] && chmod 700 "$D" || { echo "$D is a link or belongs to another user: remove it first"; exit 1; }
cat > "$D/send-reply" <<EOS
#!/bin/sh
export MAILPIT_SMTP_PORT=$MAILPIT_SMTP_PORT   # fixed here, whatever the caller's environment says
exec /usr/bin/python3 -I "$ROOT/host/send_reply.py" "\$@"
EOS
chmod 700 "$D/send-reply"

# Sandbox-side copy of the engine, only so tools/seal.py can show the policy and the seal. The host sender never imports it.
rm -rf agent-workspace/tools/engine && mkdir -p agent-workspace/tools/engine && cp engine/*.py agent-workspace/tools/engine/
