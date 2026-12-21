#!/usr/bin/env python3
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

EAT = timezone(timedelta(hours=3))
CONFIG_DIR = Path.home() / ".config" / "studio"
FB_TOKEN_FILE = CONFIG_DIR / "fb_page_token.json"
SOCIAL_TOKENS_FILE = CONFIG_DIR / "social_tokens.json"


def load_creds():
    if FB_TOKEN_FILE.exists():
        cfg = json.loads(FB_TOKEN_FILE.read_text(encoding="utf-8"))
    elif SOCIAL_TOKENS_FILE.exists():
        cfg = json.loads(SOCIAL_TOKENS_FILE.read_text(encoding="utf-8")).get("facebook", {})
    else:
        print("[ERROR] No Facebook token file found. Run fb_setup_permanent.py first.")
        sys.exit(1)

    token = cfg.get("page_access_token") or cfg.get("page_token") or cfg.get("access_token")
    page_id = cfg.get("page_id")
    ver = cfg.get("graph_version", "v27.0")
    if not (token and page_id):
        print("[ERROR] Missing page_id or page_access_token in config.")
        sys.exit(1)
    return cfg, page_id, token, ver


def parse_schedule_eat(val):
    """Accepts Unix timestamp or 'YYYY-MM-DD HH:MM' in EAT (UTC+3)."""
    if val is None:
        return None
    if val.isdigit():
        ts = int(val)
    else:
        dt = datetime.fromisoformat(val.replace(" ", "T"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=EAT)
        ts = int(dt.timestamp())
    now_ts = int(datetime.now(timezone.utc).timestamp())
    if ts < now_ts + 600:
        print("[ERROR] Facebook requires scheduled posts to be at least 10 minutes in the future.")
        sys.exit(1)
    return ts


def test_connection(cfg, page_id, token, ver):
    base = f"https://graph.facebook.com/{ver}"
    r = requests.get(
        f"{base}/{page_id}",
        params={"fields": "id,name,followers_count,fan_count,link", "access_token": token},
        timeout=30,
    )
    data = r.json()
    if "error" in data:
        print(f"[FACEBOOK] FAIL: {data['error'].get('message')}")
        sys.exit(1)
    print(f"[FACEBOOK] OK | Page: {data.get('name')} | ID: {data.get('id')}")
    print(f"           Followers: {data.get('followers_count', 'N/A')} | Link: {data.get('link', 'N/A')}")

    app_id = cfg.get("app_id")
    app_secret = cfg.get("app_secret")
    if app_id and app_secret:
        dbg = requests.get(
            f"{base}/debug_token",
            params={"input_token": token, "access_token": f"{app_id}|{app_secret}"},
            timeout=30,
        ).json().get("data", {})
        exp = "NEVER" if dbg.get("expires_at") == 0 else str(dbg.get("expires_at"))
        print(f"           Token Type: {dbg.get('type')} | Expires: {exp} | Scopes: {', '.join(dbg.get('scopes', []))}")


def post_text(page_id, token, ver, text, link=None, sched_ts=None):
    base = f"https://graph.facebook.com/{ver}"
    payload = {"message": text, "access_token": token}
    if link:
        payload["link"] = link
    if sched_ts:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = sched_ts
    r = requests.post(f"{base}/{page_id}/feed", data=payload, timeout=60).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    print(f"[OK] Post created | ID: {r.get('id')}")


def post_photo(page_id, token, ver, photo_path, text="", sched_ts=None):
    p = Path(photo_path).expanduser()
    if not p.exists():
        print(f"[ERROR] Photo not found: {p}")
        sys.exit(1)
    base = f"https://graph.facebook.com/{ver}"
    payload = {"caption": text, "access_token": token}
    if sched_ts:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = sched_ts
    with p.open("rb") as f:
        r = requests.post(f"{base}/{page_id}/photos", data=payload, files={"source": f}, timeout=120).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    print(f"[OK] Photo posted | ID: {r.get('post_id') or r.get('id')}")


def post_video(page_id, token, ver, video_path, title="", text="", sched_ts=None):
    p = Path(video_path).expanduser()
    if not p.exists():
        print(f"[ERROR] Video not found: {p}")
        sys.exit(1)
    url = f"https://graph-video.facebook.com/{ver}/{page_id}/videos"
    payload = {"description": text, "access_token": token}
    if title:
        payload["title"] = title
    if sched_ts:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = sched_ts
    print(f"[UPLOAD] Uploading video ({p.stat().st_size / (1024*1024):.1f} MB)...")
    with p.open("rb") as f:
        r = requests.post(url, data=payload, files={"source": f}, timeout=600).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    print(f"[OK] Video uploaded | ID: {r.get('id')}")


def post_reel(page_id, token, ver, reel_path, text="", sched_ts=None):
    p = Path(reel_path).expanduser()
    if not p.exists():
        print(f"[ERROR] Reel not found: {p}")
        sys.exit(1)
    file_size = p.stat().st_size
    base = f"https://graph.facebook.com/{ver}"

    print("[1/3] Initializing Facebook Reel upload session...")
    start = requests.post(
        f"{base}/{page_id}/video_reels",
        params={"upload_phase": "start", "access_token": token},
        timeout=60,
    ).json()
    if "video_id" not in start:
        print(f"[ERROR] Reel start failed: {start}")
        sys.exit(1)

    video_id = start["video_id"]
    upload_url = start.get("upload_url", f"https://rupload.facebook.com/video-upload/{ver}/{video_id}")

    print(f"[2/3] Streaming Reel ({file_size / (1024*1024):.1f} MB)...")
    headers = {
        "Authorization": f"OAuth {token}",
        "offset": "0",
        "file_size": str(file_size),
    }
    with p.open("rb") as f:
        up = requests.post(upload_url, headers=headers, data=f, timeout=600).json()
    if not up.get("success", False):
        print(f"[ERROR] Reel binary upload failed: {up}")
        sys.exit(1)

    print("[3/3] Finalizing and publishing Reel...")
    finish_params = {
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": "SCHEDULED" if sched_ts else "PUBLISHED",
        "description": text,
        "access_token": token,
    }
    if sched_ts:
        finish_params["scheduled_publish_time"] = sched_ts

    fin = requests.post(f"{base}/{page_id}/video_reels", params=finish_params, timeout=120).json()
    if "error" in fin:
        print(f"[ERROR] Reel finish failed: {fin}")
        sys.exit(1)
    print(f"[OK] Reel {'scheduled' if sched_ts else 'published'} | Video ID: {video_id} | Response: {fin}")


def list_recent(page_id, token, ver, limit=5):
    base = f"https://graph.facebook.com/{ver}"
    r = requests.get(
        f"{base}/{page_id}/published_posts",
        params={
            "fields": "id,message,created_time,permalink_url",
            "limit": limit,
            "access_token": token,
        },
        timeout=30,
    ).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    posts = r.get("data", [])
    if not posts:
        print("No published posts found.")
        return
    for i, post in enumerate(posts, 1):
        msg = (post.get("message") or "(no text)").replace("\n", " ")[:70]
        print(f"{i}. [{post.get('created_time')}] {post.get('id')}")
        print(f"   {msg}")
        print(f"   {post.get('permalink_url', '')}")


def delete_post(token, ver, post_id):
    base = f"https://graph.facebook.com/{ver}"
    r = requests.delete(f"{base}/{post_id}", params={"access_token": token}, timeout=30).json()
    if r.get("success"):
        print(f"[OK] Deleted post {post_id}")
    else:
        print(f"[ERROR] Delete failed: {r}")
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description="Authen Dom Facebook Page CLI (Graph API v27.0)")
    ap.add_argument("--test", action="store_true", help="Verify Page token and print status")
    ap.add_argument("--text", default="", help="Post message / caption")
    ap.add_argument("--title", default="", help="Video title (optional)")
    ap.add_argument("--link", default=None, help="Attach URL to text post")
    ap.add_argument("--photo", default=None, help="Path to local image file")
    ap.add_argument("--video", default=None, help="Path to local landscape/standard video")
    ap.add_argument("--reel", default=None, help="Path to local 9:16 vertical Reel MP4")
    ap.add_argument("--schedule", default=None, help="Schedule time in EAT 'YYYY-MM-DD HH:MM' or Unix timestamp")
    ap.add_argument("--recent", nargs="?", const=5, type=int, help="List N recent Page posts")
    ap.add_argument("--delete", default=None, help="Delete a Page post by ID")
    args = ap.parse_args()

    cfg, page_id, token, ver = load_creds()
    sched_ts = parse_schedule_eat(args.schedule)

    if args.test:
        test_connection(cfg, page_id, token, ver)
    elif args.recent is not None:
        list_recent(page_id, token, ver, args.recent)
    elif args.delete:
        delete_post(token, ver, args.delete)
    elif args.reel:
        post_reel(page_id, token, ver, args.reel, args.text, sched_ts)
    elif args.video:
        post_video(page_id, token, ver, args.video, args.title, args.text, sched_ts)
    elif args.photo:
        post_photo(page_id, token, ver, args.photo, args.text, sched_ts)
    elif args.text or args.link:
        post_text(page_id, token, ver, args.text, args.link, sched_ts)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
