#!/usr/bin/env python3
"""
Authen Dom Multi-Platform Studio Hub (Bluesky + Telegram + Facebook Page)

1) Save/add credentials securely:
   python3 ~/studio/scripts/studio_social_hub.py --setup

2) Test saved connections & Bluesky video upload eligibility:
   python3 ~/studio/scripts/studio_social_hub.py --test

3) Resend Bluesky email verification link from Termux:
   python3 ~/studio/scripts/studio_social_hub.py --resend-bsky-email

4) Cross-post a vertical Short MP4 + clickable YouTube link:
   python3 ~/studio/scripts/studio_social_hub.py \
     --video /sdcard/Download/After_Nine_Shorts/10_Meet_Me_After_Nine_SHORT_9x16.mp4 \
     --caption "Meet Me After Nine — from my new 4K Soul & R&B album AFTER NINE." \
     --url "https://youtu.be/6XuCxmZEFJQ" \
     --platforms bsky,tg
"""
import argparse, datetime, json, os, re, subprocess, sys, time, urllib.parse
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from net_session import make_studio_session, request_with_retry

CONF_P = os.path.expanduser("~/.config/studio/social_tokens.json")

def load_conf():
    if os.path.isfile(CONF_P):
        return json.load(open(CONF_P, encoding="utf-8"))
    return {}

def save_conf(cfg):
    os.makedirs(os.path.dirname(CONF_P), exist_ok=True)
    with open(CONF_P, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(CONF_P, 0o600)

def probe_video_dims(path):
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=width,height", "-of", "json", path
        ], text=True)
        st = json.loads(out)["streams"][0]
        return int(st["width"]), int(st["height"])
    except Exception:
        return 1080, 1920

def bsky_login(bs, session=None):
    sess = session or make_studio_session()
    r = request_with_retry(
        sess,
        "POST",
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": bs["handle"], "password": bs["app_password"]},
        timeout=25,
    )
    r.raise_for_status()
    sdata = r.json()
    pds_url = "https://bsky.social"
    for svc in sdata.get("didDoc", {}).get("service", []):
        if svc.get("id") == "#atproto_pds" and svc.get("serviceEndpoint"):
            pds_url = svc["serviceEndpoint"].rstrip("/")
            break
    return sdata, pds_url

def setup_wizard(session=None):
    cfg = load_conf()
    sess = session or make_studio_session()
    print("=== AUTHEN DOM SOCIAL HUB SETUP (Press Enter to keep/skip any platform) ===\n")

    tg_tok = input("1) Telegram Bot Token (from @BotFather): ").strip()
    if tg_tok:
        tg_chat = input("   Telegram Channel username (e.g. @authendom): ").strip()
        cfg["telegram"] = {"bot_token": tg_tok, "chat_id": tg_chat}

    bs_handle = input("\n2) Bluesky Handle (leave blank to keep existing): ").strip().lstrip("@")
    if bs_handle:
        bs_pass = input("   Bluesky App Password (xxxx-xxxx-xxxx-xxxx): ").strip().lower()
        cfg["bluesky"] = {"handle": bs_handle, "app_password": bs_pass}

    fb_app_id = input("\n3) Meta App ID (for Facebook Page — optional for now): ").strip()
    if fb_app_id:
        fb_secret = input("   Meta App Secret: ").strip()
        short_tok = input("   Short-lived User Token (from Graph API Explorer): ").strip()
        r1 = request_with_retry(
            sess,
            "GET",
            "https://graph.facebook.com/v27.0/oauth/access_token",
            params={
                "grant_type": "fb_exchange_token",
                "client_id": fb_app_id,
                "client_secret": fb_secret,
                "fb_exchange_token": short_tok,
            },
            timeout=30,
        )
        r1.raise_for_status()
        long_user_tok = r1.json()["access_token"]

        r2 = request_with_retry(
            sess,
            "GET",
            "https://graph.facebook.com/v27.0/me/accounts",
            params={
                "fields": "id,name,access_token,tasks",
                "access_token": long_user_tok,
            },
            timeout=30,
        )
        r2.raise_for_status()
        pages = r2.json().get("data", [])
        if not pages:
            print("   [WARN] No Facebook Pages returned. Confirm pages_show_list permission.")
        else:
            for i, pg in enumerate(pages, 1):
                print(f"   [{i}] {pg['name']} (ID: {pg['id']})")
            pick = int(input("   Select Page number [1]: ").strip() or "1") - 1
            pg = pages[pick]
            cfg["facebook"] = {
                "page_id": pg["id"],
                "page_name": pg["name"],
                "page_access_token": pg["access_token"],
            }
            print(f"   Saved non-expiring Page token for: {pg['name']}")

    save_conf(cfg)
    print(f"\nSaved securely -> {CONF_P} (chmod 600)")

