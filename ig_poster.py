#!/usr/bin/env python3
"""Authen Dom Instagram Graph API v27.0 CLI — Resumable Local Reels, Trial Reels & Comments."""
import argparse, json, sys, time
from pathlib import Path
import requests

IG_PATH = Path.home() / ".config/studio/ig_tokens.json"

def load_ig():
    if not IG_PATH.exists():
        print('[INSTAGRAM] Not configured yet — run: fbrefresh "NEW_9_SCOPE_TOKEN"')
        sys.exit(0)
    return json.loads(IG_PATH.read_text())

def api_get(base, ep, token, params=None):
    p = dict(params or {})
    p["access_token"] = token
    r = requests.get(f"{base}/{ep.lstrip('/')}", params=p, timeout=30).json()
    if "error" in r:
        sys.exit(f"[INSTAGRAM ERROR] {r['error']}")
    return r

def cmd_test(cfg):
    ver = cfg.get("graph_version", "v27.0")
    base = f"https://graph.facebook.com/{ver}"
    ig_id = cfg["ig_user_id"]
    tok = cfg["access_token"]

    me = api_get(base, ig_id, tok, {"fields": "id,username,name,followers_count,media_count"})
    lim = requests.get(
        f"{base}/{ig_id}/content_publishing_limit",
        params={"fields": "config,quota_usage", "access_token": tok},
        timeout=30,
    ).json()
    quota = ""
    if "data" in lim and lim["data"]:
        row = lim["data"][0]
        used = row.get("quota_usage", 0)
        cap = row.get("config", {}).get("quota_total", 100)
        quota = f" | 24h Quota: {used}/{cap}"
    print(
        f"[INSTAGRAM] OK -> @{me.get('username')} ({me.get('name', '')}) | ID: {ig_id} "
        f"| Followers: {me.get('followers_count', 0)} | Posts: {me.get('media_count', 0)}{quota}"
    )
    print(f"            Token: {cfg.get('token_type', 'SAVED')} | Updated: {cfg.get('updated_at_utc', 'n/a')}")

def cmd_recent(cfg, limit):
    ver = cfg.get("graph_version", "v27.0")
    base = f"https://graph.facebook.com/{ver}"
    res = api_get(base, f"{cfg['ig_user_id']}/media", cfg["access_token"], {
        "fields": "id,caption,media_product_type,permalink,timestamp",
        "limit": limit,
    })
    for i, item in enumerate(res.get("data", []), 1):
        cap = (item.get("caption") or "(no caption)").replace("\n", " ")[:68]
        print(f"{i}. [{item.get('timestamp')}] ({item.get('media_product_type')}) {item.get('id')}")
        print(f"   {cap}")
        print(f"   {item.get('permalink')}")

def post_comment(base, media_id, tok, message):
    r = requests.post(
        f"{base}/{media_id}/comments",
        data={"message": message, "access_token": tok},
        timeout=30,
    ).json()
    if "error" in r:
        print(f"[INSTAGRAM COMMENT ERROR] {r['error']}")
    else:
        print(f"[INSTAGRAM] OK -> Comment #1 posted | Comment ID: {r.get('id')}")

def cmd_reel(cfg, video_path, caption="", trial=False, comment=""):
    p = Path(video_path).expanduser()
    if not p.is_file():
        sys.exit(f"[ERROR] Video not found: {p}")
    size = p.stat().st_size
    mb = size / (1024 * 1024)
    if mb > 24.0:
        print(f"[WARN] File is {mb:.1f} MB — Meta v27.0 resumable IG uploads are most reliable under ~20 MB.")

    ver = cfg.get("graph_version", "v27.0")
    base = f"https://graph.facebook.com/{ver}"
    ig_id = cfg["ig_user_id"]
    tok = cfg["access_token"]

    print("[1/4] Initializing Instagram Reel resumable container...")
    payload = {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": caption,
    }
    if trial:
        payload["trial_params"] = {"graduation_strategy": "MANUAL"}
    else:
        payload["share_to_feed"] = True

    init = requests.post(
        f"{base}/{ig_id}/media",
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        json=payload,
        timeout=60,
    ).json()
    if "id" not in init:
        sys.exit(f"[INSTAGRAM INIT ERROR] {init}")

    cid = init["id"]
    upload_uri = init.get("uri", f"https://rupload.facebook.com/ig-api-upload/{ver}/{cid}")

    print(f"[2/4] Streaming Reel ({mb:.1f} MB) to rupload.facebook.com...")
    with p.open("rb") as f:
        up = requests.post(
            upload_uri,
            headers={
                "Authorization": f"OAuth {tok}",
                "offset": "0",
                "file_size": str(size),
            },
            data=f,
            timeout=600,
        ).json()
    if not up.get("success", False):
        sys.exit(f"[INSTAGRAM UPLOAD ERROR] {up}")

    print("[3/4] Waiting for Meta to finish transcoding container...")
    status = "IN_PROGRESS"
    for attempt in range(1, 25):
        time.sleep(5)
        st = requests.get(
            f"{base}/{cid}",
            params={"fields": "status_code,status", "access_token": tok},
            timeout=30,
        ).json()
        status = st.get("status_code", "UNKNOWN")
        print(f"      Status ({attempt}/24): {status}")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            sys.exit(f"[INSTAGRAM PROCESSING FAILED] {st}")
    if status != "FINISHED":
        sys.exit(f"[INSTAGRAM TIMEOUT] Container {cid} still {status}; publish later with creation_id={cid}")

    print("[4/4] Publishing Instagram Reel...")
    pub = requests.post(
        f"{base}/{ig_id}/media_publish",
        data={"creation_id": cid, "access_token": tok},
        timeout=60,
    ).json()
    if "id" not in pub:
        sys.exit(f"[INSTAGRAM PUBLISH ERROR] {pub}")

    media_id = pub["id"]
    link_res = requests.get(
        f"{base}/{media_id}",
        params={"fields": "permalink", "access_token": tok},
        timeout=30,
    ).json()
    permalink = link_res.get("permalink", f"Media ID: {media_id}")
    tag = "Trial Reel" if trial else "Reel"
    print(f"[INSTAGRAM] OK -> {tag} published | ID: {media_id} | {permalink}")

    if comment:
        time.sleep(4)
        post_comment(base, media_id, tok, comment)

def main():
    ap = argparse.ArgumentParser(description="Authen Dom Instagram Graph API v27.0 CLI")
    ap.add_argument("--test", action="store_true", help="Verify IG connection & 24h quota")
    ap.add_argument("--reel", help="Path to local 9:16 vertical MP4")
    ap.add_argument("--text", default="", help="Reel caption")
    ap.add_argument("--trial", action="store_true", help="Publish as Trial Reel (non-followers only)")
    ap.add_argument("--comment", default="", help="Optional Comment #1 to attach after publishing")
    ap.add_argument("--recent", nargs="?", const=5, type=int, help="List N recent IG posts")
    ap.add_argument("--comment-id", help="Attach --comment to an existing IG media ID")
    args = ap.parse_args()

    cfg = load_ig()
    if args.test:
        cmd_test(cfg)
    elif args.recent is not None:
        cmd_recent(cfg, args.recent)
    elif args.comment_id and args.comment:
        base = f"https://graph.facebook.com/{cfg.get('graph_version', 'v27.0')}"
        post_comment(base, args.comment_id, cfg["access_token"], args.comment)
    elif args.reel:
        cmd_reel(cfg, args.reel, args.text, args.trial, args.comment)
    else:
        ap.print_help()

if __name__ == "__main__":
    main()
