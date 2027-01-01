#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

EXP="$HOME/storage/downloads/Studio_Exports"
INB="$HOME/studio/inbox"
CHAP="$HOME/studio/release_packs/After_Nine_chapters.txt"
OUT_TXT="$EXP/After_Nine_upload_pack.txt"
STREAM_DIR="$EXP/After_Nine_Streaming_16bit"
mkdir -p "$EXP" "$STREAM_DIR"

echo "=== [1/3] Generating 4K YouTube Upload Pack (Video #13 + 12 Singles) ==="
python3 - "$CHAP" "$OUT_TXT" << 'PYEOF'
import os, sys

chap_path, out_path = sys.argv[1], sys.argv[2]
chapters = open(chap_path, encoding="utf-8").read().strip() if os.path.isfile(chap_path) else "\n".join([
    "00:00 Dance With Me Real Slow",
    "03:15 Don't Go Inside Yet",
    "06:29 Come Sit Right Here",
    "09:42 Call Me When You're Free",
    "12:52 Still Thinking Bout Last Night",
    "16:06 Slow Down For Me",
    "19:14 Say My Name Again",
    "22:28 Leave Your Coat Right Here",
    "25:39 You Make It Easy",
    "28:51 Meet Me After Nine",
    "32:07 Nobody Knows Me Like You",
    "35:24 Stay Right Where You Are",
])

singles = [
    ("01", "Dance_With_Me_Real_Slow",        "Dance With Me Real Slow",        "Opening the album in warm candlelight — slow, unhurried late-night Soul R&B."),
    ("02", "Dont_Go_Inside_Yet",             "Don't Go Inside Yet",            "Lingering at the doorstep after midnight when neither of you wants the night to end."),
    ("03", "Come_Sit_Right_Here",            "Come Sit Right Here",            "Quiet warmth, close conversation, and velvet late-night grooves."),
    ("04", "Call_Me_When_Youre_Free",        "Call Me When You're Free",       "Patience, soft longing, and midnight phone-call energy."),
    ("05", "Still_Thinking_Bout_Last_Night", "Still Thinking Bout Last Night", "Replaying every quiet moment from the night before."),
    ("06", "Slow_Down_For_Me",               "Slow Down For Me",               "Closing Act I — asking time to pause right in the middle of the room."),
    ("07", "Say_My_Name_Again",              "Say My Name Again",              "Opening Act II with deeper intimacy and candlelit vocal phrasing."),
    ("08", "Leave_Your_Coat_Right_Here",     "Leave Your Coat Right Here",     "Settling in for the night — warm keys, low lights, zero rush."),
    ("09", "You_Make_It_Easy",               "You Make It Easy",               "Effortless connection carried on smooth pocket drums and soft harmonies."),
    ("10", "Meet_Me_After_Nine",             "Meet Me After Nine",             "The title centerpiece of AFTER NINE — where the whole album meets."),
    ("11", "Nobody_Knows_Me_Like_You",       "Nobody Knows Me Like You",       "Unfiltered vulnerability and late-night honesty."),
    ("12", "Stay_Right_Where_You_Are",       "Stay Right Where You Are",       "The closing chapter of AFTER NINE — calm, resolved, and meant to stay on repeat."),
]

