# Hybrid Mobile Creator Studio — SRE Playbooks

Fast copy-paste recovery procedures for Termux (Android), Google Drive (rclone), RunPod, Colab, and GitHub.

---

## 1. RunPod Pod Frozen or Billing Overnight

1. Inspect running pods (safe dry-run, checks >45m uptime):

    rguard

2. Auto-terminate any pod running past 45 minutes and log the kill:

    python3 ~/studio/scripts/runpod_guard.py sweep --max-mins 45 --enforce

3. Emergency nuclear kill-all (stops every active pod immediately):

    rkill

4. Check 30-day spend and 24h anomaly alerts:

    rspend

---

## 2. Google Drive rclone 7-Day OAuth Token Expired

Symptom: studio-doctor fails check [2/6] or spush/spull returns invalid_grant or token expired.

1. Refresh the OAuth token (~10 seconds in Chrome):

    rclone config reconnect gdrive:

2. Verify connection:

    timeout 10 rclone about gdrive: && studio-doctor

---

## 3. Corrupt release_state.json or Duplicate-Post Fear

release_manager.py automatically falls back to ~/.config/studio/release_state.json.bak if the primary file is truncated.

1. Inspect current queue status (read-only):

    post-status

2. Manually restore from .bak if needed:

    cp ~/.config/studio/release_state.json.bak ~/.config/studio/release_state.json

3. Always dry-run before a live AFTER NINE drop:

    post-next --dry-run

---

## 4. Expired Social Media Token (HTTP 401 / 403)

net_session.py fails fast (0 retries) on 401/403 and release_manager.py marks the platform FAILED_PERMANENT.

1. Test all platform connections:

    python3 ~/studio/scripts/studio_social_hub.py --test

2. Rotate the expired key in ~/.config/studio/ or ~/studio/scripts/.env (never commit .env — the pre-commit bouncer will block it).

3. Re-run only the failed platform for that track (DONE platforms are skipped automatically):

    python3 ~/studio/scripts/release_manager.py run --id <item_id> --dry-run

---

## 5. Git Pull / Rebase Conflict (Daily Radar Reports)

Let GitHub Actions own reports/radar_*.md. Never edit radar reports locally.

    cd ~/studio/scripts && git pull --rebase --autostash

If a rebase ever stalls on a report file:

    git checkout --theirs reports/ && git add reports/ && git rebase --continue

---

## 6. Colab T4 GPU Quota & Stack Switching

- Always Disconnect and delete runtime in Colab as soon as GPU exports finish and spull_all completes.
- Always Restart session when switching between conflicting heavy AI stacks (e.g., AudioSR -> Stable-TS).
- Ignore harmless red google-adk / watchdog pip warnings if the cell finishes with a green checkmark.
