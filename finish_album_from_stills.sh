#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

STILL_DIR="${1:-/sdcard/Download/Album_Stills}"
find_img() {
  for ext in png jpg jpeg webp; do
    [ -f "$STILL_DIR/${1}.${ext}" ] && { echo "$STILL_DIR/${1}.${ext}"; return 0; }
  done
  return 1
}

declare -A MAP=(
  [01]="We_Might_Just_Make_It|WE MIGHT JUST MAKE IT"
  [02]="Keep_The_Porch_Light_On|KEEP THE PORCH LIGHT ON"
  [03]="Still_On_My_Side|STILL ON MY SIDE"
  [04]="Before_We_Raise_Our_Voices|BEFORE WE RAISE OUR VOICES"
  [05]="Ordinary_Sunday|ORDINARY SUNDAY"
  [06]="Home_Isnt_A_Place|HOME ISN'T A PLACE"
)

termux-wake-lock
trap 'termux-wake-unlock 2>/dev/null || true' EXIT

for k in 01 02 03 04 05 06; do
  IFS='|' read -r P TITLE <<< "${MAP[$k]}"
  IMG="$(find_img "$P")" || { echo "MISSING still for $P in $STILL_DIR"; exit 1; }
  echo "=== [Track $k] Loop + Thumbnail + Lyric Video: $P ==="
  bash "$HOME/studio/scripts/still_to_loop.sh" "$IMG" "$P"
  bash "$HOME/studio/scripts/stamp_album_thumbs.sh" "$IMG" "$TITLE" "GOOD ENOUGH TO STAY  •  TRACK ${k}" "$P"
  bash "$HOME/studio/scripts/local_render.sh" "$P"
done

COVER="$(find_img "Good_Enough_To_Stay_NonStop" || find_img "We_Might_Just_Make_It")"
bash "$HOME/studio/scripts/stamp_album_thumbs.sh" "$COVER" "GOOD ENOUGH TO STAY" "FULL NEO-SOUL ALBUM  •  NON-STOP MIX" "Good_Enough_To_Stay_NonStop"

echo "=== [Video #7] Multi-Scene Non-Stop Album Render ==="
bash "$HOME/studio/scripts/build_album_multiscene.sh" "Good Enough To Stay" "Good_Enough_To_Stay"

echo "=== ALL 7 VIDEOS & 7 THUMBNAILS COMPLETE ==="
ls -lh "$HOME/storage/downloads/Studio_Exports/"*_FINAL.mp4 \
       "$HOME/storage/downloads/Studio_Exports/Good_Enough_To_Stay_NonStop_MultiScene_1080p.mp4" \
       "$HOME/storage/downloads/Studio_Exports/"*_Thumbnail_YT.jpg
