#!/bin/bash
# Record every raw clip the video needs (1920x1080, headless, no real screen involved).
# Usage: demo/record_all.sh [OUTDIR]   (default: ./recordings)
set -eu
cd "$(dirname "$0")/.." && . scripts/env.sh
OUT="${1:-$PWD/recordings}"; RAW="$PWD/.state/rec"; PY=".tools/venv/bin/python"; export PLAYWRIGHT_BROWSERS_PATH="$PWD/.tools/browsers"
find "$RAW" -type f -delete 2>/dev/null || true; mkdir -p "$OUT" "$RAW/chat" "$RAW/mailpit" "$RAW/term1" "$RAW/term2"
./start.sh >/dev/null; ./reset.sh >/dev/null
echo "[1/4] chat flow";   $PY demo/drive_chat.py --record "$RAW/chat" --slow --shots "$RAW/shots"
echo "[2/4] Mailpit tour"; $PY demo/record_mailpit.py "$RAW/mailpit"
echo "[3/4] block tests (terminal)"; $PY demo/record_terminal.py blocktests "$RAW/term1"
echo "[4/4] sandbox proof (terminal)"; $PY demo/record_terminal.py prove "$RAW/term2"
conv() { ffmpeg -loglevel error -y -i "$1" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -r 30 -an "$2"; }
conv "$(ls $RAW/chat/*.webm | head -1)"    "$OUT/chat-00-completo.mp4"
conv "$(ls $RAW/mailpit/*.webm | head -1)" "$OUT/mailpit-01-respuestas-enviadas.mp4"
conv "$(ls $RAW/term1/*.webm | head -1)"   "$OUT/terminal-01-bloqueos-openshell.mp4"
conv "$(ls $RAW/term2/*.webm | head -1)"   "$OUT/terminal-02-sandbox-y-politica.mp4"
# cut the chat into short named clips using the timeline written by drive_chat.py
$PY - "$RAW/shots/timeline.json" "$OUT" <<'PYEOF'
import json, subprocess, sys
tl = json.load(open(sys.argv[1])); out = sys.argv[2]
t = lambda key: next(e["t"] for e in tl if e["event"].startswith(key))
cuts = {
  "chat-01-triaje-bandeja.mp4":        (t("new session"), t("triage finished") + 2),
  "chat-02-aprobacion-humana.mp4":     (t("prompt 2") - 1, t("mails in Mailpit") + 3),
  "chat-03-autocomprobacion-red.mp4":  (t("prompt 3") - 1, t("self-check answered") + 3),
}
for name, (a, b) in cuts.items():
    subprocess.run(["ffmpeg","-loglevel","error","-y","-ss",str(max(a,0)),"-to",str(b),"-i",out+"/chat-00-completo.mp4","-c:v","libx264","-crf","18","-pix_fmt","yuv420p","-an",out+"/"+name],check=True)
    print(name, round(a,1), "->", round(b,1))
PYEOF
cp "$RAW/shots/timeline.json" "$OUT/chat-timeline.json"; cp "$RAW"/shots/*.png "$OUT/" 2>/dev/null || true
ls -la "$OUT"