def resend_bsky_email(cfg, session=None):
    bs = cfg.get("bluesky")
    if not bs:
        raise SystemExit("Bluesky not configured yet.")
    sess = session or make_studio_session()
    sdata, pds_url = bsky_login(bs, session=sess)
    if sdata.get("emailConfirmed"):
        print(f"Email is ALREADY verified for @{sdata['handle']}!")
        return
    r = request_with_retry(
        sess,
        "POST",
        f"{pds_url}/xrpc/com.atproto.server.requestEmailConfirmation",
        headers={"Authorization": f"Bearer {sdata['accessJwt']}"},
        timeout=25,
    )
    if r.status_code == 200:
        print(f"Sent fresh Bluesky verification email for @{sdata['handle']}! Check inbox/spam and tap the link.")
    else:
        print(f"Resend response (HTTP {r.status_code}): {r.text[:200]}")

def test_connections(cfg, session=None):
    sess = session or make_studio_session()
    print("=== TESTING SAVED SOCIAL CONNECTIONS ===")
    if "telegram" in cfg:
        tg = cfg["telegram"]
        try:
            r = request_with_retry(
                sess,
                "GET",
                f"https://api.telegram.org/bot{tg['bot_token']}/getMe",
                timeout=20,
            ).json()
            ok = r.get("ok")
            print(f"  [TELEGRAM] {'OK' if ok else 'FAIL'} -> Bot: @{r.get('result',{}).get('username','?')} | Channel: {tg['chat_id']}")
        except Exception as e:
            print(f"  [TELEGRAM] FAIL -> {e}")
    else:
        print("  [TELEGRAM] Not configured yet")

    if "bluesky" in cfg:
        bs = cfg["bluesky"]
        try:
            sdata, pds_url = bsky_login(bs, session=sess)
            ev = sdata.get("emailConfirmed", False)
            print(f"  [BLUESKY ] OK -> @{sdata['handle']} ({sdata['did']}) | PDS: {urllib.parse.urlparse(pds_url).netloc} | Email Verified: {ev}")
            # Mint 60s service token for video.bsky.app and check upload limits directly
            sa_r = request_with_retry(
                sess,
                "GET",
                f"{pds_url}/xrpc/com.atproto.server.getServiceAuth",
                params={"aud": "did:web:video.bsky.app", "lxm": "app.bsky.video.getUploadLimits"},
                headers={"Authorization": f"Bearer {sdata['accessJwt']}"},
                timeout=20,
            )
            sa_r.raise_for_status()
            lim_r = request_with_retry(
                sess,
                "GET",
                "https://video.bsky.app/xrpc/app.bsky.video.getUploadLimits",
                headers={"Authorization": f"Bearer {sa_r.json()['token']}"},
                timeout=20,
            )
            if lim_r.status_code == 200:
                lim = lim_r.json()
                rem_gb = lim.get("remainingDailyBytes", 0) / 1073741824.0
                print(f"             Video Ready: {lim.get('canUpload')} | Quota: {lim.get('remainingDailyVideos','?')} vids / {rem_gb:.2f} GB | {lim.get('message','')}")
            else:
                print(f"             Video Limit Check (HTTP {lim_r.status_code}): {lim_r.text[:140]}")
            if not ev:
                print("             [ACTION] Tap the Bluesky verification link in your email (or run --resend-bsky-email) to unlock video uploads!")
        except Exception as e:
            print(f"  [BLUESKY ] FAIL -> {e}")
    else:
        print("  [BLUESKY ] Not configured yet")

    if "facebook" in cfg:
        fb = cfg["facebook"]
        try:
            r = request_with_retry(
                sess,
                "GET",
                f"https://graph.facebook.com/v27.0/{fb['page_id']}",
                params={"fields": "id,name", "access_token": fb["page_access_token"]},
                timeout=20,
            )
            print(f"  [FACEBOOK] {'OK' if r.status_code == 200 else 'FAIL'} -> {r.text[:120]}")
        except Exception as e:
            print(f"  [FACEBOOK] FAIL -> {e}")
    else:
        print("  [FACEBOOK] Not configured yet")

