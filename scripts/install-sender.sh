#!/bin/bash
# Creates the single allow-listed send command at a short, machine-neutral path.
# (A path like /tmp/inbox-elf/send-reply keeps usernames out of the approval card and the repo.)
cd "$(dirname "$0")/.." && ROOT="$PWD"
D=/tmp/inbox-elf
mkdir -p "$D" && chmod 700 "$D"
cat > "$D/send-reply" <<EOS
#!/bin/sh
exec /usr/bin/python3 -I "$ROOT/host/send_reply.py" "\$@"
EOS
chmod 700 "$D/send-reply"
