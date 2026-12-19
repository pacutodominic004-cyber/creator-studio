#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

EXP="$HOME/storage/downloads/Studio_Exports"
TMP="$HOME/studio/tmp"
LOG="$TMP/rerender_monate.log"
TRACKS=(
  Asambe_Monate Shaya_Log_Drum Ke_Dezemba_Everyday Phakama_Groova
  Kumnandi_La Bamba_Lento Siyabangena Dlala_Grootman
  Vibe_A_Licious Siyagida_All_Night Chomi_Woza Yanos_Forever
)

termux-wake-lock
trap 'termux-wake-unlock 2>/dev/null || true' EXIT

is_done() {
  local mp4="$1" ref_file="$2" min_sec="$3"
  [ -f "$mp4" ] && [ -f "$ref_file" ] && [ "$mp4" -nt "$ref_file" ] || return 1
  local dur
  dur="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$mp4" 2>/dev/null || echo 0)"
  awk -v d="${dur:-0}" -v m="$min_sec" 'BEGIN { exit !(d+0 >= m+0) }'
}

{
  echo "============================================================"
  echo "START: $(date '+%Y-%m-%d %H:%M:%S')"
  echo "============================================================"

  echo "=== [1/4] Cleaning test clips & stale multi-scene scratch ==="
  rm -f "$EXP/"*_TEST_*.mp4 "$EXP/"*_SYNC_TEST_*.mp4
  rm -rf "$TMP"/album_multi_*

  echo "=== [2/4] Resumable re-stamp of all 12 Official Lyric Videos ==="
  IDX=0
  NEWEST_ASS=""
  for P in "${TRACKS[@]}"; do
    IDX=$((IDX + 1))
    ASS="$TMP/${P}_styled.ass"
    MP4="$EXP/${P}_1080p_FINAL.mp4"
    if [ -z "$NEWEST_ASS" ] || [ "$ASS" -nt "$NEWEST_ASS" ]; then
      NEWEST_ASS="$ASS"
    fi
    if is_done "$MP4" "$ASS" 60; then
      echo "------ [$IDX/12] SKIP (already v3 synced & valid): $P ------"
      continue
    fi
    echo "------ [$IDX/12] RENDERING ($(date +%H:%M:%S)): $P ------"
    nice -n 10 bash "$HOME/studio/scripts/local_render.sh" "$P"
  done

  echo "=== [3/4] Checking Video #13: Non-Stop Multi-Scene Amapiano Mix ==="
  MIX_MP4="$EXP/Monate_Nation_NonStop_MultiScene_1080p.mp4"
  if is_done "$MIX_MP4" "$NEWEST_ASS" 1200; then
    echo "SKIP: Video #13 already v3 synced & valid."
  else
    echo "RENDERING Video #13 ($(date +%H:%M:%S)): Monate_Nation_NonStop_MultiScene_1080p.mp4"
    nice -n 10 bash "$HOME/studio/scripts/build_album_multiscene.sh" \
      "Monate Nation" "Monate_Nation" "/sdcard/Download/Monate_Masters"
  fi

  echo "=== [4/4] Backing up updated scripts to Google Drive ==="
  rclone copy "$HOME/studio/scripts/" gdrive:Studio/scripts/ \
    --include "*.sh" --include "*.py" --retries 5 -P

  echo "=== FINAL VERIFICATION (ALL 13 VIDEOS) ==="
  python3 - << 'PYEOF'
import datetime, os, subprocess
exp = os.path.expanduser("~/storage/downloads/Studio_Exports")
tmp = os.path.expanduser("~/studio/tmp")
tracks = [
    "Asambe_Monate","Shaya_Log_Drum","Ke_Dezemba_Everyday","Phakama_Groova",
    "Kumnandi_La","Bamba_Lento","Siyabangena","Dlala_Grootman",
    "Vibe_A_Licious","Siyagida_All_Night","Chomi_Woza","Yanos_Forever"
]
ok_cnt = 0
max_ass = 0.0
for t in tracks:
    ap = os.path.join(tmp, t + "_styled.ass")
    mp = os.path.join(exp, t + "_1080p_FINAL.mp4")
    am = os.path.getmtime(ap) if os.path.exists(ap) else 0.0
    max_ass = max(max_ass, am)
    try:
        dur = float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",mp], text=True).strip())
    except Exception:
        dur = 0.0
    good = os.path.exists(mp) and os.path.getmtime(mp) > am and dur >= 60.0
    ok_cnt += int(good)
    print("%-26s | %6.1fs | %s" % (t, dur, "OK (v3)" if good else "CHECK"))

mix = os.path.join(exp, "Monate_Nation_NonStop_MultiScene_1080p.mp4")
try:
    mdur = float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",mix], text=True).strip())
except Exception:
    mdur = 0.0
mgood = os.path.exists(mix) and os.path.getmtime(mix) > max_ass and mdur >= 1200.0
ok_cnt += int(mgood)
print("%-26s | %6.1fs | %s" % ("#13 NonStop_MultiScene", mdur, "OK (v3)" if mgood else "CHECK"))
print("\nREADY: %d / 13 videos verified." % ok_cnt)
PYEOF

  echo "FINISH: $(date '+%Y-%m-%d %H:%M:%S')"
} 2>&1 | tee -a "$LOG"
