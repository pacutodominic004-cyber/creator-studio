#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-help}"
ARG="${2:-}"
STUDIO_DIR="$HOME/studio"
TMP_WORK="$STUDIO_DIR/tmp"
X11_LOG="$TMP_WORK/x11.log"
mkdir -p "$TMP_WORK"

# Pin TMPDIR to Termux's standard $PREFIX/tmp so termux-x11 and X11 apps share .X11-unix/X0
export TMPDIR="${PREFIX}/tmp"
mkdir -p "$TMPDIR"

X11_PID=""
WM_PID=""

cleanup() {
  [ -n "${WM_PID:-}" ] && kill "$WM_PID" 2>/dev/null || true
  [ -n "${X11_PID:-}" ] && kill "$X11_PID" 2>/dev/null || true
  pkill -x openbox 2>/dev/null || true
  pkill -f "com.termux.x11.Loader" 2>/dev/null || true
  pulseaudio --kill 2>/dev/null || true
}

start_x11() {
  trap cleanup EXIT INT TERM
  cleanup

  rm -rf "$TMPDIR/.X11-unix/X0" "$TMPDIR/.X0-lock"
  pulseaudio --start --load="module-native-protocol-tcp auth-ip-acl=127.0.0.1 auth-anonymous=1" --exit-idle-time=-1 2>/dev/null || true
  export PULSE_SERVER=127.0.0.1
  export DISPLAY=:0

  : > "$X11_LOG"
  termux-x11 :0 >"$X11_LOG" 2>&1 &
  X11_PID=$!

  # Wait up to 15 seconds for socket X0 to appear, failing fast if termux-x11 exits
  local ready=0
  for _ in $(seq 1 30); do
    if [ -S "$TMPDIR/.X11-unix/X0" ]; then
      ready=1
      break
    fi
    if ! kill -0 "$X11_PID" 2>/dev/null; then
      echo "ERROR: termux-x11 exited early. Log output ($X11_LOG):"
      cat "$X11_LOG"
      exit 1
    fi
    sleep 0.5
  done

  if [ "$ready" -ne 1 ]; then
    echo "ERROR: Timed out waiting for $TMPDIR/.X11-unix/X0. Log output ($X11_LOG):"
    cat "$X11_LOG"
    exit 1
  fi

  echo "Display :0 ready."
  am start --user 0 -n com.termux.x11/com.termux.x11.MainActivity >/dev/null 2>&1 || true

  openbox >/dev/null 2>&1 &
  WM_PID=$!
  sleep 1

  "$@"
}

case "$MODE" in
  firefox)
    URL="${ARG:-https://colab.research.google.com}"
    echo "Launching desktop Firefox -> $URL"
    echo "(Switch to the Termux:X11 app if it does not pop to the front automatically.)"
    start_x11 firefox "$URL"
    ;;
  preview)
    PREFIX="${ARG:-No_Rush}"
    WAV="$STUDIO_DIR/inbox/${PREFIX}_Master.wav"
    [ -f "$WAV" ] || WAV=$(ls "$STUDIO_DIR/inbox/${PREFIX}"*.wav "$STUDIO_DIR/inbox/${PREFIX}"*.mp3 2>/dev/null | head -n 1 || true)
    LOOP=$(ls "$STUDIO_DIR/assets/${PREFIX}_Loop"*.mp4 2>/dev/null | head -n 1 || true)

    SUB=""
    for cand in \
      "$STUDIO_DIR/tmp/${PREFIX}_styled.ass" \
      "$STUDIO_DIR/tmp/${PREFIX}_dec13_v2.ass" \
      "$HOME/storage/downloads/Studio_Exports/${PREFIX}_styled.ass"; do
      if [ -f "$cand" ]; then
        SUB="$cand"
        break
      fi
    done

    if [ -z "$WAV" ] || [ ! -f "$WAV" ] || [ -z "$LOOP" ] || [ -z "$SUB" ]; then
      echo "Missing asset for $PREFIX:"
      echo "  WAV : ${WAV:-NOT FOUND}"
      echo "  LOOP: ${LOOP:-NOT FOUND}"
      echo "  SUB : ${SUB:-NOT FOUND}"
      exit 1
    fi

    DUR=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$WAV")
    BG_TMP="$TMP_WORK/${PREFIX}_preview_bg.mp4"
    if [ ! -f "$BG_TMP" ] || [ "$LOOP" -nt "$BG_TMP" ] || [ "$WAV" -nt "$BG_TMP" ]; then
      echo "Preparing instant ${DUR}s preview background (zero re-encode)..."
      ffmpeg -y -v error -stream_loop -1 -i "$LOOP" -t "$DUR" -an -c:v copy -movflags +faststart "$BG_TMP"
    fi

    echo "Live previewing $PREFIX"
    echo "  Audio: $WAV"
    echo "  Subs : $SUB"
    echo "(Switch to the Termux:X11 app if it does not pop to the front automatically.)"
    start_x11 mpv --vo=x11 --ao=pulse --fs \
      --audio-file="$WAV" \
      --sub-file="$SUB" \
      --sub-fonts-dir="$STUDIO_DIR/assets/fonts" \
      "$BG_TMP"
    ;;
  gimp)
    command -v gimp >/dev/null 2>&1 || { echo "GIMP not installed. Run: pkg install -y gimp"; exit 1; }
    if [ -n "$ARG" ]; then
      start_x11 gimp "$ARG"
    else
      start_x11 gimp
    fi
    ;;
  *)
    echo "Usage:"
    echo "  bash ~/studio/scripts/x11_studio.sh preview [Prefix]  # Live mpv karaoke preview"
    echo "  bash ~/studio/scripts/x11_studio.sh firefox [URL]     # Desktop Firefox (Colab / YouTube Studio)"
    echo "  bash ~/studio/scripts/x11_studio.sh gimp [image_path] # Edit thumbnails in GIMP"
    ;;
esac
