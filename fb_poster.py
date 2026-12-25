#!/usr/bin/env python3
import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from ig_reel_helper import fetch_ig_identity, load_ig_creds, make_meta_session, publish_ig_reel

EAT = timezone(timedelta(hours=3))
CONFIG_DIR = Path.home() / ".config" / "studio"
FB_TOKEN_FILE = CONFIG_DIR / "fb_page_token.json"
FB_PACUTO_TOKEN_FILE = CONFIG_DIR / "fb_pacuto_token.json"
SOCIAL_TOKENS_FILE = CONFIG_DIR / "social_tokens.json"

TARGET_FB_FILES = {
    "authen": FB_TOKEN_FILE,
    "pacuto": FB_PACUTO_TOKEN_FILE,
}

TARGET_SOCIAL_FB_KEYS = {
    "authen": ("facebook",),
    "pacuto": ("facebook_pacuto", "fb_pacuto", "pacuto_facebook", "pacuto"),
}


def load_creds(target="authen"):
    cfg = None
    tok_file = TARGET_FB_FILES[target]
    if tok_file.exists():
        cfg = json.loads(tok_file.read_text(encoding="utf-8"))
    elif SOCIAL_TOKENS_FILE.exists():
        social = json.loads(SOCIAL_TOKENS_FILE.read_text(encoding="utf-8"))
        for key in TARGET_SOCIAL_FB_KEYS[target]:
            candidate = social.get(key)
            if isinstance(candidate, dict) and candidate:
                cfg = candidate
                break

    if not cfg:
        hint = "Run fb_setup_permanent.py first." if target == "authen" else f"Expected {tok_file}."
        print(f"[ERROR] No Facebook token file found for target '{target}'. {hint}")
        sys.exit(1)

    token = cfg.get("page_access_token") or cfg.get("page_token") or cfg.get("access_token")
    page_id = str(cfg.get("page_id") or cfg.get("id") or "").strip()
    page_name = (cfg.get("page_name") or cfg.get("name") or "").strip()
    ver = cfg.get("graph_version") or "v27.0"
    if not (token and page_id):
        print(f"[ERROR] Missing page_id or page_access_token in config for target '{target}'.")
        sys.exit(1)
    return cfg, page_id, token, ver, page_name


def resolve_page_name(page_id, token, ver, cached_name="", session=None):
    if cached_name:
        return cached_name
    sess = session or make_meta_session()
    try:
        r = sess.get(
            f"https://graph.facebook.com/{ver}/{page_id}",
            params={"fields": "name", "access_token": token},
            timeout=15,
        ).json()
        if r.get("name"):
            return r["name"]
    except Exception:
        pass
    return "Unknown Page"


def announce_target(page_name, page_id, token, ver, session=None):
    resolved = resolve_page_name(page_id, token, ver, page_name, session=session)
    print(f"[TARGET] Facebook Page: {resolved} ({page_id})")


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


def whoami(target, cfg, page_id, token, ver, page_name="", session=None):
    sess = session or make_meta_session()
    base = f"https://graph.facebook.com/{ver}"
    data = sess.get(
        f"{base}/{page_id}",
        params={
            "fields": "id,name,username,instagram_business_account{id,username},connected_instagram_account{id,username}",
            "access_token": token,
        },
        timeout=30,
    ).json()
    if "error" in data:
        # Fallback if IG fields are unavailable on the token scopes
        data = sess.get(
            f"{base}/{page_id}",
            params={"fields": "id,name,username", "access_token": token},
            timeout=30,
        ).json()
        if "error" in data:
            print(f"[WHOAMI] FAIL: {data['error'].get('message')}")
            sys.exit(1)

    resolved_name = data.get("name") or page_name or "N/A"
    resolved_id = str(data.get("id") or page_id)
    username = data.get("username") or cfg.get("username") or ""
    username_disp = f"@{username.lstrip('@')}" if username else "N/A"

    ig_acc = data.get("instagram_business_account") or data.get("connected_instagram_account") or {}
    ig_id = str(ig_acc.get("id") or "").strip()
    ig_user = (ig_acc.get("username") or "").strip().lstrip("@")

    ig_creds = load_ig_creds(target, optional=True)
    if ig_creds:
        if not ig_id:
            ig_id = ig_creds["ig_user_id"]
        if not ig_user:
            live_ig = fetch_ig_identity(
                ig_creds["ig_user_id"],
                ig_creds["token"],
                ig_creds["graph_version"],
                session=sess,
            )
            ig_user = (live_ig or {}).get("username") or ig_creds.get("username") or ""

    if ig_id and ig_user:
        ig_disp = f"@{ig_user} ({ig_id})"
    elif ig_id:
        ig_disp = f"(ID: {ig_id})"
    elif ig_user:
        ig_disp = f"@{ig_user}"
    else:
        ig_disp = "None linked"

    print(f"[WHOAMI] Target      : {target}")
    print(f"         Page Name   : {resolved_name}")
    print(f"         Page ID     : {resolved_id}")
    print(f"         Username    : {username_disp}")
    print(f"         Linked IG   : {ig_disp}")


