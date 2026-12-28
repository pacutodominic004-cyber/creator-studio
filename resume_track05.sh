#!/usr/bin/env bash
set -euo pipefail

MODE="${1:-audit}"
STUDIO="$HOME/studio"
SCRIPTS="$STUDIO/scripts"
TMP="$STUDIO/tmp"
DRIVE_ROOT="gdrive:Studio/movies/after_nine_05_short"
MOVIE_JSON="$TMP/after_nine_05_movie.json"
OUT_MP4="/sdcard/Download/After_Nine_Shorts/05_Still_Thinking_Bout_Last_Night_AI_LYRIC_SHORT_9x16.mp4"
GPU_CHAIN="NVIDIA A40,NVIDIA GeForce RTX 4090,NVIDIA L40S,NVIDIA RTX A6000,NVIDIA RTX A5000,NVIDIA L4"

mkdir -p "$TMP"

ensure_movie_json() {
  if [ -s "$MOVIE_JSON" ]; then
    return 0
  fi
  cat <<'JSONEOF' > "$MOVIE_JSON"
{
  "slug": "after_nine_05_short",
  "drive_root": "gdrive:Studio/movies/after_nine_05_short",
  "fps": 24,
  "resolution": { "width": 576, "height": 1024 },
  "wan22_model_id": "Wan-AI/Wan2.2-TI2V-5B-Diffusers",
  "shots": [
    {
      "shot_id": "S01",
      "render_tier": "wan22_i2v",
      "approved": true,
      "keyframe": "03_keyframes/S01.png",
      "target_frames": 121,
      "steps": 30,
      "guidance_scale": 5.0,
      "seed": 501,
      "motion_prompt": "Ultra-slow locked-tripod contemplative shot with barely perceptible 2 percent forward drift, warm candle flame gently breathing and casting subtle rippling amber light across the gold chain and crystal glass rims, calm stillness",
      "img_prompt": "Intimate candlelit dark walnut table at night, brushed gold chain, crystal glasses, obsidian shadows, 35mm film cinema"
    },
    {
      "shot_id": "S02",
      "render_tier": "wan22_i2v",
      "approved": true,
      "keyframe": "03_keyframes/S02.png",
      "target_frames": 121,
      "steps": 30,
      "guidance_scale": 5.0,
      "seed": 502,
      "motion_prompt": "Ultra-slow meditative glide forward over wet midnight street reflections, faint night mist drifting gently beneath warm amber streetlamps, soft distant bokeh subtly shimmering on dark asphalt, peaceful nocturnal silence",
      "img_prompt": "Quiet rain-slicked midnight avenue, golden streetlamp reflections, dark architectural silhouettes, 35mm cinema"
    },
    {
      "shot_id": "S03",
      "render_tier": "wan22_i2v",
      "approved": true,
      "keyframe": "03_keyframes/S03.png",
      "target_frames": 121,
      "steps": 30,
      "guidance_scale": 5.0,
      "seed": 503,
      "motion_prompt": "Locked contemplative camera watching sheer dark linen curtains breathe slowly in a gentle morning breeze while warm pale-gold light and floating dust motes drift softly across the quiet bedroom, serene unhurried atmosphere",
      "img_prompt": "Minimalist dark bedroom at early dawn, sheer charcoal curtains, warm gold morning sunbeam, floating dust motes, 35mm cinema"
    },
    {
      "shot_id": "S04",
      "render_tier": "wan22_i2v",
      "approved": true,
      "keyframe": "03_keyframes/S04.png",
      "target_frames": 121,
      "steps": 30,
      "guidance_scale": 5.0,
      "seed": 504,
      "motion_prompt": "Locked macro camera on rain-beaded midnight glass, one glistening raindrop slowly tracing downward while distant warm amber and champagne-gold city bokeh lights softly shimmer behind the pane, quiet late-night contemplation",
      "img_prompt": "Raindrops on dark midnight window glass refracting warm gold city bokeh, obsidian shadows, 35mm film cinema"
    }
  ]
}
JSONEOF
  echo "[RESTORED] $MOVIE_JSON"
}

echo "============================================================"
echo " AUTHEN DOM — TRACK 05 RECOVERY & CHECKPOINT FINDER"
echo "============================================================"

# 1. Verify Termux local workspace vs full wipe
if [ ! -f "$SCRIPTS/runpod_runner.sh" ]; then
  echo "[ALERT] $SCRIPTS/runpod_runner.sh is MISSING — Termux home may have been reset."
  echo "        Run: git clone https://github.com/pacutodominic004-cyber/creator-studio.git ~/studio/scripts"
  echo "        Then verify rclone config (rclone listremotes) before resuming."
  exit 1
fi
echo "[LOCAL ] ~/studio/scripts intact"

if [ ! -f "$SCRIPTS/build_ai_lyric_short.py" ]; then
  echo "[LOCAL ] build_ai_lyric_short.py missing locally -> pulling from Drive..."
  rclone copyto "gdrive:Studio/scripts/build_ai_lyric_short.py" "$SCRIPTS/build_ai_lyric_short.py" -P
fi
echo "[LOCAL ] build_ai_lyric_short.py : OK"
[ -f "$SCRIPTS/post_carousel.py" ] && echo "[LOCAL ] post_carousel.py        : OK" || echo "[LOCAL ] post_carousel.py        : NOT INSTALLED YET"
[ -s "$MOVIE_JSON" ] && echo "[LOCAL ] after_nine_05_movie.json: OK" || echo "[LOCAL ] after_nine_05_movie.json: MISSING (will auto-restore on --resume)"

