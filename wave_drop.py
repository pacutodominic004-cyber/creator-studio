#!/usr/bin/env python3
"""5-Platform drop-day dispatcher for AFTER NINE SESSIONS (#02-#06): TG + Bluesky + IG + TikTok + FB Comment #1."""
import argparse, json, os, subprocess, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path

OUT_DIR = Path("/sdcard/Download/After_Nine_Shorts")
YT_SHORT = "https://youtu.be/6XuCxmZEFJQ"
YT_FULL = "https://www.youtube.com/watch?v=6XuCxmZEFJQ"

SESSIONS = {
    "01": {
        "ep": "#02", "slug": "Dance_With_Me_Real_Slow", "title": "Dance With Me Real Slow",
        "social": (
            "AFTER NINE SESSIONS #02 — Dance With Me Real Slow.\n\n"
            "Candlelight, slow pulse, zero rush. Full 12-track 4K album below.\n\n"
            "Drop 09:00 if you still take your time.\n\n"
            "#AuthenDom #AfterNine #RnB #SoulMusic #MusicSky"
        ),
        "ig": (
            "Everything moves too fast all day. This song was built to pull the tempo all the way back down.\n\n"
            "'Dance With Me Real Slow' — the candlelit opener from AFTER NINE (full 38-min 4K Lyric Cinema album linked in bio / YouTube @authendom).\n\n"
            "Drop '09:00' below if you're listening with headphones tonight.\n\n"
            "#AuthenDom #AfterNine #LateNightRnB #SoulMusic #RnBReels"
        ),
        "tiktok": (
            "AFTER NINE SESSIONS #02 — Dance With Me Real Slow. Everything moves too fast all day; "
            "this pulls the tempo back down. Full 4K album on YouTube (@authendom). Drop 09:00 if "
            "you're listening with headphones. #AuthenDom #AfterNine #LateNightRnB #SoulMusic #RnB"
        ),
        "rel": "Authen Dom - Dance With Me Real Slow (or AFTER NINE Full Album)",
    },
    "02": {
        "ep": "#03", "slug": "Dont_Go_Inside_Yet", "title": "Don't Go Inside Yet",
        "social": (
            "AFTER NINE SESSIONS #03 — Don't Go Inside Yet.\n\n"
            "Those last five minutes outside the door when neither of you wants the night to end. Full 4K album below.\n\n"
            "Drop 09:00 if you know that feeling.\n\n"
            "#AuthenDom #AfterNine #RnB #SoulMusic #MusicSky"
        ),
        "ig": (
            "For those last five minutes outside the door when neither of you wants the night to end.\n\n"
            "'Don't Go Inside Yet' — Track 02 from AFTER NINE (full 38-min 4K Lyric Cinema album linked in bio / YouTube @authendom).\n\n"
            "Send this to someone you never want to rush goodbye with, or drop '09:00' below.\n\n"
            "#AuthenDom #AfterNine #SlowJam #LateNightRnB #RnBReels"
        ),
        "tiktok": (
            "AFTER NINE SESSIONS #03 — Don't Go Inside Yet. For those last five minutes outside the door "
            "when nobody wants to say goodnight. Full 4K album on YouTube (@authendom). Drop 09:00 below. "
            "#AuthenDom #AfterNine #SlowJam #LateNightRnB #SoulMusic"
        ),
        "rel": "Authen Dom - Don't Go Inside Yet (or AFTER NINE Full Album)",
    },
    "07": {
        "ep": "#04", "slug": "Say_My_Name_Again", "title": "Say My Name Again",
        "social": (
            "AFTER NINE SESSIONS #04 — Say My Name Again.\n\n"
            "Act II intimacy—close-mic soul built strictly for headphones after dark. Full 38-min 4K album below.\n\n"
            "Drop 09:00 if you are tuned in.\n\n"
            "#AuthenDom #AfterNine #RnB #SoulMusic #MusicSky"
        ),
        "ig": (
            "Close-mic warmth, dim room, zero distractions—built strictly for headphones after dark.\n\n"
            "'Say My Name Again' — the Act II centerpiece from AFTER NINE (full 38-min 4K Lyric Cinema album linked in bio / YouTube @authendom).\n\n"
            "Drop '09:00' below if you still play full albums straight through.\n\n"
            "#AuthenDom #AfterNine #NeoSoul #LateNightRnB #RnBReels"
        ),
        "tiktok": (
            "AFTER NINE SESSIONS #04 — Say My Name Again. Close-mic warmth built strictly for headphones "
            "after dark. Full 38-min 4K album on YouTube (@authendom). Drop 09:00 if you still play "
            "albums straight through. #AuthenDom #AfterNine #NeoSoul #LateNightRnB #SoulMusic"
        ),
        "rel": "Authen Dom - AFTER NINE (Full Album)",
    },
    "05": {
        "ep": "#05", "slug": "Still_Thinking_Bout_Last_Night", "title": "Still Thinking Bout Last Night",
        "social": (
            "AFTER NINE SESSIONS #05 — Still Thinking Bout Last Night.\n\n"
            "Midnight nostalgia to close out the year with calm instead of noise. Full 4K album below.\n\n"
            "Drop 09:00 heading into 2027.\n\n"
            "#AuthenDom #AfterNine #RnB #SoulMusic #MusicSky"
        ),
        "ig": (
            "Closing out the year with calm instead of chaos.\n\n"
            "'Still Thinking Bout Last Night' — late-night nostalgia from AFTER NINE (full 38-min 4K Lyric Cinema album linked in bio / YouTube @authendom).\n\n"
            "Drop '09:00' below if you're stepping into 2027 protecting your peace.\n\n"
            "#AuthenDom #AfterNine #LateNightRnB #SoulMusic #RnBReels"
        ),
        "tiktok": (
            "AFTER NINE SESSIONS #05 — Still Thinking Bout Last Night. Closing out the year with calm "
            "instead of noise. Full 4K album on YouTube (@authendom). Drop 09:00 stepping into 2027. "
            "#AuthenDom #AfterNine #LateNightRnB #SoulMusic #RnB"
        ),
        "rel": "Authen Dom - Still Thinking Bout Last Night (or AFTER NINE Full Album)",
    },
    "12": {
        "ep": "#06", "slug": "Stay_Right_Where_You_Are", "title": "Stay Right Where You Are",
        "social": (
            "AFTER NINE SESSIONS #06 — Stay Right Where You Are.\n\n"
            "The closing chapter of AFTER NINE—choosing stillness over chaos. Full 4K album below.\n\n"
            "Drop 09:00 if you played the whole wave.\n\n"
            "#AuthenDom #AfterNine #RnB #SoulMusic #MusicSky"
        ),
        "ig": (
            "The final chapter of AFTER NINE—choosing stillness over noise and staying right where peace lives.\n\n"
            "'Stay Right Where You Are' — Track 12 from our 4K Lyric Cinema album (linked in bio / YouTube @authendom).\n\n"
            "Drop '09:00' below if you rode with all 6 AFTER NINE SESSIONS.\n\n"
            "#AuthenDom #AfterNine #LateNightRnB #SoulMusic #RnBReels"
        ),
        "tiktok": (
            "AFTER NINE SESSIONS #06 — Stay Right Where You Are. The closing chapter of AFTER NINE—choosing "
            "stillness over chaos. Full 4K album on YouTube (@authendom). Drop 09:00 if you caught all 6. "
            "#AuthenDom #AfterNine #LateNightRnB #SoulMusic #RnB"
        ),
        "rel": "Authen Dom - AFTER NINE (Full Album)",
    },
}

