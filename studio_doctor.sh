#!/data/data/com.termux/files/usr/bin/bash
export TMPDIR="$HOME/studio/tmp"
REPO="$HOME/studio/scripts"
WARN=0; ERR=0

ok()   { printf "  [OK]   %s\n" "$1"; }
warn() { printf "  [WARN] %s\n" "$1"; WARN=$((WARN + 1)); }
fail() { printf "  [FAIL] %s\n" "$1"; ERR=$((ERR + 1)); }

echo "=== STUDIO DOCTOR ($(date '+%Y-%m-%d %H:%M %Z')) ==="

echo "[1/6] Android TMPDIR & Directories"
mkdir -p "$TMPDIR" "$HOME/studio/inbox" "$HOME/studio/exports"
[ -w "$TMPDIR" ] && ok "TMPDIR writable: $TMPDIR" || fail "TMPDIR not writable: $TMPDIR"

echo "[2/6] Google Drive (rclone 7-day OAuth check)"
if timeout 10 rclone about gdrive: >/dev/null 2>&1; then
  ok "gdrive: OAuth token active"
else
  fail "gdrive: unreachable or expired -> run: rclone config reconnect gdrive:"
fi

echo "[3/6] Git Repo, .gitignore & Bouncer Hook"
cd "$REPO" || exit 1
DIRTY=$(git status --porcelain | wc -l | tr -d ' ')
[ "$DIRTY" -eq 0 ] && ok "Git working tree clean" || warn "$DIRTY uncommitted change(s) in ~/studio/scripts"
[ -x "$REPO/.git/hooks/pre-commit" ] && ok "Pre-commit bouncer installed" || fail "Missing .git/hooks/pre-commit"
grep -Eq '(^|/)\.env' "$REPO/.gitignore" 2>/dev/null && ok ".gitignore shields .env" || warn ".env missing from .gitignore"

echo "[4/6] Script & JSON Health"
BAD_SYN=0
for f in "$REPO"/*.py "$REPO"/tests/*.py; do
  [ -f "$f" ] || continue
  python3 -m py_compile "$f" 2>/dev/null || { fail "Python syntax: $(basename "$f")"; BAD_SYN=1; }
done
for f in "$REPO"/*.sh; do
  [ -f "$f" ] || continue
  bash -n "$f" 2>/dev/null || { fail "Bash syntax: $(basename "$f")"; BAD_SYN=1; }
done
for f in "$REPO"/*.json; do
  [ -f "$f" ] || continue
  python3 -m json.tool "$f" >/dev/null 2>&1 || { fail "Invalid JSON: $(basename "$f")"; BAD_SYN=1; }
done
[ "$BAD_SYN" -eq 0 ] && ok "All .py, .sh, and .json files valid"

echo "[5/6] Radar Roster Check"
if [ -f "$REPO/radar_channels.txt" ]; then
  if grep -qi '@ShadowMusic' "$REPO/radar_channels.txt"; then
    warn "Dead handle @ShadowMusic still in radar_channels.txt"
  else
    CNT=$(grep -cvE '^[[:space:]]*(#|$)' "$REPO/radar_channels.txt"); [ "$CNT" -gt 0 ] && ok "radar_channels.txt clean ($CNT channels)" || fail "radar_channels.txt has 0 channels!"
  fi
fi

echo "[6/6] RunPod Active Pod Watch (Prevent Overnight Billing)"
RP_KEY="${RUNPOD_API_KEY:-}"
[ -z "$RP_KEY" ] && [ -f "$REPO/.env" ] && RP_KEY=$(grep -E '^RUNPOD_API_KEY=' "$REPO/.env" | head -n 1 | cut -d= -f2- | tr -d "\"'")
if [ -n "$RP_KEY" ]; then
  RESP=$(curl -sS --max-time 6 -H "Authorization: Bearer $RP_KEY" "https://rest.runpod.io/v1/pods" 2>/dev/null || true)
  ACTIVE=$(printf '%s' "$RESP" | grep -Eo '"desiredStatus"[[:space:]]*:[[:space:]]*"RUNNING"' | wc -l | tr -d ' ')
  [ "$ACTIVE" -gt 0 ] && warn "$ACTIVE RunPod pod(s) RUNNING right now! Stop if idle." || ok "No active RunPod pods billing"
else
  ok "RunPod API check skipped (RUNPOD_API_KEY not loaded)"
fi

echo "=== SUMMARY: $ERR failure(s), $WARN warning(s) ==="
[ "$ERR" -eq 0 ]