# 2. Check live RunPod pods FIRST (billing protection)
echo ""
echo "--- [CHECK 1] ACTIVE RUNPOD PODS ---"
POD_OUT=$(bash "$SCRIPTS/runpod_runner.sh" status 2>&1 || true)
echo "$POD_OUT"
HAS_ACTIVE_POD=0
if printf '%s\n' "$POD_OUT" | grep -qE '\b(RUNNING|STARTING|CREATED|PENDING)\b'; then
  HAS_ACTIVE_POD=1
fi

# 3. Check Google Drive checkpoints
echo ""
echo "--- [CHECK 2] GOOGLE DRIVE CHECKPOINTS ($DRIVE_ROOT) ---"
KF_LIST=$(rclone lsf --files-only "$DRIVE_ROOT/03_keyframes" --include "S0*.png" 2>/dev/null || true)
KF_CNT=$(printf '%s\n' "$KF_LIST" | grep -c '^S0[1-4]\.png$' || true)
CLIP_LIST=$(rclone lsf --files-only "$DRIVE_ROOT/04_clips_raw" --include "S0*.mp4" 2>/dev/null || true)
CLIP_CNT=$(printf '%s\n' "$CLIP_LIST" | grep -c '^S0[1-4]\.mp4$' || true)

echo "Stage 1 Keyframes (03_keyframes) : $KF_CNT / 4"
[ -n "$KF_LIST" ] && printf '%s\n' "$KF_LIST" | sed 's/^/  - /'
echo "Stage 2 AI Clips  (04_clips_raw) : $CLIP_CNT / 4"
[ -n "$CLIP_LIST" ] && printf '%s\n' "$CLIP_LIST" | sed 's/^/  - /'

if [ -s "$OUT_MP4" ]; then
  echo "Stage 3 Final MP4 (Local Export) : READY ($(ls -lh "$OUT_MP4" | awk '{print $5}'))"
else
  echo "Stage 3 Final MP4 (Local Export) : NOT BUILT YET"
fi

echo ""
echo "--- [NEXT CHECKPOINT] ---"
if [ "$HAS_ACTIVE_POD" -eq 1 ]; then
  echo ">> ACTIVE POD DETECTED. If it is a leftover pod, terminate it first:"
  echo "   bash ~/studio/scripts/runpod_runner.sh kill-all"
elif [ "$KF_CNT" -lt 4 ]; then
  echo ">> Resume at STAGE 1 (missing keyframes)."
elif [ "$CLIP_CNT" -lt 4 ]; then
  echo ">> Resume at STAGE 2 (Wan 2.2 TI2V-5B clips: $CLIP_CNT/4 done, resume-safe)."
elif [ ! -s "$OUT_MP4" ]; then
  echo ">> Resume at STAGE 3 (Local FFmpeg + synced lyrics assembly, \$0)."
else
  echo ">> ALL 3 STAGES COMPLETE! Preview: $OUT_MP4"
fi

if [ "$MODE" != "--resume" ]; then
  echo ""
  echo "To resume automatically inside a sleep-proof tmux session, run:"
  echo "  termux-wake-lock && tmux new -s track05 'bash ~/studio/scripts/resume_track05.sh --resume; echo; echo [FINISHED]; exec bash'"
  exit 0
fi

# ================= AUTO-RESUME EXECUTION =================
if [ "$HAS_ACTIVE_POD" -eq 1 ]; then
  echo "[STOP] Active RunPod pod detected above — refusing to launch a duplicate pod."
  echo "       Run: bash ~/studio/scripts/runpod_runner.sh kill-all   (if stale), then re-run --resume."
  exit 1
fi

if [ "$KF_CNT" -lt 4 ]; then
  echo "[STOP] Keyframes incomplete ($KF_CNT/4). Re-run Stage 1 images first."
  exit 1
fi

if [ "$CLIP_CNT" -lt 4 ]; then
  ensure_movie_json
  echo ""
  echo "=== [RESUMING STAGE 2] Uploading movie_job.json & launching Wan 2.2 on SECURE cloud ==="
  rclone copyto "$MOVIE_JSON" "$DRIVE_ROOT/movie_job.json" -P
  bash "$SCRIPTS/runpod_runner.sh" movie "$MOVIE_JSON" --cloud SECURE --max-mins 45 --gpu "$GPU_CHAIN"
  CLIP_CNT=$(rclone lsf --files-only "$DRIVE_ROOT/04_clips_raw" --include "S0*.mp4" 2>/dev/null | grep -c "^S0[1-4]\.mp4$" || true)
  if [ "$CLIP_CNT" -lt 4 ]; then
    echo "[STOP] Stage 2 finished with $CLIP_CNT/4 clips in $DRIVE_ROOT/04_clips_raw — inspect RunPod logs or re-run --resume."
    exit 1
  fi
fi

echo ""
echo "=== [RESUMING STAGE 3] Assembling 1080x1920 Synced-Lyrics Short locally (\$0) ==="
python3 "$SCRIPTS/build_ai_lyric_short.py" 05 \
  --clips "$DRIVE_ROOT/04_clips_raw" \
  --dur 26.2 --slow 1.31 --xfade 0.6

echo ""
echo "[ALL DONE] Final Short ready at: $OUT_MP4"
