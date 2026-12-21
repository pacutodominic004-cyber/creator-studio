#!/usr/bin/env python3
"""Authen Dom TikTok CLI — auto-refreshing OAuth v2 + Inbox Drafts & Direct Post."""
import argparse, json, math, os, shutil, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

CFG_DIR = Path.home() / ".config/studio"
TT_PATH = CFG_DIR / "tiktok_tokens.json"
HUB_PATH = CFG_DIR / "social_tokens.json"

def load_tt():
    if not TT_PATH.exists():
        sys.exit("[ERROR] Missing ~/.config/studio/tiktok_tokens.json — run tiktok_setup.py first.")
    return json.loads(TT_PATH.read_text())

def save_tt(tt):
    TT_PATH.write_text(json.dumps(tt, indent=2) + "\n")
    os.chmod(TT_PATH, 0o600)
    if HUB_PATH.exists():
        hub = json.loads(HUB_PATH.read_text())
        hub["tiktok"] = tt
        HUB_PATH.write_text(json.dumps(hub, indent=2) + "\n")
        os.chmod(HUB_PATH, 0o600)

def ensure_token(tt):
    if int(time.time()) < int(tt.get("expires_at", 0)) - 300:
        return tt["access_token"]
    if not tt.get("refresh_token"):
        sys.exit("[ERROR] Access token expired and no refresh_token saved. Re-run tiktok_setup.py.")
    body = urllib.parse.urlencode({
        "client_key": tt["client_key"],
        "client_secret": tt["client_secret"],
        "grant_type": "refresh_token",
        "refresh_token": tt["refresh_token"],
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://open.tiktokapis.com/v2/oauth/token/",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"[REFRESH ERROR {e.code}] {e.read().decode('utf-8', 'ignore')}")
    if "access_token" not in tok:
        sys.exit(f"[REFRESH ERROR] {json.dumps(tok)}")
    now = int(time.time())
    tt["access_token"] = tok["access_token"]
    tt["expires_at"] = now + int(tok.get("expires_in", 86400))
    if tok.get("refresh_token"):
        tt["refresh_token"] = tok["refresh_token"]
        tt["refresh_expires_at"] = now + int(tok.get("refresh_expires_in", 31536000))
    save_tt(tt)
    return tt["access_token"]

def api_json(url, token, payload=None):
    hdrs = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"[TIKTOK API {e.code}] {e.read().decode('utf-8', 'ignore')}")

def cmd_test(tt):
    tok = ensure_token(tt)
    res = api_json("https://open.tiktokapis.com/v2/user/info/?fields=open_id,display_name", tok)
    user = res.get("data", {}).get("user", {})
    hrs = max(0, (int(tt.get("expires_at", 0)) - int(time.time())) // 3600)
    days = max(0, (int(tt.get("refresh_expires_at", 0)) - int(time.time())) // 86400)
    print(f"[TIKTOK] OK -> {user.get('display_name', 'Unknown')} | open_id={user.get('open_id', tt.get('open_id'))}")
    print(f"         Scopes: {tt.get('scope')} | Access: ~{hrs}h | Auto-Refresh: ~{days}d")

def upload_video(tt, path, direct=False, title="", privacy="SELF_ONLY"):
    if not os.path.isfile(path):
        sys.exit(f"[ERROR] File not found: {path}")
    tok = ensure_token(tt)
    size = os.path.getsize(path)
    if size <= 64 * 1024 * 1024:
        chunk_size, total_chunks = size, 1
    else:
        chunk_size = 10 * 1024 * 1024
        total_chunks = math.ceil(size / chunk_size)

    src = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk_size, "total_chunk_count": total_chunks}
    if direct:
        endpoint = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        payload = {"post_info": {"title": title[:2200], "privacy_level": privacy}, "source_info": src}
    else:
        endpoint = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        payload = {"source_info": src}

    init = api_json(endpoint, tok, payload)
    err = init.get("error", {})
    if err.get("code") not in (None, "ok"):
        sys.exit(f"[INIT ERROR] {json.dumps(init)}")

    pub_id = init["data"]["publish_id"]
    upload_url = init["data"]["upload_url"]

    with open(path, "rb") as f:
        for i in range(total_chunks):
            chunk = f.read(chunk_size)
            start = i * chunk_size
            end = start + len(chunk) - 1
            req = urllib.request.Request(
                upload_url,
                data=chunk,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {start}-{end}/{size}",
                },
                method="PUT",
            )
            with urllib.request.urlopen(req, timeout=120) as r:
                if r.status not in (200, 201, 206):
                    sys.exit(f"[UPLOAD ERROR] HTTP {r.status}")

    for _ in range(12):
        time.sleep(3)
        st = api_json("https://open.tiktokapis.com/v2/post/publish/status/fetch/", tok, {"publish_id": pub_id})
        status = st.get("data", {}).get("status", "UNKNOWN")
        if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
            print(f"[TIKTOK] OK -> {status} | publish_id={pub_id}")
            if status == "SEND_TO_USER_INBOX":
                print("         Open TikTok app -> Inbox / System Notifications to review & post.")
            return
        if status == "FAILED":
            sys.exit(f"[TIKTOK FAILED] {json.dumps(st)}")
    print(f"[TIKTOK] Upload finished (processing) | publish_id={pub_id}")

def main():
    ap = argparse.ArgumentParser(description="Authen Dom TikTok CLI")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--video", default=None)
    ap.add_argument("--direct", action="store_true", help="Direct Post (requires video.publish)")
    ap.add_argument("--title", default="")
    ap.add_argument("--privacy", default="SELF_ONLY")
    args = ap.parse_args()
    tt = load_tt()
    if args.test:
        cmd_test(tt)
    elif args.video:
        upload_video(tt, args.video, args.direct, args.title, args.privacy)
    else:
        ap.print_help()

if __name__ == "__main__":
    main()
