#!/usr/bin/env python3
"""12-track, 5-platform drop-day dispatcher for AFTER NINE SESSIONS (TG, Bluesky, IG, TikTok, FB Comment #1)."""
import argparse, json, os, subprocess, urllib.error, urllib.parse, urllib.request
from pathlib import Path

OUT_DIR = Path("/sdcard/Download/After_Nine_Shorts")
YT_SHORT, YT_FULL = "https://youtu.be/6XuCxmZEFJQ", "https://www.youtube.com/watch?v=6XuCxmZEFJQ"

# track: (ep, date_eat, slug, title, hook_line, extra_tag, related_video)
SESSIONS = {
    "10": ("#01", "Mon Dec 21", "Meet_Me_After_Nine",             "Meet Me After Nine",             "When the noise stops and the room finally slows down.",           "#RnB",       "Authen Dom - AFTER NINE (Full Album)"),
    "01": ("#02", "Wed Dec 23", "Dance_With_Me_Real_Slow",        "Dance With Me Real Slow",        "Candlelight, slow pulse, zero rush.",                             "#RnB",       "Authen Dom - Dance With Me Real Slow"),
    "02": ("#03", "Fri Dec 25", "Dont_Go_Inside_Yet",             "Don't Go Inside Yet",            "Those last five minutes outside the door before goodbye.",        "#SlowJam",   "Authen Dom - Don't Go Inside Yet"),
    "07": ("#04", "Sun Dec 27", "Say_My_Name_Again",              "Say My Name Again",              "Close-mic Act II warmth built strictly for headphones.",          "#NeoSoul",   "Authen Dom - AFTER NINE (Full Album)"),
    "05": ("#05", "Thu Dec 31", "Still_Thinking_Bout_Last_Night", "Still Thinking Bout Last Night", "Midnight nostalgia to close out the year with calm.",             "#RnB",       "Authen Dom - Still Thinking Bout Last Night"),
    "12": ("#06", "Sun Jan 10", "Stay_Right_Where_You_Are",       "Stay Right Where You Are",       "The closing chapter—choosing stillness over chaos.",              "#RnB",       "Authen Dom - AFTER NINE (Full Album)"),
    "03": ("#07", "Wed Jan 13", "Come_Sit_Right_Here",            "Come Sit Right Here",            "Leave the day at the door and settle into the quiet.",            "#SlowJam",   "Authen Dom - Come Sit Right Here"),
    "04": ("#08", "Fri Jan 15", "Call_Me_When_Youre_Free",        "Call Me When You're Free",       "Late-night voice-note energy when the city goes silent.",         "#RnB",       "Authen Dom - Call Me When You're Free"),
    "06": ("#09", "Sun Jan 17", "Slow_Down_For_Me",               "Slow Down For Me",               "Pulling the tempo all the way down after dark.",                  "#NeoSoul",   "Authen Dom - Slow Down For Me"),
    "08": ("#10", "Wed Jan 20", "Leave_Your_Coat_Right_Here",     "Leave Your Coat Right Here",     "Warm room, low lamp, no reason to rush home.",                    "#SlowJam",   "Authen Dom - Leave Your Coat Right Here"),
    "09": ("#11", "Fri Jan 22", "You_Make_It_Easy",               "You Make It Easy",               "Effortless late-night soul that sits right in the pocket.",       "#RnB",       "Authen Dom - You Make It Easy"),
    "11": ("#12", "Sun Jan 24", "Nobody_Knows_Me_Like_You",       "Nobody Knows Me Like You",       "Unfiltered midnight honesty built for a quiet drive.",            "#NeoSoul",   "Authen Dom - Nobody Knows Me Like You"),
}

FB_REEL_TARGETS = {
    "01": ("122097506703595755", "1178312204844822"),
    "02": ("122097506997595755", "1873939603645357"),
    "07": ("122097507237595755", "1186431920762944"),
    "05": ("122097507387595755", "1502999625280876"),
    "12": ("122097507513595755", "1634328458380751"),
}