def post_telegram(cfg, video_path, caption, yt_url, session=None):
    tg = cfg.get("telegram")
    if not tg:
        print("[TELEGRAM] Skipped (not configured).")
        return
    sess = session or make_studio_session()
    sz_mb = os.path.getsize(video_path) / 1048576.0
    if sz_mb > 49.0:
        raise RuntimeError(f"Telegram Bot API max upload is 50 MB (file is {sz_mb:.1f} MB).")
    w, h = probe_video_dims(video_path)
    full_cap = f"{caption}\n\n{yt_url}" if yt_url else caption
    data = {
        "chat_id": tg["chat_id"],
        "caption": full_cap[:1024],
        "supports_streaming": "true",
        "width": str(w),
        "height": str(h),
    }
    if yt_url:
        data["reply_markup"] = json.dumps({
            "inline_keyboard": [[{"text": "Watch Full 4K Album on YouTube", "url": yt_url}]]
        })
    print(f"[TELEGRAM] Uploading {sz_mb:.1f} MB to {tg['chat_id']}...", flush=True)
    with open(video_path, "rb") as f:
        r = sess.post(
            f"https://api.telegram.org/bot{tg['bot_token']}/sendVideo",
            data=data,
            files={"video": (os.path.basename(video_path), f, "video/mp4")},
            timeout=180,
        )
    res = r.json()
    if not res.get("ok"):
        raise RuntimeError(f"Telegram sendVideo failed: {res}")
    print(f"[TELEGRAM] LIVE -> message_id {res['result']['message_id']}", flush=True)

def build_bsky_facets(text):
    facets = []
    for m in re.finditer(r"https?://[^\s]+", text):
        b_start = len(text[:m.start()].encode("utf-8"))
        b_end   = len(text[:m.end()].encode("utf-8"))
        facets.append({
            "index": {"byteStart": b_start, "byteEnd": b_end},
            "features": [{"$type": "app.bsky.richtext.facet#link", "uri": m.group(0)}],
        })
    for m in re.finditer(r"(?<!\w)#([A-Za-z0-9_]+)", text):
        b_start = len(text[:m.start()].encode("utf-8"))
        b_end   = len(text[:m.end()].encode("utf-8"))
        facets.append({
            "index": {"byteStart": b_start, "byteEnd": b_end},
            "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group(1)}],
        })
    return facets

def post_bluesky(cfg, video_path, caption, yt_url, session=None):
    bs = cfg.get("bluesky")
    if not bs:
        print("[BLUESKY ] Skipped (not configured).")
        return
    sess = session or make_studio_session()
    sz_mb = os.path.getsize(video_path) / 1048576.0
    if sz_mb > 295.0:
        raise RuntimeError(f"Bluesky max video size is 300 MB (file is {sz_mb:.1f} MB).")

    sdata, pds_url = bsky_login(bs, session=sess)
    if not sdata.get("emailConfirmed"):
        raise RuntimeError("Bluesky email is not verified yet — confirm your email first, then re-run!")
    did = sdata["did"]
    access_jwt = sdata["accessJwt"]
    pds_host = urllib.parse.urlparse(pds_url).netloc

    # Mint PDS-scoped service token for uploadVideo -> PDS uploadBlob
    auth_r = request_with_retry(
        sess,
        "GET",
        f"{pds_url}/xrpc/com.atproto.server.getServiceAuth",
        params={
            "aud": f"did:web:{pds_host}",
            "lxm": "com.atproto.repo.uploadBlob",
            "exp": str(int(time.time()) + 1800),
        },
        headers={"Authorization": f"Bearer {access_jwt}"},
        timeout=30,
    )
    auth_r.raise_for_status()
    svc_tok = auth_r.json()["token"]

    print(f"[BLUESKY ] Streaming {sz_mb:.1f} MB to video.bsky.app...", flush=True)
    with open(video_path, "rb") as f:
        up_r = sess.post(
            "https://video.bsky.app/xrpc/app.bsky.video.uploadVideo",
            params={"did": did, "name": os.path.basename(video_path)},
            headers={
                "Authorization": f"Bearer {svc_tok}",
                "Content-Type": "video/mp4",
                "Content-Length": str(os.path.getsize(video_path)),
            },
            data=f,
            timeout=300,
        )
    job = up_r.json()
    blob = job.get("blob") or (job.get("jobStatus") or {}).get("blob")
    job_id = job.get("jobId") or (job.get("jobStatus") or {}).get("jobId")
    if up_r.status_code not in (200, 201, 409) and not blob and not job_id:
        raise RuntimeError(f"Bluesky uploadVideo failed ({up_r.status_code}): {up_r.text[:220]}")

    # Poll video.bsky.app job status until BlobRef is returned
    for _ in range(80):
        if blob:
            break
        time.sleep(3)
        st_r = request_with_retry(
            sess,
            "GET",
            "https://video.bsky.app/xrpc/app.bsky.video.getJobStatus",
            params={"jobId": job_id},
            timeout=30,
        ).json()
        js = st_r.get("jobStatus", {})
        blob = js.get("blob")
        state = js.get("state", "")
        print(f"  Bluesky transcoding: {state} ({js.get('progress', 0)}%)", flush=True)
        if state == "JOB_STATE_FAILED" and not blob:
            raise RuntimeError(f"Bluesky video job failed: {js}")

    if not blob:
        raise RuntimeError("Timed out waiting for Bluesky video blob.")

    w, h = probe_video_dims(video_path)
    text = f"{caption}\n\n{yt_url}" if yt_url else caption
    text = text[:300]
    record = {
        "$type": "app.bsky.feed.post",
        "text": text,
        "facets": build_bsky_facets(text),
        "createdAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "embed": {
            "$type": "app.bsky.embed.video",
            "video": blob,
            "aspectRatio": {"width": w, "height": h},
            "alt": caption[:1000],
        },
    }
    post_r = sess.post(
        f"{pds_url}/xrpc/com.atproto.repo.createRecord",
        headers={"Authorization": f"Bearer {access_jwt}", "Content-Type": "application/json"},
        json={"repo": did, "collection": "app.bsky.feed.post", "record": record},
        timeout=30,
    )
    post_r.raise_for_status()
    rkey = post_r.json().get("uri", "").split("/")[-1]
    print(f"[BLUESKY ] LIVE -> https://bsky.app/profile/{bs['handle']}/post/{rkey}", flush=True)