def attach_fb_comment(title):
    cfg_path = Path.home() / ".config/studio/fb_page_token.json"
    if not cfg_path.exists():
        print("[FB COMMENT] Skipped — fb_page_token.json not found.")
        return
    cfg = json.loads(cfg_path.read_text())
    page_id = str(cfg.get("page_id", "1510166482182362"))
    tok = next((v for k, v in cfg.items() if isinstance(v, str) and v.startswith("EAA") and "user" not in k.lower()), "")
    if not tok:
        print("[FB COMMENT] Skipped — Page token missing.")
        return

    url = f"https://graph.facebook.com/v27.0/{page_id}/published_posts?fields=id,message&limit=10&access_token={urllib.parse.quote(tok)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            posts = json.loads(r.read().decode("utf-8")).get("data", [])
    except Exception as e:
        print(f"[FB COMMENT] Could not query published_posts (check VPN): {e}")
        return

    match = next((p["id"] for p in posts if title.lower() in (p.get("message") or "").lower()), None)
    if not match:
        print(f"[FB COMMENT] Scheduled Reel for '{title}' is not live yet—run: wavedrop <num> --only fb once 5:30 PM EAT passes.")
        return

    msg = (
        f"Listen to '{title}' inside the full 12-track AFTER NINE album (38 min, 4K Lyric Cinema) on YouTube:\n"
        f"{YT_FULL}\n\n"
        "More late-night sessions: https://youtube.com/@authendom"
    )
    data = urllib.parse.urlencode({"message": msg, "access_token": tok}).encode("utf-8")
    req = urllib.request.Request(f"https://graph.facebook.com/v27.0/{match}/comments", data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read().decode("utf-8"))
            print(f"[FACEBOOK ] OK -> Comment #1 attached to {match} | Comment ID: {res.get('id')}")
    except urllib.error.HTTPError as e:
        print(f"[FB COMMENT ERROR {e.code}] {e.read().decode('utf-8', 'ignore')}")

