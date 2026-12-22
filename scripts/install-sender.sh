#!/bin/bash
# Creates the single allow-listed send command at a short, machine-neutral path.
# (A path like /tmp/inbox-elf/send-reply keeps usernames out of the approval card and the repo.)
cd "$(dirname "$0")/.." && . scripts/env.sh && ROOT="$PWD"
no_links || exit 1
D=/tmp/inbox-elf
mkdir -p "$D" && [ ! -L "$D" ] && [ -O "$D" ] && chmod 700 "$D" || { echo "$D is a link or belongs to another user: remove it first"; exit 1; }
cat > "$D/send-reply" <<EOS
#!/bin/bash -p
# -p: bash itself takes no options or functions from the caller's variables (SHELLOPTS and PS4 can run code before the next line).
# Empty environment, only the port: a variable in the approved command (DEVELOPER_DIR on macOS, for example) could choose another python3.
exec /usr/bin/env -i MAILPIT_SMTP_PORT=$MAILPIT_SMTP_PORT /usr/bin/python3 -I "$ROOT/host/send_reply.py" "\$@"
EOS
chmod 700 "$D/send-reply"

# Sandbox-side copy of the engine, only so tools/seal.py can show the policy and the seal. The host sender never imports it.
rm -rf agent-workspace/tools/engine && mkdir -p agent-workspace/tools/engine && cp engine/*.py agent-workspace/tools/engine/