def test_connection(cfg, page_id, token, ver, session=None):
    sess = session or make_meta_session()
    base = f"https://graph.facebook.com/{ver}"
    r = sess.get(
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
        dbg = sess.get(
            f"{base}/debug_token",
            params={"input_token": token, "access_token": f"{app_id}|{app_secret}"},
            timeout=30,
        ).json().get("data", {})
        exp = "NEVER" if dbg.get("expires_at") == 0 else str(dbg.get("expires_at"))
        print(f"           Token Type: {dbg.get('type')} | Expires: {exp} | Scopes: {', '.join(dbg.get('scopes', []))}")


def post_text(page_id, token, ver, text, link=None, sched_ts=None, page_name="", session=None):
    sess = session or make_meta_session()
    announce_target(page_name, page_id, token, ver, session=sess)
    base = f"https://graph.facebook.com/{ver}"
    payload = {"message": text, "access_token": token}
    if link:
        payload["link"] = link
    if sched_ts:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = sched_ts
    r = sess.post(f"{base}/{page_id}/feed", data=payload, timeout=60).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    print(f"[OK] Post created | ID: {r.get('id')}")


def post_photo(page_id, token, ver, photo_path, text="", sched_ts=None, page_name="", session=None):
    p = Path(photo_path).expanduser()
    if not p.exists():
        print(f"[ERROR] Photo not found: {p}")
        sys.exit(1)
    sess = session or make_meta_session()
    announce_target(page_name, page_id, token, ver, session=sess)
    base = f"https://graph.facebook.com/{ver}"
    payload = {"caption": text, "access_token": token}
    if sched_ts:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = sched_ts
    with p.open("rb") as f:
        r = sess.post(f"{base}/{page_id}/photos", data=payload, files={"source": f}, timeout=120).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    print(f"[OK] Photo posted | ID: {r.get('post_id') or r.get('id')}")


def post_video(page_id, token, ver, video_path, title="", text="", sched_ts=None, page_name="", session=None):
    p = Path(video_path).expanduser()
    if not p.exists():
        print(f"[ERROR] Video not found: {p}")
        sys.exit(1)
    sess = session or make_meta_session()
    announce_target(page_name, page_id, token, ver, session=sess)
    url = f"https://graph-video.facebook.com/{ver}/{page_id}/videos"
    payload = {"description": text, "access_token": token}
    if title:
        payload["title"] = title
    if sched_ts:
        payload["published"] = "false"
        payload["scheduled_publish_time"] = sched_ts
    print(f"[UPLOAD] Uploading video ({p.stat().st_size / (1024*1024):.1f} MB)...")
    with p.open("rb") as f:
        r = sess.post(url, data=payload, files={"source": f}, timeout=600).json()
    if "error" in r:
        print(f"[ERROR] {r['error']}")
        sys.exit(1)
    print(f"[OK] Video uploaded | ID: {r.get('id')}")


def _summarize_copyright(cp_info):
    if not cp_info:
        return "none", []
    warnings = []
    cp_state = "unknown"
    status_val = cp_info.get("status")
    if isinstance(status_val, dict):
        cp_state = str(status_val.get("status") or "unknown")
        if status_val.get("matches_found"):
            warnings.append("copyright matches found")
    elif isinstance(status_val, str):
        cp_state = status_val

    for key in ("copyright_matches", "matches", "warnings"):
        items = cp_info.get(key)
        if isinstance(items, list) and items:
            warnings.append(f"{len(items)} {key}: {items}")
        elif isinstance(items, dict) and items.get("data"):
            warnings.append(f"{len(items['data'])} {key}: {items['data']}")

    return cp_state, warnings


def poll_reel_status(video_id, token, ver, draft=False, scheduled=False, interval=5, timeout_s=90, session=None):
    sess = session or make_meta_session()
    base = f"https://graph.facebook.com/{ver}"
    fields = "status,copyright_check_information"
    max_polls = max(1, timeout_s // interval)
    print(f"[4/4] Polling Facebook Reel status every {interval}s (up to {timeout_s}s)...")

    for attempt in range(1, max_polls + 1):
        time.sleep(interval)
        res = sess.get(
            f"{base}/{video_id}",
            params={"fields": fields, "access_token": token},
            timeout=30,
        ).json()
        if "error" in res and "copyright_check_information" in fields:
            fields = "status"
            res = sess.get(
                f"{base}/{video_id}",
                params={"fields": fields, "access_token": token},
                timeout=30,
            ).json()
        if "error" in res:
            print(f"      [POLL {attempt}/{max_polls}] Error: {res['error'].get('message', res['error'])}")
            return

        st = res.get("status") or {}
        video_status = st.get("video_status", "unknown")
        pub_phase = st.get("publishing_phase") or {}
        publish_status = pub_phase.get("publish_status", "unknown")
        cp_state, cp_warnings = _summarize_copyright(res.get("copyright_check_information"))

        print(
            f"      [POLL {attempt}/{max_polls}] video_status={video_status} | "
            f"publishing_phase.publish_status={publish_status} | copyright={cp_state}"
        )
        for w in cp_warnings:
            print(f"      [COPYRIGHT WARNING] {w}")

        if video_status in ("error", "expired") or publish_status == "error":
            print(f"[WARN] Reel processing reported error state: {st}")
            return

        cp_pending = cp_state.lower() in ("in_progress", "processing", "started")
        if video_status == "ready" and not cp_pending:
            if draft or scheduled or publish_status in ("complete", "published"):
                return


def post_reel(page_id, token, ver, reel_path, text="", sched_ts=None, draft=False, ai_generated=False, page_name="", session=None):
    if draft and sched_ts:
        print("[ERROR] --draft cannot be combined with --schedule.")
        sys.exit(1)
    p = Path(reel_path).expanduser()
    if not p.exists():
        print(f"[ERROR] Reel not found: {p}")
        sys.exit(1)

    sess = session or make_meta_session()
    announce_target(page_name, page_id, token, ver, session=sess)
    file_size = p.stat().st_size
    base = f"https://graph.facebook.com/{ver}"

    print("[1/4] Initializing Facebook Reel upload session...")
    start = sess.post(
        f"{base}/{page_id}/video_reels",
        params={"upload_phase": "start", "access_token": token},
        timeout=60,
    ).json()
    if "video_id" not in start:
        print(f"[ERROR] Reel start failed: {start}")
        sys.exit(1)

    video_id = start["video_id"]
    upload_url = start.get("upload_url", f"https://rupload.facebook.com/video-upload/{ver}/{video_id}")

    print(f"[2/4] Streaming Reel ({file_size / (1024*1024):.1f} MB)...")
    headers = {
        "Authorization": f"OAuth {token}",
        "offset": "0",
        "file_size": str(file_size),
    }
    with p.open("rb") as f:
        up = sess.post(upload_url, headers=headers, data=f, timeout=600).json()
    if not up.get("success", False):
        print(f"[ERROR] Reel binary upload failed: {up}")
        sys.exit(1)

    state = "DRAFT" if draft else ("SCHEDULED" if sched_ts else "PUBLISHED")
    print(f"[3/4] Finalizing Reel (video_state={state})...")
    finish_params = {
        "upload_phase": "finish",
        "video_id": video_id,
        "video_state": state,
        "description": text,
        "access_token": token,
    }
    if sched_ts:
        finish_params["scheduled_publish_time"] = sched_ts
    if ai_generated:
        finish_params["is_ai_generated"] = "true"

    fin = sess.post(f"{base}/{page_id}/video_reels", params=finish_params, timeout=120).json()
    if "error" in fin:
        print(f"[ERROR] Reel finish failed: {fin}")
        sys.exit(1)

    label = "saved as DRAFT" if draft else ("scheduled" if sched_ts else "published")
    print(f"[OK] Reel {label} | Video ID: {video_id} | Response: {fin}")
    poll_reel_status(video_id, token, ver, draft=draft, scheduled=bool(sched_ts), session=sess)
    return video_id


def list_recent(page_id, token, ver, limit=5, session=None):
    sess = session or make_meta_session()
    base = f"https://graph.facebook.com/{ver}"
    r = sess.get(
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


def delete_post(page_id, token, ver, post_id, page_name="", session=None):
    sess = session or make_meta_session()
    announce_target(page_name, page_id, token, ver, session=sess)
    base = f"https://graph.facebook.com/{ver}"
    r = sess.delete(f"{base}/{post_id}", params={"access_token": token}, timeout=30).json()
    if r.get("success"):
        print(f"[OK] Deleted post {post_id}")
    else:
        print(f"[ERROR] Delete failed: {r}")
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description="Multi-Page Facebook + Instagram Reels CLI (Graph API v27.0)")
    ap.add_argument("--target", choices=["authen", "pacuto"], default="authen", help="Target Page profile (default: authen)")
    ap.add_argument("--whoami", action="store_true", help="Read-only: print loaded Page and linked IG identity")
    ap.add_argument("--test", action="store_true", help="Verify Page token and print status")
    ap.add_argument("--text", default="", help="Post message / caption")
    ap.add_argument("--title", default="", help="Video title (optional)")
    ap.add_argument("--link", default=None, help="Attach URL to text post")
    ap.add_argument("--photo", default=None, help="Path to local image file")
    ap.add_argument("--video", default=None, help="Path to local landscape/standard video")
    ap.add_argument("--reel", default=None, help="Path to local 9:16 vertical Reel MP4")
    ap.add_argument("--draft", action="store_true", help="Finalize --reel as video_state=DRAFT")
    ap.add_argument("--ai-generated", action="store_true", help="Pass is_ai_generated=true when finalizing --reel")
    ap.add_argument("--ig-reel", action="store_true", help="Also publish --reel to linked Instagram account via resumable upload")
    ap.add_argument("--ig-only", action="store_true", help="Skip Facebook and publish --reel ONLY to the target's linked Instagram account")
    ap.add_argument("--schedule", default=None, help="Schedule time in EAT 'YYYY-MM-DD HH:MM' or Unix timestamp")
    ap.add_argument("--recent", nargs="?", const=5, type=int, help="List N recent Page posts")
    ap.add_argument("--delete", default=None, help="Delete a Page post by ID")
    args = ap.parse_args()

    if args.ig_reel and not args.reel:
        print("[ERROR] --ig-reel must be used alongside --reel <path.mp4>.")
        sys.exit(1)
    if args.ig_only and not args.reel:
        print("[ERROR] --ig-only must be used alongside --reel <path.mp4>.")
        sys.exit(1)
    if args.ig_only and (args.draft or args.schedule):
        print("[ERROR] --ig-only cannot be combined with --draft or --schedule.")
        sys.exit(1)

    if args.ig_only:
        session = make_meta_session()
        ig_creds = load_ig_creds(args.target)
        ig_user_id = ig_creds["ig_user_id"]
        ig_username = ig_creds.get("username") or ""
        if not ig_username:
            live_ig = fetch_ig_identity(
                ig_user_id,
                ig_creds["token"],
                ig_creds["graph_version"],
                session=session,
            )
            ig_username = (live_ig or {}).get("username") or ""
            if ig_username:
                ig_creds["username"] = ig_username
        ig_label = f"@{ig_username} ({ig_user_id})" if ig_username else f"({ig_user_id})"
        print(f"[TARGET] Instagram ONLY: {ig_label}")
        publish_ig_reel(ig_creds, args.reel, caption=args.text, session=session)
        return

    cfg, page_id, token, ver, page_name = load_creds(args.target)
    sched_ts = parse_schedule_eat(args.schedule)

    has_action = any([
        args.whoami,
        args.test,
        args.recent is not None,
        args.delete,
        args.reel,
        args.video,
        args.photo,
        args.text,
        args.link,
    ])
    if not has_action:
        ap.print_help()
        return

    session = make_meta_session()

    if args.whoami:
        whoami(args.target, cfg, page_id, token, ver, page_name, session=session)
    elif args.test:
        test_connection(cfg, page_id, token, ver, session=session)
    elif args.recent is not None:
        list_recent(page_id, token, ver, args.recent, session=session)
    elif args.delete:
        delete_post(page_id, token, ver, args.delete, page_name, session=session)
    elif args.reel:
        post_reel(
            page_id,
            token,
            ver,
            args.reel,
            args.text,
            sched_ts,
            draft=args.draft,
            ai_generated=args.ai_generated,
            page_name=page_name,
            session=session,
        )
        if args.ig_reel:
            ig_creds = load_ig_creds(args.target)
            publish_ig_reel(ig_creds, args.reel, caption=args.text, session=session)
    elif args.video:
        post_video(page_id, token, ver, args.video, args.title, args.text, sched_ts, page_name=page_name, session=session)
    elif args.photo:
        post_photo(page_id, token, ver, args.photo, args.text, sched_ts, page_name=page_name, session=session)
    elif args.text or args.link:
        post_text(page_id, token, ver, args.text, args.link, sched_ts, page_name=page_name, session=session)


if __name__ == "__main__":
    main()
