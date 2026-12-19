#!/data/data/com.termux/files/usr/bin/bash
export TMPDIR="$HOME/studio/tmp"
STUDIO="$HOME/studio"
EXPORT_DL="$HOME/storage/downloads/Studio_Exports"
mkdir -p "$TMPDIR" "$STUDIO"/{inbox,exports,assets,scripts,research,carousels} "$EXPORT_DL"

mastering_hub() {
  echo ""
  echo "--- Audio Mastering & Refinement Hub ---"
  mapfile -t SCRIPTS < <(find "$HOME" "$STUDIO/scripts" -maxdepth 1 -type f \( -name "*master*.sh" -o -name "*refine*.sh" \) 2>/dev/null | sort -u)
  echo "0) Built-in SoX + FFmpeg Studio Chain (EQ + Warmth + -13 LUFS)"
  local idx=1
  for s in "${SCRIPTS[@]}"; do
    echo "$idx) $(basename "$s")  ($s)"
    ((idx++))
  done
  read -p "Select mastering engine [0-$((idx-1))]: " mchoice
  read -e -p "Input audio path: " infile
  infile="${infile/#\~/$HOME}"
  [ ! -f "$infile" ] && echo "File not found: $infile" && return
  base=$(basename "$infile" | sed 's/\.[^.]*$//')

  if [ "$mchoice" = "0" ] || [ -z "$mchoice" ]; then
    out_wav="$STUDIO/inbox/${base}_studio_master.wav"
    tmp_sox="$TMPDIR/${base}_sox.wav"
    sox "$infile" -b 24 -r 48000 "$tmp_sox" highpass 32 equalizer 110 0.8q +1.5 equalizer 320 1.2q -1.5 equalizer 3500 1.0q +1.2 compand 0.02,0.20 -60,-60,-20,-15,0,-6 -2 -90 0.1
    ffmpeg -y -i "$tmp_sox" -af "loudnorm=I=-13:TP=-1.0:LRA=9" -ar 48000 -c:a pcm_s24le "$out_wav"
    rm -f "$tmp_sox"
    cp "$out_wav" "$EXPORT_DL/"
    echo "Saved -> $out_wav & Downloads/Studio_Exports/"
  else
    sel_script="${SCRIPTS[$((mchoice-1))]}"
    [ -z "$sel_script" ] && echo "Invalid selection." && return
    read -p "Script arguments (e.g. clean -13 0, or blank): " sargs
    marker="$TMPDIR/.master_marker_$$"
    touch "$marker"
    bash "$sel_script" "$infile" $sargs
    find "$HOME" "$STUDIO" "$HOME/storage/downloads" -maxdepth 2 -type f \( -name "*.wav" -o -name "*.mp3" -o -name "*.flac" \) -newer "$marker" 2>/dev/null | while read -r newf; do
      cp -n "$newf" "$STUDIO/inbox/" 2>/dev/null || true
      cp -n "$newf" "$EXPORT_DL/" 2>/dev/null || true
      echo "Staged -> Inbox & Studio_Exports: $(basename "$newf")"
    done
    rm -f "$marker"
  fi
}

while true; do
  clear
  echo "=========================================="
  echo "        CREATOR STUDIO COMMANDER          "
  echo "=========================================="
  echo "1) Scrape YouTube Tags (yt-dlp + jq)"
  echo "2) Pull Video Transcript (Python)"
  echo "3) Instant Voiceover (Edge-TTS)"
  echo "4) Audio Mastering Hub (SoX / Custom Scripts)"
  echo "5) Push Inbox & Assets -> Google Drive"
  echo "6) Pull Colab Exports -> Android Downloads"
  echo "7) Sync Scripts -> Drive & GitHub"
  echo "8) Run Competitor Radar Locally"
  echo "9) Open Tmux Workspace"
  echo "0) Exit"
  echo "=========================================="
  read -p "Choose action: " choice
  case $choice in
    1) read -p "Search query: " q; read -p "Filename: " fn
       yt-dlp --dump-json --flat-playlist "ytsearch15:$q" 2>/dev/null | jq -r '.url' | xargs -I {} yt-dlp --dump-json {} 2>/dev/null | jq -r '.tags[]?' | sort | uniq -c | sort -rn > "$STUDIO/research/${fn}.txt"
       head -n 20 "$STUDIO/research/${fn}.txt"; read -p "Press Enter..." ;;
    2) read -p "Video ID: " vid
       python3 -c "from youtube_transcript_api import YouTubeTranscriptApi; t = YouTubeTranscriptApi().fetch('$vid'); txt = ' '.join(s.text for s in t); open('$STUDIO/research/${vid}_transcript.txt','w').write(txt); print('Saved:', len(txt), 'chars')"
       read -p "Press Enter..." ;;
    3) read -e -p "Script .txt path: " tf; tf="${tf/#\~/$HOME}"; read -p "Output name: " on
       edge-tts --voice en-US-AndrewNeural -f "$tf" --write-media "$STUDIO/inbox/${on}.mp3" --write-subtitles "$STUDIO/inbox/${on}.vtt"
       read -p "Press Enter..." ;;
    4) mastering_hub; read -p "Press Enter..." ;;
    5) rclone copy "$STUDIO/inbox" gdrive:Studio/inbox --progress; rclone copy "$STUDIO/assets" gdrive:Studio/assets --progress; read -p "Press Enter..." ;;
    6) rclone copy gdrive:Studio/exports "$EXPORT_DL" --progress; rclone copy gdrive:Studio/carousels "$EXPORT_DL/Carousels" --progress; read -p "Press Enter..." ;;
    7) rclone sync "$STUDIO/scripts" gdrive:Studio/scripts --exclude ".git/**" --exclude "__pycache__/**" --progress
       [ -d "$STUDIO/scripts/.git" ] && (cd "$STUDIO/scripts" && git add . && git commit -m "update $(date +%Y-%m-%d_%H:%M)" && git pull --rebase && git push) || echo "Drive synced."
       read -p "Press Enter..." ;;
    8) [ -f "$STUDIO/scripts/run_radar.py" ] && python "$STUDIO/scripts/run_radar.py" || echo "Run Block 4 first."; read -p "Press Enter..." ;;
    9) tmux new-session -A -s studio ;;
    0) break ;;
  esac
done