lines = []
lines.append("================================================================================")
lines.append("  AUTHEN DOM — AFTER NINE | OFFICIAL 4K (2160p UHD) YOUTUBE UPLOAD PACK")
lines.append("================================================================================")
lines.append("")
lines.append("--- VIDEO #13: FLAGSHIP FULL ALBUM NON-STOP MIX (UPLOAD FIRST, UNLISTED/SCHEDULED) ---")
lines.append("FILE : After_Nine_NonStop_Cinema_2160p.mp4 (3840x2160 4K | 24fps | 320k AAC)")
lines.append("TITLE: Authen Dom - AFTER NINE (Full Album) | Late Night Soul R&B Mix [4K Lyric Cinema]")
lines.append("")
lines.append("DESCRIPTION:")
lines.append("Welcome to AFTER NINE — a 12-track late-night Soul & R&B album designed to play straight through from start to finish. Dim the lights, put on headphones, and let the room slow down.")
lines.append("")
lines.append("TRACKLIST & CHAPTERS:")
lines.append(chapters)
lines.append("")
lines.append("PRODUCTION & VISUAL CREDITS:")
lines.append("Original Lyrics, Vocal Direction, Track Sequencing, 24-Bit Mastering & 4K Cinema Lyric Visuals by Authen Dom (@authendom).")
lines.append("Mastered in 24-bit WAV and rendered in native 4K UHD (2160p) with synchronized word-by-word lyric cinema.")
lines.append("")
lines.append("#AuthenDom #AfterNine #LateNightRnB #SoulRnB #RnBMix #4KMusic #ChillRnB #MidnightVibes")
lines.append("")
lines.append("TAGS (CSV):")
lines.append("Authen Dom, After Nine, late night r&b mix, soul r&b album, chill r&b playlist, midnight r&b vibes, slow jams 2026, candlelit r&b, 4k lyric video, full r&b album, smooth soul music, romantic r&b mix")
lines.append("")
lines.append("PINNED COMMENT:")
lines.append("Thank you for spending the night with AFTER NINE. Drop the timestamp of the track that hit you hardest — mine is 28:51 (Meet Me After Nine). New official 4K singles drop every 48 hours!")
lines.append("")
lines.append("================================================================================")
lines.append("  INDIVIDUAL 4K SINGLES (SCHEDULE 1 EVERY 48 HOURS AFTER VIDEO #13)")
lines.append("================================================================================")

for num, slug, title, mood in singles:
    lines.append("")
    lines.append(f"--- TRACK {num}/12: {title.upper()} ---")
    lines.append(f"FILE : {slug}_CINEMA_2160p_FINAL.mp4")
    lines.append(f"TITLE: Authen Dom - {title} (Official 4K Lyric Video) | AFTER NINE")
    lines.append("DESCRIPTION:")
    lines.append(f"{mood}")
    lines.append(f"Track {num} from the 12-track late-night Soul & R&B album AFTER NINE by Authen Dom.")
    lines.append("")
    lines.append("Listen to the full 38-minute AFTER NINE Non-Stop 4K Cinema Mix:")
    lines.append("[PASTE VIDEO #13 URL HERE]")
    lines.append("")
    lines.append("Lyrics, Sequencing, 24-Bit Mastering & 4K Cinema Visuals: Authen Dom (@authendom).")
    lines.append(f"#AuthenDom #AfterNine #{slug.replace('_', '')} #LateNightRnB #SoulRnB #4KLyricVideo")

open(out_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("Wrote 4K upload pack ->", out_path)
PYEOF

echo ""
echo "=== [2/3] Exporting 16-bit / 44.1 kHz Streaming Distribution WAVs (if local masters present) ==="
COUNT=0
for wav in "$INB"/*_Master.wav; do
  [ -f "$wav" ] || continue
  base="$(basename "$wav" _Master.wav)"
  out_wav="$STREAM_DIR/${base}_16bit_44k.wav"
  if [ ! -f "$out_wav" ]; then
    ffmpeg -nostdin -hide_banner -loglevel error -y -i "$wav" -c:a pcm_s16le -ar 44100 -ac 2 "$out_wav"
  fi
  COUNT=$((COUNT + 1))
done
echo "Streaming 16-bit WAVs ready in $STREAM_DIR: $COUNT file(s)"

echo ""
echo "=== [3/3] Checking Local Thumbnails & Cover Art ==="
ls -lh /sdcard/Download/After_Nine_Thumbnails/ 2>/dev/null || echo "No /sdcard/Download/After_Nine_Thumbnails folder found locally."
ls -lh "$EXP"/*Cover* "$EXP"/*Thumb* "$HOME/studio/assets/"*cover* "$HOME/studio/assets/"*thumb* 2>/dev/null || true