def attach_fb_comment(num, title):
    cfg_path = Path.home() / ".config/studio/fb_page_token.json"
    if not cfg_path.exists():
        return print("[FB COMMENT] Skipped — fb_page_token.json missing.")
    cfg = json.loads(cfg_path.read_text())
    page_id = str(cfg.get("page_id", "1510166482182362"))
    tok = next((v for k, v in cfg.items() if isinstance(v, str) and v.startswith("EAA") and "user" not in k.lower()), "")
    match = None
    if num in FB_REEL_TARGETS:
        post_id, vid_id = FB_REEL_TARGETS[num]
        chk = f"https://graph.facebook.com/v27.0/{vid_id}?fields=published,scheduled_publish_time&access_token={urllib.parse.quote(tok)}"
        try:
            info = json.loads(urllib.request.urlopen(chk, timeout=25).read().decode("utf-8"))
        except Exception as e:
            return print(f"[FB COMMENT] Could not check Reel {vid_id} (check VPN): {e}")
        if not info.get("published"):
            return print(f"[FB COMMENT] Reel {vid_id} is still scheduled ({info.get('scheduled_publish_time', '5:30 PM EAT')}) — run: wavedrop {num} --only fb after 5:35 PM EAT.")
        match = f"{page_id}_{post_id}"
    else:
        url = f"https://graph.facebook.com/v27.0/{page_id}/published_posts?fields=id,message,permalink_url&limit=10&access_token={urllib.parse.quote(tok)}"
        try:
            posts = json.loads(urllib.request.urlopen(url, timeout=30).read().decode("utf-8")).get("data", [])
        except Exception as e:
            return print(f"[FB COMMENT] Query failed (check VPN): {e}")
        match = next((x["id"] for x in posts if "/reel/" in (x.get("permalink_url") or "") and title.lower() in (x.get("message") or "").lower()), None)
        if not match:
            return print(f"[FB COMMENT] Live Reel for '{title}' not found yet — run: wavedrop {num} --only fb after 5:35 PM EAT.")
    msg = f"Listen to '{title}' inside the full 12-track AFTER NINE album (38 min, 4K Lyric Cinema) on YouTube:\n{YT_FULL}\n\nMore sessions: https://youtube.com/@authendom"
    req = urllib.request.Request(
        f"https://graph.facebook.com/v27.0/{match}/comments",
        data=urllib.parse.urlencode({"message": msg, "access_token": tok}).encode("utf-8"),
        method="POST",
    )
    try:
        res = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))
        print(f"[FACEBOOK ] OK -> Comment #1 attached to {match} | Comment ID: {res.get('id')}")
    except urllib.error.HTTPError as e:
        print(f"[FB COMMENT ERROR {e.code}] {e.read().decode('utf-8', 'ignore')}")
import shutil, socket

def ensure_proxy(no_proxy=False):
    keys = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy")
    if no_proxy:
        for k in keys:
            os.environ.pop(k, None)
        return print("[PROXY] Direct mode (--no-proxy)")
    try:
        with socket.create_connection(("127.0.0.1", 2080), timeout=2):
            pass
    except OSError:
        raise SystemExit(
            "[ERROR] SingBox proxy (127.0.0.1:2080) is not listening.\n"
            "Turn on SingBox (Rule mode) and retry, or pass --no-proxy to upload directly."
        )
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ[k] = "http://127.0.0.1:2080"
    print("[PROXY] SingBox 127.0.0.1:2080 OK")

def ensure_scrub(clip, no_scrub=False):
    if no_scrub:
        return print("[SCRUB] Skipped (--no-scrub)")
    if shutil.which("scrub"):
        subprocess.run(["scrub", str(clip)], check=True)
        return
    tmp = clip.with_name(f"{clip.stem}.clean{clip.suffix}")
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(clip),
        "-map", "0:v", "-map", "0:a?", "-map_metadata", "-1", "-map_chapters", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
        "-movflags", "+faststart", "-c", "copy", str(tmp)
    ], check=True)
    os.replace(tmp, clip)
    print(f"[CLEAN VIDEO] {clip}")