def main():
    ap = argparse.ArgumentParser(description="5-platform drop-day dispatcher for AFTER NINE SESSIONS")
    ap.add_argument("track", help="Track number: 01, 02, 07, 05, or 12")
    ap.add_argument("--only", default="tg,bsky,ig,tt,fb", help="Comma subset of tg,bsky,ig,tt,fb")
    ap.add_argument("--trial-ig", action="store_true", help="Publish Instagram Reel as a non-follower Trial Reel")
    args = ap.parse_args()

    num = args.track.zfill(2)
    if num not in SESSIONS:
        raise SystemExit("Track must be one of: 01, 02, 07, 05, 12")
    s = SESSIONS[num]
    plats = {p.strip().lower() for p in args.only.split(",") if p.strip()}
    clip = OUT_DIR / f"{num}_{s['slug']}_SHORT_9x16.mp4"

    if plats != {"fb"} and not clip.is_file():
        raise SystemExit(f"[ERROR] Missing rendered clip: {clip}\nRun: python3 ~/studio/scripts/make_after_nine_short.py {num}")

    print(f"\n=== DROPPING AFTER NINE SESSIONS {s['ep']} — {s['title']} ({','.join(sorted(plats))}) ===")

    hub_plats = [p for p in ("tg", "bsky") if p in plats]
    if hub_plats:
        subprocess.run([
            "python3", os.path.expanduser("~/studio/scripts/studio_social_hub.py"),
            "--video", str(clip),
            "--caption", s["social"],
            "--url", YT_SHORT,
            "--platforms", ",".join(hub_plats),
        ], check=False)

    if "ig" in plats and (Path.home() / ".config/studio/ig_tokens.json").exists():
        ig_cmd = [
            "python3", os.path.expanduser("~/studio/scripts/ig_poster.py"),
            "--reel", str(clip),
            "--text", s["ig"],
            "--comment", f"Full 12-track AFTER NINE album (38 min, 4K Lyric Cinema) is playing straight through on YouTube @authendom — tap the link in bio to listen.",
        ]
        if args.trial_ig:
            ig_cmd.append("--trial")
        subprocess.run(ig_cmd, check=False)

    if "tt" in plats:
        subprocess.run([
            "python3", os.path.expanduser("~/studio/scripts/tiktok_poster.py"),
            "--video", str(clip),
        ], check=False)

    if "fb" in plats:
        attach_fb_comment(s["title"])

    print("\n--- TIKTOK APP CAPTION (Inbox -> System Notifications) ---")
    print(s["tiktok"])
    print("\n--- YOUTUBE SHORTS METADATA ---")
    print(f"FILE          : {clip}")
    print(f"TITLE         : {s['title']} — Authen Dom | Late Night Soul R&B #Shorts #AfterNine")
    print(f"RELATED VIDEO : {s['rel']}")

if __name__ == "__main__":
    main()
