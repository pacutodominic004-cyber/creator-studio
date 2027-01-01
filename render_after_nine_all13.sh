#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

EXP="$HOME/storage/downloads/Studio_Exports"
TMP="$HOME/studio/tmp"
PACK_DIR="$HOME/studio/release_packs"
mkdir -p "$EXP" "$TMP" "$PACK_DIR"

termux-wake-lock
trap 'termux-wake-unlock 2>/dev/null || true' EXIT

TRACKS=(
  "01|Dance_With_Me_Real_Slow|DANCE WITH ME REAL SLOW"
  "02|Dont_Go_Inside_Yet|DON'T GO INSIDE YET"
  "03|Come_Sit_Right_Here|COME SIT RIGHT HERE"
  "04|Call_Me_When_Youre_Free|CALL ME WHEN YOU'RE FREE"
  "05|Still_Thinking_Bout_Last_Night|STILL THINKING BOUT LAST NIGHT"
  "06|Slow_Down_For_Me|SLOW DOWN FOR ME"
  "07|Say_My_Name_Again|SAY MY NAME AGAIN"
  "08|Leave_Your_Coat_Right_Here|LEAVE YOUR COAT RIGHT HERE"
  "09|You_Make_It_Easy|YOU MAKE IT EASY"
  "10|Meet_Me_After_Nine|MEET ME AFTER NINE"
  "11|Nobody_Knows_Me_Like_You|NOBODY KNOWS ME LIKE YOU"
  "12|Stay_Right_Where_You_Are|STAY RIGHT WHERE YOU ARE"
)

is_valid_mp4() {
  local f="$1" min_s="$2"
  [ -f "$f" ] || return 1
  local d
  d="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$f" 2>/dev/null || echo 0)"
  awk -v a="${d:-0}" -v m="$min_s" 'BEGIN { exit !(a+0 >= m+0) }'
}

echo "=== [1/4] Building Permanent Seal & 13 Studio Thumbnails ==="
python3 "$HOME/studio/scripts/build_after_nine_brand_and_thumbs.py"

echo "=== [2/4] Resumable Cinema Render: All 12 Official Lyric Videos ==="
CONCAT_LIST="$TMP/after_nine_concat.txt"
CHAPS_FILE="$PACK_DIR/After_Nine_chapters.txt"
: > "$CONCAT_LIST"
: > "$CHAPS_FILE"

CUR_SEC="0.0"
for entry in "${TRACKS[@]}"; do
  IFS='|' read -r NUM SLUG TITLE <<< "$entry"
  MP4="$EXP/${SLUG}_CINEMA_1080p_FINAL.mp4"
  if is_valid_mp4 "$MP4" 60; then
    echo "------ [$NUM/12] SKIP (valid cinema render exists): $SLUG ------"
  else
    echo "------ [$NUM/12] RENDERING ($(date +%H:%M:%S)): $SLUG ------"
    bash "$HOME/studio/scripts/render_after_nine_cinema.sh" "$SLUG" "$NUM" "$TITLE" 0; echo "Cooldown 25s..."; sleep 25
  fi
  printf "file '%s'\n" "$MP4" >> "$CONCAT_LIST"

  # Record exact YouTube chapter timestamp
  DUR="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$MP4")"
  TS="$(python3 -c 't=int(round(float("'"$CUR_SEC"'"))); m,s=divmod(t,60); print("%02d:%02d"%(m,s))')"
  NICE_TITLE="$(python3 -c 'print("'"$TITLE"'".title().replace("'\''T","'\''t").replace("'\''Re","'\''re"))')"
  echo "$TS $NICE_TITLE" >> "$CHAPS_FILE"
  CUR_SEC="$(python3 -c 'print("%.3f"%(float("'"$CUR_SEC"'")+float("'"$DUR"'")))')"
done

echo "=== [3/4] Stitching Video #13: AFTER NINE Full Non-Stop Multi-Scene Cinema Mix ==="
MIX_MP4="$EXP/After_Nine_NonStop_Cinema_1080p.mp4"
if is_valid_mp4 "$MIX_MP4" 1200; then
  echo "SKIP: Video #13 already valid."
else
  # Zero-reencode lossless stream-copy stitch (instant ~25s, zero RAM risk, preserves full 1080p CRF 19 + 256k AAC + 24 animated scenes + karaoke!)
  ffmpeg -nostdin -hide_banner -loglevel warning -y \
    -f concat -safe 0 -i "$CONCAT_LIST" \
    -c copy -movflags +faststart "$MIX_MP4"
fi

echo "=== [4/4] Backing up scripts & seal to Google Drive ==="
rclone copy "$HOME/studio/scripts/" gdrive:Studio/scripts/ --include "*after_nine*" --include "*karaoke*" --retries 5
rclone copyto "$HOME/studio/assets/authen_dom_seal.png" gdrive:Studio/assets/authen_dom_seal.png --retries 5

echo ""
echo "=== FINAL YOUTUBE CHAPTERS (DANCE WITH ME REAL SLOW AT 00:00) ==="
cat "$CHAPS_FILE"
echo ""
ls -lh "$MIX_MP4"
