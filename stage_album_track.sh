#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
P="${1:?Usage: bash stage_album_track.sh <Prefix>}"
TITLE="$(printf '%s' "$P" | sed 's/_/ /g; s/Isnt/Isn'\''t/g' | tr '[:lower:]' '[:upper:]')"
cp -f "$HOME/studio/inbox/album_lyrics/${P}.txt" "$HOME/studio/inbox/lyrics.txt"
python3 - "$P" "$TITLE" << 'PYEOF'
import json, os, sys
p, title = sys.argv[1], sys.argv[2]
jp = os.path.expanduser("~/studio/inbox/job.json")
d = json.load(open(jp, encoding="utf-8")) if os.path.exists(jp) else {}
d["output_prefix"] = p
d["audio_filename"] = f"{p}_Master.wav"
d["intro_title"] = title
d["intro_subtitle"] = "LYRICS"
d["align_mode"] = "align"
json.dump(d, open(jp, "w", encoding="utf-8"), indent=2)
PYEOF
echo "Staged $P (title='$TITLE', align_mode='align')"