def post_facebook(cfg, video_path, caption, yt_url, sched_iso=None, session=None):
    fb = cfg.get("facebook")
    if not fb:
        print("[FACEBOOK] Skipped (not configured).")
        return
    sess = session or make_studio_session()
    data = {"access_token": fb["page_access_token"], "description": caption}
    if sched_iso:
        dt = datetime.datetime.fromisoformat(sched_iso.replace("Z", "+00:00"))
        data["published"] = "false"
        data["scheduled_publish_time"] = str(int(dt.timestamp()))
        print(f"[FACEBOOK] Scheduling video on {fb['page_name']} for {sched_iso}...", flush=True)
    else:
        print(f"[FACEBOOK] Publishing video to {fb['page_name']}...", flush=True)

    with open(video_path, "rb") as f:
        r = sess.post(
            f"https://graph-video.facebook.com/v27.0/{fb['page_id']}/videos",
            data=data,
            files={"source": (os.path.basename(video_path), f, "video/mp4")},
            timeout=300,
        )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Facebook video upload failed ({r.status_code}): {r.text[:220]}")
    vid_id = r.json()["id"]
    print(f"[FACEBOOK] SUCCESS -> Video ID: {vid_id}", flush=True)

    if yt_url and not sched_iso:
        cr = sess.post(
            f"https://graph.facebook.com/v27.0/{vid_id}/comments",
            data={"access_token": fb["page_access_token"], "message": f"Watch the full 4K lyric cinema album on YouTube: {yt_url}"},
            timeout=30,
        )
        if cr.status_code in (200, 201):
            print("[FACEBOOK] Auto-comment with YouTube link posted!", flush=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--resend-bsky-email", action="store_true")
    ap.add_argument("--video", help="Path to MP4 clip")
    ap.add_argument("--caption", default="AFTER NINE — Late Night Soul & R&B by Authen Dom #AfterNine #SoulRnB")
    ap.add_argument("--url", default="https://youtu.be/6XuCxmZEFJQ")
    ap.add_argument("--platforms", default="bsky,tg")
    ap.add_argument("--fb-schedule", help="UTC ISO timestamp for Facebook native scheduling, e.g. 2026-12-21T14:30:00Z")
    args = ap.parse_args()

    session = make_studio_session()

    if args.setup:
        setup_wizard(session=session)
        return
    cfg = load_conf()
    if args.resend_bsky_email:
        resend_bsky_email(cfg, session=session)
        return
    if args.test:
        test_connections(cfg, session=session)
        return
    if not args.video or not os.path.isfile(args.video):
        raise SystemExit("Pass --setup, --test, --resend-bsky-email, or --video /path/to/clip.mp4")

    plats = [p.strip().lower() for p in args.platforms.split(",") if p.strip()]
    if any(k in plats for k in ("tg", "telegram")):
        post_telegram(cfg, args.video, args.caption, args.url, session=session)
    if any(k in plats for k in ("bsky", "bluesky")):
        post_bluesky(cfg, args.video, args.caption, args.url, session=session)
    if any(k in plats for k in ("fb", "facebook")):
        post_facebook(cfg, args.video, args.caption, args.url, args.fb_schedule, session=session)

if __name__ == "__main__":
    main()
