#!/usr/bin/env python3
import json
import os
import re
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path
import requests

GRAPH_VERSION = os.environ.get("FB_GRAPH_VERSION", "v27.0")
BASE_URL = f"https://graph.facebook.com/{GRAPH_VERSION}"
CONFIG_DIR = Path.home() / ".config" / "studio"
FB_TOKEN_FILE = CONFIG_DIR / "fb_page_token.json"
SOCIAL_TOKENS_FILE = CONFIG_DIR / "social_tokens.json"
HUB_SCRIPT = Path.home() / "studio" / "scripts" / "studio_social_hub.py"


def fail(msg, payload=None):
    print(f"\n[ERROR] {msg}")
    if payload is not None:
        print(json.dumps(payload, indent=2))
    sys.exit(1)


def main():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    app_id = os.environ.get("FB_APP_ID") or input("Meta App ID: ").strip()
    app_secret = os.environ.get("FB_APP_SECRET") or input("Meta App Secret: ").strip()
    short_token = os.environ.get("FB_SHORT_TOKEN") or input("Short-lived User Token (EAA...): ").strip()
    target_page = os.environ.get("FB_TARGET_PAGE", "Authen Dom").strip()

    if not (app_id and app_secret and short_token):
        fail("App ID, App Secret, and Short-lived Token are all required.")

    # Step 1: Exchange short-lived user token -> 60-day long-lived user token
    print(f"[1/4] Exchanging short-lived token on Graph API {GRAPH_VERSION}...")
    r = requests.get(
        f"{BASE_URL}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_token,
        },
        timeout=30,
    )
    res = r.json()
    if "access_token" not in res:
        fail("Long-lived user token exchange failed.", res)

    long_user_token = res["access_token"]
    print("      -> Long-lived user token obtained.")

    # Step 2: Fetch Pages and permanent Page Access Tokens via /me/accounts
    print("[2/4] Fetching managed Facebook Pages...")
    r = requests.get(
        f"{BASE_URL}/me/accounts",
        params={
            "fields": "id,name,access_token,category,tasks",
            "access_token": long_user_token,
        },
        timeout=30,
    )
    acc = r.json()
    pages = acc.get("data", [])
    if not pages:
        fail("No Facebook Pages returned by /me/accounts. Check page opt-in.", acc)

    chosen = None
    for p in pages:
        if p.get("name", "").strip().lower() == target_page.lower():
            chosen = p
            break
    if chosen is None:
        if len(pages) == 1:
            chosen = pages[0]
        else:
            print("\nAvailable Pages:")
            for idx, p in enumerate(pages, 1):
                print(f"  {idx}. {p.get('name')} (ID: {p.get('id')})")
            pick = int(input("Pick Page number: ").strip()) - 1
            chosen = pages[pick]

    page_id = chosen["id"]
    page_name = chosen["name"]
    page_token = chosen["access_token"]
    print(f"      -> Selected Page: {page_name} (ID: {page_id})")

    # Step 3: Verify token is TYPE=PAGE and EXPIRES=NEVER via /debug_token
    print("[3/4] Verifying permanent Page Access Token...")
    dbg = requests.get(
        f"{BASE_URL}/debug_token",
        params={
            "input_token": page_token,
            "access_token": f"{app_id}|{app_secret}",
        },
        timeout=30,
    ).json().get("data", {})

    token_type = dbg.get("type", "UNKNOWN")
    expires_at = dbg.get("expires_at")
    is_valid = dbg.get("is_valid", False)
    scopes = dbg.get("scopes", [])
    exp_label = "NEVER (Permanent)" if expires_at == 0 else str(expires_at)
    print(f"      -> Valid: {is_valid} | Type: {token_type} | Expires: {exp_label}")
    print(f"      -> Scopes: {', '.join(scopes)}")

    if not is_valid:
        fail("Page token failed validation.", dbg)

    # Step 4: Save to standalone config + merge safely into social_tokens.json
    print("[4/4] Saving credentials locally (chmod 600)...")
    fb_record = {
        "app_id": app_id,
        "app_secret": app_secret,
        "page_id": page_id,
        "page_name": page_name,
        "page_access_token": page_token,
        "page_token": page_token,
        "access_token": page_token,
        "graph_version": GRAPH_VERSION,
        "scopes": scopes,
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    FB_TOKEN_FILE.write_text(json.dumps(fb_record, indent=2) + "\n", encoding="utf-8")
    os.chmod(FB_TOKEN_FILE, stat.S_IRUSR | stat.S_IWUSR)

    # Merge into ~/.config/studio/social_tokens.json without touching Telegram/Bluesky
    social_data = {}
    if SOCIAL_TOKENS_FILE.exists():
        try:
            social_data = json.loads(SOCIAL_TOKENS_FILE.read_text(encoding="utf-8"))
            if not isinstance(social_data, dict):
                social_data = {}
        except Exception:
            social_data = {}

    existing_fb = social_data.get("facebook", {})
    if not isinstance(existing_fb, dict):
        existing_fb = {}
    existing_fb.update(fb_record)
    social_data["facebook"] = existing_fb

    # Also detect if studio_social_hub.py uses any flat top-level fb_* keys
    if HUB_SCRIPT.exists():
        hub_src = HUB_SCRIPT.read_text(encoding="utf-8", errors="ignore")
        flat_map = {
            "fb_page_id": page_id,
            "fb_page_name": page_name,
            "fb_page_token": page_token,
            "fb_access_token": page_token,
            "fb_app_id": app_id,
            "fb_app_secret": app_secret,
            "facebook_page_id": page_id,
            "facebook_page_token": page_token,
            "facebook_access_token": page_token,
        }
        for k, v in flat_map.items():
            if re.search(rf'["\']{k}["\']', hub_src):
                social_data[k] = v

    SOCIAL_TOKENS_FILE.write_text(json.dumps(social_data, indent=2) + "\n", encoding="utf-8")
    os.chmod(SOCIAL_TOKENS_FILE, stat.S_IRUSR | stat.S_IWUSR)

    print(f"\n[OK] Saved standalone config: {FB_TOKEN_FILE}")
    print(f"[OK] Merged Facebook into:    {SOCIAL_TOKENS_FILE}")
    print(f"[OK] Preserved platforms:     {[k for k in social_data.keys() if not k.startswith('fb_')]}")


if __name__ == "__main__":
    main()
