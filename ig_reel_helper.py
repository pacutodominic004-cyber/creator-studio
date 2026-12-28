#!/usr/bin/env python3
"""Instagram Graph API v27.0 resumable Reels helper for multi-target posting."""
import json
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from net_session import (
    LOCAL_PROXY_HOST,
    LOCAL_PROXY_PORT,
    LOCAL_PROXY_URL,
    make_studio_session,
    request_with_retry,
)

CONFIG_DIR = Path.home() / ".config" / "studio"
SOCIAL_TOKENS_FILE = CONFIG_DIR / "social_tokens.json"

TARGET_IG_FILES = {
    "authen": CONFIG_DIR / "ig_tokens.json",
    "pacuto": CONFIG_DIR / "ig_pacuto_token.json",
}

TARGET_SOCIAL_IG_KEYS = {
    "authen": ("instagram", "ig_authen", "instagram_authen"),
    "pacuto": ("instagram_pacuto", "ig_pacuto", "pacuto_instagram", "pacuto_ig"),
}


def make_meta_session(use_proxy=True, retries=4, backoff=1.5, retry_post=False, quiet=False):
    """Thin wrapper around net_session.make_studio_session for backward compatibility."""
    return make_studio_session(
        use_proxy=use_proxy,
        retries=retries,
        backoff=backoff,
        retry_post=retry_post,
        quiet=quiet,
    )


def load_ig_creds(target="authen", optional=False):
    """Load Instagram credentials for the requested target without logging secrets."""
    cfg = None
    ig_file = TARGET_IG_FILES.get(target)
    if ig_file and ig_file.exists():
        cfg = json.loads(ig_file.read_text(encoding="utf-8"))
    elif SOCIAL_TOKENS_FILE.exists():
        social = json.loads(SOCIAL_TOKENS_FILE.read_text(encoding="utf-8"))
        for key in TARGET_SOCIAL_IG_KEYS.get(target, ()):
            candidate = social.get(key)
            if isinstance(candidate, dict) and candidate:
                cfg = candidate
                break

    if not cfg:
        if optional:
            return None
        expected = ig_file or (CONFIG_DIR / f"ig_{target}_token.json")
        print(f"[ERROR] No Instagram token config found for target '{target}' ({expected}).")
        sys.exit(1)

    ig_user_id = str(
        cfg.get("ig_user_id")
        or cfg.get("instagram_business_account_id")
        or cfg.get("ig_id")
        or cfg.get("id")
        or ""
    ).strip()
    token = (
        cfg.get("access_token")
        or cfg.get("ig_access_token")
        or cfg.get("page_access_token")
        or cfg.get("page_token")
        or cfg.get("user_access_token")
        or ""
    ).strip()
    username = (cfg.get("username") or cfg.get("ig_username") or "").strip().lstrip("@")
    ver = cfg.get("graph_version") or "v27.0"

    if not (ig_user_id and token):
        if optional:
            return None
        print(f"[ERROR] Missing ig_user_id or access_token in Instagram config for '{target}'.")
        sys.exit(1)

    return {
        "ig_user_id": ig_user_id,
        "token": token,
        "username": username,
        "graph_version": ver,
    }


def fetch_ig_identity(ig_user_id, token, ver="v27.0", session=None):
    """Read-only lookup of Instagram username and ID."""
    sess = session or make_meta_session()
    base = f"https://graph.facebook.com/{ver}"
    try:
        r = request_with_retry(
            sess,
            "GET",
            f"{base}/{ig_user_id}",
            params={"fields": "id,username,name", "access_token": token},
            timeout=20,
        ).json()
        if "error" not in r and r.get("id"):
            return {
                "id": str(r.get("id")),
                "username": (r.get("username") or "").lstrip("@"),
                "name": r.get("name") or "",
            }
    except Exception:
        pass
    return None


def publish_ig_reel(ig_creds, reel_path, caption="", poll_interval=5, max_wait=180, session=None):
    """Upload and publish a local MP4 as an Instagram Reel via Graph API resumable upload."""
    p = Path(reel_path).expanduser()
    if not p.is_file():
        print(f"[ERROR] IG Reel file not found: {p}")
        sys.exit(1)

    sess = session or make_meta_session()
    ig_user_id = ig_creds["ig_user_id"]
    token = ig_creds["token"]
    ver = ig_creds.get("graph_version", "v27.0")
    username = ig_creds.get("username", "")
    base = f"https://graph.facebook.com/{ver}"
    file_size = p.stat().st_size
    mb = file_size / (1024 * 1024)

    label = f"@{username} ({ig_user_id})" if username else ig_user_id
    print(f"[TARGET] Instagram Account: {label}")

    # Step 1: Initialize resumable Reel container
    print("[IG 1/4] Initializing Instagram Reel resumable upload container...")
    init = sess.post(
        f"{base}/{ig_user_id}/media",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": caption,
            "share_to_feed": True,
        },
        timeout=60,
    ).json()
    if "id" not in init:
        err = init.get("error", init)
        print(f"[ERROR] Instagram Reel container init failed: {err}")
        sys.exit(1)

    container_id = init["id"]
    upload_uri = init.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{ver}/{container_id}"

    # Step 2: Stream local MP4 binary to returned upload URI
    print(f"[IG 2/4] Streaming IG Reel ({mb:.1f} MB)...")
    headers = {
        "Authorization": f"OAuth {token}",
        "offset": "0",
        "file_size": str(file_size),
    }
    with p.open("rb") as f:
        up = sess.post(upload_uri, headers=headers, data=f, timeout=600).json()
    if not up.get("success", False):
        print(f"[ERROR] Instagram Reel binary upload failed: {up}")
        sys.exit(1)

    # Step 3: Poll container processing status every 5s until FINISHED
    max_polls = max(1, max_wait // poll_interval)
    print("[IG 3/4] Polling Instagram Reel container status...")
    status_code = "IN_PROGRESS"
    for attempt in range(1, max_polls + 1):
        time.sleep(poll_interval)
        st = request_with_retry(
            sess,
            "GET",
            f"{base}/{container_id}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=30,
        ).json()
        if "error" in st:
            print(f"[ERROR] Instagram status poll failed: {st['error']}")
            sys.exit(1)
        status_code = st.get("status_code", "UNKNOWN")
        detail = st.get("status", "")
        extra = f" | {detail}" if detail and detail != status_code else ""
        print(f"        IG Status ({attempt}/{max_polls}): {status_code}{extra}")
        if status_code == "FINISHED":
            break
        if status_code in ("ERROR", "EXPIRED"):
            print(f"[ERROR] Instagram Reel processing aborted ({status_code}): {st}")
            sys.exit(1)

    if status_code != "FINISHED":
        print(f"[ERROR] Instagram Reel timed out in state {status_code} (container_id={container_id}).")
        sys.exit(1)

    # Step 4: Publish finished container
    print("[IG 4/4] Publishing Instagram Reel...")
    pub = sess.post(
        f"{base}/{ig_user_id}/media_publish",
        data={"creation_id": container_id, "access_token": token},
        timeout=60,
    ).json()
    if "id" not in pub:
        print(f"[ERROR] Instagram Reel publish failed: {pub.get('error', pub)}")
        sys.exit(1)

    media_id = pub["id"]
    print(f"[OK] Instagram Reel published | IG Media ID: {media_id}")
    return media_id
