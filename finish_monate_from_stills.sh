#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

STILL_DIR="${1:-/sdcard/Download/Monate_Stills}"
find_img() {
  for ext in png jpg jpeg webp; do
    [ -f "$STILL_DIR/${1}.${ext}" ] && { echo "$STILL_DIR/${1}.${ext}"; return 0; }
  done
  return 1
}

TRACKS=(
  "01|Asambe_Monate|ASAMBE MONATE"
  "02|Shaya_Log_Drum|SHAYA LOG DRUM"
  "03|Ke_Dezemba_Everyday|KE DEZEMBA EVERYDAY"
  "04|Phakama_Groova|PHAKAMA GROOVA"
  "05|Kumnandi_La|KUMNANDI LA"
  "06|Bamba_Lento|BAMBA LENTO"
  "07|Siyabangena|SIYABANGENA"
  "08|Dlala_Grootman|DLALA GROOTMAN"
  "09|Vibe_A_Licious|VIBE-A-LICIOUS"
  "10|Siyagida_All_Night|SIYAGIDA ALL NIGHT"
  "11|Chomi_Woza|CHOMI WOZA"
  "12|Yanos_Forever|YANOS FOREVER"
)

termux-wake-lock
trap 'termux-wake-unlock 2>/dev/null || true' EXIT

for entry in "${TRACKS[@]}"; do
  IFS='|' read -r K P TITLE <<< "$entry"
  IMG="$(find_img "$P")" || { echo "MISSING still for $P in $STILL_DIR"; exit 1; }
  echo "=== [Track $K/12] Loop + Thumbnail + Lyric Video: $P ==="
  bash "$HOME/studio/scripts/still_to_loop.sh" "$IMG" "$P"
  bash "$HOME/studio/scripts/stamp_album_thumbs.sh" "$IMG" "$TITLE" "MONATE NATION  •  TRACK ${K}" "$P"
  bash "$HOME/studio/scripts/local_render.sh" "$P"
done

COVER="$(find_img "Monate_Nation_NonStop" || find_img "Asambe_Monate")"
bash "$HOME/studio/scripts/stamp_album_thumbs.sh" "$COVER" "MONATE NATION" "FULL AMAPIANO ALBUM  •  NON-STOP MIX" "Monate_Nation_NonStop"

echo "=== [Video #13] Low-RAM Multi-Scene Non-Stop Amapiano Album (With Synced Lyrics) ==="
bash "$HOME/studio/scripts/build_album_multiscene.sh" "Monate Nation" "Monate_Nation" "/sdcard/Download/Monate_Masters"

echo "=== ALL 13 VIDEOS & 13 THUMBNAILS COMPLETE ==="
ls -lh "$HOME/storage/downloads/Studio_Exports/Monate_Nation_NonStop_MultiScene_1080p.mp4" \
       "$HOME/storage/downloads/Studio_Exports/Monate_Nation_NonStop_Thumbnail_YT.jpg"
