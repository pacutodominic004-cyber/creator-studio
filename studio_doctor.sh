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
