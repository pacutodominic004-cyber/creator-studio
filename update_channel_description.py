#!/usr/bin/env python3
"""
Read-only preview & backup of current Authen Dom channel description:
  python3 ~/studio/scripts/update_channel_description.py

Push new description live (preserves country, keywords, trailer, language):
  python3 ~/studio/scripts/update_channel_description.py --apply

Push new description + upgraded SEO channel keywords live:
  python3 ~/studio/scripts/update_channel_description.py --apply --update-keywords

Optional: Set a public video as the channel trailer (e.g. AFTER NINE after 5 PM EAT):
  python3 ~/studio/scripts/update_channel_description.py --apply --set-trailer 6XuCxmZEFJQ
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

TOK_P    = os.path.expanduser("~/.config/studio/yt_token.json")
BACKUP_P = os.path.expanduser("~/studio/release_packs/channel_desc_backup.json")
os.makedirs(os.path.dirname(BACKUP_P), exist_ok=True)

APPLY           = "--apply" in sys.argv
UPDATE_KEYWORDS = "--update-keywords" in sys.argv
SET_TRAILER     = None
if "--set-trailer" in sys.argv:
    idx = sys.argv.index("--set-trailer")
    if idx + 1 < len(sys.argv):
        SET_TRAILER = sys.argv[idx + 1].strip()

NEW_DESCRIPTION = (
    "Authen Dom — Original Late Night Soul, R&B, and Amapiano in 4K Lyric Cinema. "
    "Dim the lights, put on headphones, and let the room slow down.\n\n"
    "Built for midnight drives, quiet rooms, and uninterrupted listening, every release is crafted "
    "from original lyrics, vocal direction, 24-bit mastering, and full-bleed 4K cinema visuals.\n\n"
    "EXPLORE THE DISCOGRAPHY:\n"
    "• AFTER NINE — 12-Track 4K Late Night Soul & R&B Album (Non-Stop Mix & Official Singles)\n"
    "• Good Enough To Stay — Neo-Soul & Emotional R&B Sessions\n"
    "• Monate Nation — Deep Log-Drum Amapiano & Yanos Anthems\n\n"
    "New official 4K lyric videos, non-stop album mixes, and late-night sessions drop regularly. "
    "Subscribe and turn on notifications to catch every release.\n\n"
    "Official Channel: @authendom"
)

NEW_KEYWORDS = (
    '"Authen Dom" "After Nine" "Late Night R&B" "Soul R&B" "R&B Slow Jams" '
    '"4K Lyric Video" "Neo Soul" "Full R&B Album" "Amapiano" "Monate Nation" '
    '"Yanos" "Good Enough To Stay" "Late Night Vibes" "Chill R&B Mix"'
)

def get_token():
    t = json.load(open(TOK_P, encoding="utf-8"))
    req = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode({
            "client_id": t["client_id"], "client_secret": t["client_secret"],
            "refresh_token": t["refresh_token"], "grant_type": "refresh_token",
        }).encode("utf-8"), method="POST"
    )
    return json.loads(urllib.request.urlopen(req, timeout=25).read())["access_token"]

def yt_req(method, url, tok, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Authorization": f"Bearer {tok}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

def main():
    assert len(NEW_DESCRIPTION) <= 1000, f"Description exceeds 1000 chars ({len(NEW_DESCRIPTION)})"
    assert len(NEW_KEYWORDS) <= 500, f"Keywords exceed 500 chars ({len(NEW_KEYWORDS)})"

    tok = get_token()
    res = yt_req(
        "GET",
        "https://www.googleapis.com/youtube/v3/channels?part=snippet,brandingSettings&mine=true",
        tok
    )
    items = res.get("items", [])
    if not items:
        raise SystemExit("No YouTube channel returned for authorized token.")

    ch = items[0]
    cid = ch["id"]
    sn = ch.get("snippet", {})
    cur_brand = ch.get("brandingSettings", {}).get("channel", {})

    # Save backup of current settings before any write
    backup_data = {
        "channel_id": cid,
        "title": sn.get("title", ""),
        "customUrl": sn.get("customUrl", ""),
        "current_branding_channel": cur_brand,
    }
    open(BACKUP_P, "w", encoding="utf-8").write(json.dumps(backup_data, indent=2))

    # Preserve every existing writable brandingSettings.channel property
    writable_keys = (
        "description",
        "keywords",
        "country",
        "defaultLanguage",
        "unsubscribedTrailer",
        "trackingAnalyticsAccountId",
    )
    updated_ch = {k: cur_brand[k] for k in writable_keys if k in cur_brand and cur_brand[k]}
    updated_ch["description"] = NEW_DESCRIPTION
    if UPDATE_KEYWORDS:
        updated_ch["keywords"] = NEW_KEYWORDS
    if SET_TRAILER:
        updated_ch["unsubscribedTrailer"] = SET_TRAILER

    print(f"=== CHANNEL: {sn.get('title')} ({sn.get('customUrl', cid)}) ===")
    print(f"Saved current backup -> {BACKUP_P}\n")

    print("--- CURRENT DESCRIPTION (BEFORE) ---")
    print(cur_brand.get("description") or "(empty)")
    print(f"\nCurrent keywords : {cur_brand.get('keywords') or '(none)'}")
    print(f"Current country  : {cur_brand.get('country') or '(unset)'}")
    print(f"Current trailer  : {cur_brand.get('unsubscribedTrailer') or '(unset)'}")

    print(f"\n--- NEW DESCRIPTION (AFTER | {len(NEW_DESCRIPTION)} / 1000 chars) ---")
    print(NEW_DESCRIPTION)
    if UPDATE_KEYWORDS:
        print(f"\nNew keywords ({len(NEW_KEYWORDS)} / 500 chars): {NEW_KEYWORDS}")
    if SET_TRAILER:
        print(f"New trailer video ID: {SET_TRAILER}")

    if not APPLY:
        print("\n[DRY-RUN ONLY — NO CHANGES MADE]")
        print("Push description only          : python3 ~/studio/scripts/update_channel_description.py --apply")
        print("Push description + SEO keywords: python3 ~/studio/scripts/update_channel_description.py --apply --update-keywords")
        return

    payload = {
        "id": cid,
        "brandingSettings": {
            "channel": updated_ch,
        },
    }
    try:
        out = yt_req("PUT", "https://www.googleapis.com/youtube/v3/channels?part=brandingSettings", tok, payload)
        saved_ch = out.get("brandingSettings", {}).get("channel", {})
        print("\n=== LIVE UPDATE SUCCEEDED! ===")
        print(f"Verified live description length : {len(saved_ch.get('description', ''))} chars")
        print(f"Verified live keywords           : {saved_ch.get('keywords', '(none)')}")
        print(f"Verified live country            : {saved_ch.get('country', '(unset)')}")
        print(f"Verified live trailer            : {saved_ch.get('unsubscribedTrailer', '(unset)')}")
    except urllib.error.HTTPError as e:
        print(f"\nUpdate failed (HTTP {e.code}):", e.read().decode("utf-8", errors="ignore"))

if __name__ == "__main__":
    main()