def main():
    ap = argparse.ArgumentParser(description="12-track, 5-platform dispatcher for AFTER NINE SESSIONS")
    ap.add_argument("track", nargs="?", help="Track number 01..12")
    ap.add_argument("--list", action="store_true", help="List all 12 sessions & target dates")
    ap.add_argument("--only", default="tg,bsky,ig,tt,fb", help="Subset of tg,bsky,ig,tt,fb")
    ap.add_argument("--trial-ig", action="store_true", help="Publish IG Reel as a non-follower Trial Reel")
    ap.add_argument("--no-proxy", action="store_true", help="Skip 127.0.0.1:2080 check and upload directly")
    ap.add_argument("--no-scrub", action="store_true", help="Skip automatic metadata scrubbing")
    args = ap.parse_args()

    if args.list or not args.track:
        for num, (ep, dt, _, title, _, _, _) in sorted(SESSIONS.items(), key=lambda x: x[1][0]):
            mark = "OK" if (OUT_DIR / f"{num}_{SESSIONS[num][2]}_SHORT_9x16.mp4").is_file() else "MISSING"
            print(f"  {ep} | Track {num} | {dt:10s} | [{mark:7s}] {title}")
        return

    num = args.track.zfill(2)
    if num not in SESSIONS:
        raise SystemExit("Track must be 01..12 (run: wavedrop --list)")
    ep, dt, slug, title, hook, tag, rel = SESSIONS[num]
    plats = {p.strip().lower() for p in args.only.split(",") if p.strip()}
    clip = OUT_DIR / f"{num}_{slug}_SHORT_9x16.mp4"
    if plats != {"fb"} and not clip.is_file():
        raise SystemExit(f"[ERROR] Missing clip: {clip}")

    social = f"AFTER NINE SESSIONS {ep} — {title}.\n\n{hook} Full 4K album below.\n\nDrop 09:00 if this fits your night.\n\n#AuthenDom #AfterNine #RnB #SoulMusic #MusicSky"
    ig_cap = f"{hook}\n\n'{title}' — AFTER NINE SESSIONS {ep} from our 12-track Late-Night Soul & R&B album (full 38-min 4K Lyric Cinema linked in bio / YouTube @authendom).\n\nDrop '09:00' below if you're listening with headphones tonight.\n\n#AuthenDom #AfterNine #LateNightRnB #SoulMusic {tag} #RnBReels"
    tt_cap = f"AFTER NINE SESSIONS {ep} — {title}. {hook} Full 4K album on YouTube (@authendom). Drop 09:00 if you're listening with headphones. #AuthenDom #AfterNine #LateNightRnB #SoulMusic {tag}"

    ensure_proxy(args.no_proxy)
    if plats != {"fb"}:
        ensure_scrub(clip, args.no_scrub)
    print(f"\n=== DROPPING AFTER NINE SESSIONS {ep} — {title} ({','.join(sorted(plats))}) ===")
    hub = [p for p in ("tg", "bsky") if p in plats]
    if hub:
        subprocess.run(["python3", os.path.expanduser("~/studio/scripts/studio_social_hub.py"),
                        "--video", str(clip), "--caption", social, "--url", YT_SHORT, "--platforms", ",".join(hub)], check=False)
    if "ig" in plats and (Path.home() / ".config/studio/ig_tokens.json").exists():
        cmd = ["python3", os.path.expanduser("~/studio/scripts/ig_poster.py"),
               "--reel", str(clip), "--text", ig_cap,
               "--comment", "Full 12-track AFTER NINE album (38 min, 4K Lyric Cinema) is playing straight through on YouTube @authendom — tap the link in bio to listen."]
        if args.trial_ig:
            cmd.append("--trial")
        subprocess.run(cmd, check=False)
    if "tt" in plats:
        subprocess.run(["python3", os.path.expanduser("~/studio/scripts/tiktok_poster.py"), "--video", str(clip)], check=False)
    if "fb" in plats:
        attach_fb_comment(num, title)

    print(f"\n--- TIKTOK CAPTION (Inbox -> System Notifications) ---\n{tt_cap}")
    print(f"\n--- YOUTUBE SHORTS METADATA ---\nFILE          : {clip}\nTITLE         : {title} — Authen Dom | Late Night Soul R&B #Shorts #AfterNine\nRELATED VIDEO : {rel}")

if __name__ == "__main__":
    main()
