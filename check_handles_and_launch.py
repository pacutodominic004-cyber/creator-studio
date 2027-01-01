#!/usr/bin/env python3
"""
1) Check @authendom availability & write copy-paste signup card:
   python3 ~/studio/scripts/check_handles_and_launch.py

2) Open a specific platform's sign-up page straight from Termux:
   python3 ~/studio/scripts/check_handles_and_launch.py --open bsky
   python3 ~/studio/scripts/check_handles_and_launch.py --open ig
   python3 ~/studio/scripts/check_handles_and_launch.py --open fb
   python3 ~/studio/scripts/check_handles_and_launch.py --open tt
   python3 ~/studio/scripts/check_handles_and_launch.py --open sc
"""
import os, subprocess, sys, urllib.error, urllib.request

HANDLE = "authendom"
OUT_DIR = "/sdcard/Download/Authen_Dom_Branding"
os.makedirs(OUT_DIR, exist_ok=True)

SIGNUP_URLS = {
    "bsky": "https://bsky.app/",
    "tg":   "https://t.me/BotFather",
    "fb":   "https://www.facebook.com/pages/creation/",
    "ig":   "https://www.instagram.com/accounts/emailsignup/",
    "tt":   "https://www.tiktok.com/signup",
    "sc":   "https://soundcloud.com/signin",
}

def http_code(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36"
    })
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read(60000).decode("utf-8", errors="ignore")
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, e.read(10000).decode("utf-8", errors="ignore")
    except Exception as e:
        return -1, str(e)

def check_all():
    print(f"=== CHECKING HANDLE AVAILABILITY FOR @{HANDLE} ===\n")

    # 1. Bluesky (exact official public ATProto resolver)
    c, _ = http_code(f"https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle?handle={HANDLE}.bsky.social")
    bsky_st = "AVAILABLE" if c == 400 else ("TAKEN" if c == 200 else f"CHECK IN APP (HTTP {c})")
    print(f"  Bluesky    ({HANDLE}.bsky.social) : {bsky_st}")

    # 2. Telegram public username check
    c, body = http_code(f"https://t.me/{HANDLE}")
    if c == 200 and 'tgme_page_title' in body:
        tg_st = "TAKEN"
    elif c == 200:
        tg_st = "LIKELY AVAILABLE"
    else:
        tg_st = f"CHECK IN APP (HTTP {c})"
    print(f"  Telegram   (t.me/{HANDLE})        : {tg_st}")

    # 3. SoundCloud
    c, _ = http_code(f"https://soundcloud.com/{HANDLE}")
    sc_st = "AVAILABLE" if c == 404 else ("TAKEN" if c == 200 else f"CHECK IN APP (HTTP {c})")
    print(f"  SoundCloud (soundcloud.com/{HANDLE}) : {sc_st}")

    # 4. TikTok & Instagram (often return login walls to automated probes)
    print(f"  Instagram  (@{HANDLE})            : VERIFY INSIDE INSTAGRAM APP (login wall)")
    print(f"  TikTok     (@{HANDLE})            : VERIFY INSIDE TIKTOK APP (login wall)")
    print(f"  Facebook   (Page: Authen Dom)     : CREATE INSIDE FACEBOOK APP")

    card_path = os.path.join(OUT_DIR, "00_Authen_Dom_Signup_Copy_Paste.txt")
    card = (
        "=============================================================\n"
        "  AUTHEN DOM — UNIFIED SIGN-UP COPY-PASTE CARD\n"
        "=============================================================\n\n"
        "DISPLAY NAME : Authen Dom\n"
        "HANDLE       : authendom  (fallback: authendommusic)\n"
        "CATEGORY     : Musician/band\n"
        "WEBSITE LINK : https://youtube.com/@authendom\n"
        "DP IMAGE     : Download/Authen_Dom_Branding/02_Authen_Dom_DP_Obsidian_Gold.jpg\n"
        "COVER BANNER : Download/Authen_Dom_Branding/04_Authen_Dom_YouTube_Banner_2560x1440.jpg\n\n"
        "--- SHORT BIO (Instagram, Bluesky, TikTok) ---\n"
        "Original Late Night Soul, R&B & Amapiano in 4K Lyric Cinema.\n"
        "New 12-track album AFTER NINE out on YouTube.\n"
        "Dim the lights & press play.\n\n"
        "--- EXTENDED BIO (Facebook Page & Telegram Channel) ---\n"
        "Authen Dom — Original Late Night Soul, R&B, and Amapiano crafted in 24-bit audio & 4K Lyric Cinema.\n\n"
        "• AFTER NINE (12-Track 4K Late Night Soul & R&B Album)\n"
        "• Good Enough To Stay (Neo-Soul Sessions)\n"
        "• Monate Nation (Amapiano & Yanos Anthems)\n\n"
        "Full 4K releases on YouTube: https://youtube.com/@authendom\n"
    )
    open(card_path, "w", encoding="utf-8").write(card)
    print(f"\nSaved copy-paste card -> {card_path}")
    print("Open any sign-up page in 1 tap: python3 ~/studio/scripts/check_handles_and_launch.py --open bsky")

if "--open" in sys.argv:
    idx = sys.argv.index("--open")
    key = sys.argv[idx + 1].lower() if idx + 1 < len(sys.argv) else ""
    if key not in SIGNUP_URLS:
        raise SystemExit("Choose one of: " + ", ".join(SIGNUP_URLS.keys()))
    url = SIGNUP_URLS[key]
    print(f"Opening {url} ...")
    subprocess.run(["termux-open-url", url])
else:
    check_all()
