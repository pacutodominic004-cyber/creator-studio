#!/usr/bin/env python3
import json, os, shutil, subprocess, sys, time, requests

RCLONE_CONF = sys.argv[1]
YT_TOKEN    = sys.argv[2]
MODE        = sys.argv[3] if len(sys.argv) > 3 else "all"  # "mix" or "all"

REMOTE_2160   = "gdrive:Studio/exports/After_Nine_2160p"
REMOTE_ASSETS = "gdrive:Studio/exports/After_Nine_Upload_Assets"
STATE_REMOTE  = f"{REMOTE_ASSETS}/yt_upload_state.json"

roots = [d for d in ("/workspace", "/tmp", "/root") if os.path.isdir(d)]
best_root = max(roots, key=lambda d: shutil.disk_usage(d).free)
WORK = os.path.join(best_root, "yt_upload_work")
ASSETS_DIR = os.path.join(WORK, "assets")
os.makedirs(ASSETS_DIR, exist_ok=True)
STATE_LOC = os.path.join(WORK, "yt_upload_state.json")

CHAPTERS = "\n".join([
    "00:00 Dance With Me Real Slow",
    "03:15 Don't Go Inside Yet",
    "06:29 Come Sit Right Here",
    "09:42 Call Me When You're Free",
    "12:52 Still Thinking Bout Last Night",
    "16:06 Slow Down For Me",
    "19:14 Say My Name Again",
    "22:28 Leave Your Coat Right Here",
    "25:39 You Make It Easy",
    "28:51 Meet Me After Nine",
    "32:07 Nobody Knows Me Like You",
    "35:24 Stay Right Where You Are",
])

SINGLES = [
    ("01", "Dance_With_Me_Real_Slow",        "Dance With Me Real Slow",        "Opening the album in warm candlelight — slow, unhurried late-night Soul R&B."),
    ("02", "Dont_Go_Inside_Yet",             "Don't Go Inside Yet",            "Lingering at the doorstep after midnight when neither of you wants the night to end."),
    ("03", "Come_Sit_Right_Here",            "Come Sit Right Here",            "Quiet warmth, close conversation, and velvet late-night grooves."),
    ("04", "Call_Me_When_Youre_Free",        "Call Me When You're Free",       "Patience, soft longing, and midnight phone-call energy."),
    ("05", "Still_Thinking_Bout_Last_Night", "Still Thinking Bout Last Night", "Replaying every quiet moment from the night before."),
    ("06", "Slow_Down_For_Me",               "Slow Down For Me",               "Closing Act I — asking time to pause right in the middle of the room."),
    ("07", "Say_My_Name_Again",              "Say My Name Again",              "Opening Act II with deeper intimacy and candlelit vocal phrasing."),
    ("08", "Leave_Your_Coat_Right_Here",     "Leave Your Coat Right Here",     "Settling in for the night — warm keys, low lights, zero rush."),
    ("09", "You_Make_It_Easy",               "You Make It Easy",               "Effortless connection carried on smooth pocket drums and soft harmonies."),
    ("10", "Meet_Me_After_Nine",             "Meet Me After Nine",             "The title centerpiece of AFTER NINE — where the whole album meets."),
    ("11", "Nobody_Knows_Me_Like_You",       "Nobody Knows Me Like You",       "Unfiltered vulnerability and late-night honesty."),
    ("12", "Stay_Right_Where_You_Are",       "Stay Right Where You Are",       "The closing chapter of AFTER NINE — calm, resolved, and meant to stay on repeat."),
]

def rc(*args, check=True):
    return subprocess.run(["rclone", "--config", RCLONE_CONF, *args], check=check)

tok_cfg = json.load(open(YT_TOKEN, encoding="utf-8"))
access_token = {"val": tok_cfg.get("access_token", ""), "exp": 0.0}

def get_token(force=False):
    if not force and access_token["val"] and time.time() < access_token["exp"] - 120:
        return access_token["val"]
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": tok_cfg["client_id"],
        "client_secret": tok_cfg["client_secret"],
        "refresh_token": tok_cfg["refresh_token"],
        "grant_type": "refresh_token",
    }, timeout=30)
    r.raise_for_status()
    d = r.json()
    access_token["val"] = d["access_token"]
    access_token["exp"] = time.time() + int(d.get("expires_in", 3600))
    return access_token["val"]

def load_state():
    rc("copyto", STATE_REMOTE, STATE_LOC, check=False)
    if os.path.isfile(STATE_LOC):
        try:
            return json.load(open(STATE_LOC, encoding="utf-8"))
        except Exception:
            pass
    return {"playlist_id": None, "videos": {}}

def save_state(state):
    with open(STATE_LOC, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    rc("copyto", STATE_LOC, STATE_REMOTE, "--retries", "5")

def ensure_playlist(state):
    if state.get("playlist_id"):
        return state["playlist_id"]
    body = {
        "snippet": {
            "title": "AFTER NINE — Full Album | Authen Dom",
            "description": "Official 4K UHD lyric cinema album & non-stop late-night Soul R&B mix by Authen Dom (@authendom).",
            "defaultLanguage": "en",
        },
        "status": {"privacyStatus": "unlisted"},
    }
    r = requests.post(
        "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status",
        headers={"Authorization": f"Bearer {get_token()}", "Content-Type": "application/json"},
        json=body, timeout=30
    )
    if r.status_code in (200, 201):
        pid = r.json()["id"]
        state["playlist_id"] = pid
        save_state(state)
        print(f"Created playlist: https://www.youtube.com/playlist?list={pid}", flush=True)
        return pid
    print(f"  [WARN] Playlist creation skipped ({r.status_code}): {r.text[:160]}", flush=True)
    return None

def add_to_playlist(pid, vid):
    if not pid:
        return
    r = requests.post(
        "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet",
        headers={"Authorization": f"Bearer {get_token()}", "Content-Type": "application/json"},
        json={"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}},
        timeout=30
    )
    if r.status_code not in (200, 201):
        print(f"  [WARN] Playlist add failed ({r.status_code}): {r.text[:140]}", flush=True)

def post_comment(vid, text):
    r = requests.post(
        "https://www.googleapis.com/youtube/v3/commentThreads?part=snippet",
        headers={"Authorization": f"Bearer {get_token()}", "Content-Type": "application/json"},
        json={"snippet": {"videoId": vid, "topLevelComment": {"snippet": {"textOriginal": text}}}},
        timeout=30
    )
    if r.status_code in (200, 201):
        print(f"  Comment posted -> {text[:70]}...", flush=True)
    else:
        print(f"  [WARN] Comment skipped ({r.status_code}): {r.text[:180]}", flush=True)

def set_thumbnail(vid, jpg_path):
    if not jpg_path or not os.path.isfile(jpg_path):
        print(f"  [WARN] Thumbnail missing: {jpg_path}", flush=True)
        return
    with open(jpg_path, "rb") as f:
        img = f.read()
    r = requests.post(
        f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={vid}&uploadType=media",
        headers={"Authorization": f"Bearer {get_token()}", "Content-Type": "image/jpeg"},
        data=img, timeout=60
    )
    if r.status_code in (200, 201):
        print(f"  Thumbnail attached -> {os.path.basename(jpg_path)}", flush=True)
    else:
        print(f"  [WARN] Thumbnail skipped ({r.status_code}): {r.text[:180]}", flush=True)

def upload_resumable(file_path, title, description, tags):
    total = os.path.getsize(file_path)
    meta = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "10",
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": "unlisted",
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
        },
        "paidProductPlacementDetails": {"hasPaidProductPlacement": False},
    }

    init_headers = {
        "Authorization": f"Bearer {get_token(force=True)}",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Upload-Content-Length": str(total),
        "X-Upload-Content-Type": "video/mp4",
    }
    r = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status,paidProductPlacementDetails",
        headers=init_headers, json=meta, timeout=60
    )
    if r.status_code == 400 and "paidProductPlacementDetails" in r.text:
        meta.pop("paidProductPlacementDetails", None)
        r = requests.post(
            "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            headers=init_headers, json=meta, timeout=60
        )

    if r.status_code not in (200, 201):
        err_txt = r.text
        if "uploadLimitExceeded" in err_txt or "quotaExceeded" in err_txt:
            return "LIMIT_HIT"
        raise RuntimeError(f"Upload init failed ({r.status_code}): {err_txt[:300]}")

    upload_url = r.headers["Location"]
    chunk_size = 32 * 1024 * 1024  # 32 MiB
    offset = 0
    t0 = time.time()
    next_pct = 10

    with open(file_path, "rb") as f:
        while offset < total:
            f.seek(offset)
            chunk = f.read(min(chunk_size, total - offset))
            end = offset + len(chunk) - 1
            headers = {
                "Authorization": f"Bearer {get_token()}",
                "Content-Type": "video/mp4",
                "Content-Length": str(len(chunk)),
                "Content-Range": f"bytes {offset}-{end}/{total}",
            }
            for attempt in range(1, 7):
                try:
                    resp = requests.put(upload_url, headers=headers, data=chunk, timeout=300)
                    if resp.status_code in (200, 201):
                        vid = resp.json()["id"]
                        dt = max(time.time() - t0, 0.1)
                        print(f"  UPLOAD 100% ({total/1073741824:.2f} GB in {dt:.1f}s @ {(total/1048576)/dt:.1f} MB/s) -> https://youtu.be/{vid}", flush=True)
                        return vid
                    if resp.status_code == 308:
                        rng = resp.headers.get("Range")
                        offset = (int(rng.split("-")[1]) + 1) if rng else (end + 1)
                        pct = int(offset * 100 / total)
                        if pct >= next_pct:
                            dt = max(time.time() - t0, 0.1)
                            print(f"  Upload: {pct:3d}% ({offset/1073741824:.2f} / {total/1073741824:.2f} GB @ {(offset/1048576)/dt:.1f} MB/s)", flush=True)
                            next_pct = min(99, pct + 10)
                        break
                    if resp.status_code == 401:
                        headers["Authorization"] = f"Bearer {get_token(force=True)}"
                    elif resp.status_code in (500, 502, 503, 504):
                        time.sleep(min(30, 2 ** attempt))
                        q = requests.put(upload_url, headers={
                            "Authorization": f"Bearer {get_token()}",
                            "Content-Range": f"bytes */{total}",
                            "Content-Length": "0",
                        }, timeout=60)
                        if q.status_code == 308 and q.headers.get("Range"):
                            offset = int(q.headers["Range"].split("-")[1]) + 1
                            break
                    else:
                        raise RuntimeError(f"Chunk upload failed ({resp.status_code}): {resp.text[:250]}")
                except requests.RequestException as e:
                    print(f"  [retry {attempt}/6] {e}", flush=True)
                    time.sleep(min(30, 2 ** attempt))
                    if attempt == 6:
                        raise
    raise RuntimeError("Upload loop exited without video ID")

def main():
    free_gb = shutil.disk_usage(WORK).free / 1073741824.0
    print(f"=== AFTER NINE 4K DIRECT-TO-YOUTUBE WORKER (mode={MODE} | Work: {WORK} | {free_gb:.1f} GB free) ===", flush=True)
    get_token(force=True)
    rc("copy", f"{REMOTE_ASSETS}/", ASSETS_DIR, "--retries", "5")
    state = load_state()
    pid = ensure_playlist(state)

    jobs = [{
        "key": "00_NonStop_Mix",
        "remote_mp4": f"{REMOTE_2160}/After_Nine_NonStop_Cinema_2160p.mp4",
        "thumb": os.path.join(ASSETS_DIR, "After_Nine_NonStop_Thumbnail_YT.jpg"),
        "title": "Authen Dom - AFTER NINE (Full Album) | Late Night Soul R&B Mix [4K Lyric Cinema]",
        "desc": (
            "Welcome to AFTER NINE — a 12-track late-night Soul & R&B album designed to play straight through from start to finish. "
            "Dim the lights, put on headphones, and let the room slow down.\n\n"
            "TRACKLIST & CHAPTERS:\n" + CHAPTERS + "\n\n"
            "PRODUCTION & VISUAL CREDITS:\n"
            "Original Lyrics, Vocal Direction, Track Sequencing, 24-Bit Mastering & 4K Cinema Lyric Visuals by Authen Dom (@authendom).\n"
            "Mastered in 24-bit WAV and rendered in native 4K UHD (2160p) with synchronized word-by-word lyric cinema.\n\n"
            "#AuthenDom #AfterNine #LateNightRnB #SoulRnB #RnBMix #4KMusic #ChillRnB #MidnightVibes"
        ),
        "tags": ["Authen Dom", "After Nine", "late night r&b mix", "soul r&b album", "chill r&b playlist", "midnight r&b vibes", "slow jams 2026", "candlelit r&b", "4k lyric video", "full r&b album"],
    }]

    if MODE != "mix":
        for num, slug, title, mood in SINGLES:
            jobs.append({
                "key": f"{num}_{slug}",
                "remote_mp4": f"{REMOTE_2160}/{slug}_CINEMA_2160p_FINAL.mp4",
                "thumb": os.path.join(ASSETS_DIR, f"{num}_{slug}_Thumb.jpg"),
                "title": f"Authen Dom - {title} (Official 4K Lyric Video) | AFTER NINE",
                "desc_tpl": (
                    f"{mood}\n"
                    f"Track {num} from the 12-track late-night Soul & R&B album AFTER NINE by Authen Dom.\n\n"
                    "Listen to the full 38-minute AFTER NINE Non-Stop 4K Cinema Mix:\n"
                    "{MIX_URL}\n\n"
                    "Lyrics, Sequencing, 24-Bit Mastering & 4K Cinema Visuals: Authen Dom (@authendom).\n"
                    f"#AuthenDom #AfterNine #{slug.replace('_', '')} #LateNightRnB #SoulRnB #4KLyricVideo"
                ),
                "tags": ["Authen Dom", "After Nine", title, "late night r&b", "soul r&b", "4k lyric video", "slow jams 2026", "chill r&b"],
            })

    for idx, job in enumerate(jobs, 1):
        key = job["key"]
        if key in state["videos"]:
            print(f"[{idx:02d}/{len(jobs):02d}] SKIP (already uploaded -> https://youtu.be/{state['videos'][key]}) : {key}", flush=True)
            continue

        mix_vid = state["videos"].get("00_NonStop_Mix")
        mix_url = f"https://youtu.be/{mix_vid}" if mix_vid else "https://www.youtube.com/@authendom"
        desc = job["desc"] if "desc" in job else job["desc_tpl"].format(MIX_URL=mix_url)

        loc_mp4 = os.path.join(WORK, "current_upload.mp4")
        if os.path.exists(loc_mp4):
            os.remove(loc_mp4)

        print(f"\n================ [{idx:02d}/{len(jobs):02d}] {job['title']} ================", flush=True)
        print(f"  -> Pulling from Google Drive: {os.path.basename(job['remote_mp4'])}...", flush=True)
        rc("copyto", job["remote_mp4"], loc_mp4, "--multi-thread-streams", "4", "--stats", "15s", "--stats-one-line", "-v", "--retries", "5")
        sz_gb = os.path.getsize(loc_mp4) / 1073741824.0
        print(f"  -> Streaming {sz_gb:.2f} GB to YouTube Studio (Unlisted)...", flush=True)

        vid = upload_resumable(loc_mp4, job["title"], desc, job["tags"])
        os.remove(loc_mp4)

        if vid == "LIMIT_HIT":
            print("\n*** YOUTUBE DAILY CHANNEL UPLOAD LIMIT REACHED ***", flush=True)
            print(f"Progress saved ({len(state['videos'])}/{len(jobs)} uploaded). Re-run tomorrow to finish the rest!", flush=True)
            break

        state["videos"][key] = vid
        save_state(state)
        set_thumbnail(vid, job["thumb"])
        add_to_playlist(pid, vid)
        if key == "00_NonStop_Mix":
            cmt = "Thank you for spending the night with AFTER NINE. Drop the timestamp of the track that hit you hardest — mine is 28:51 (Meet Me After Nine). Official 4K singles drop every 48 hours!"
        else:
            cmt = f"Which line from this track stayed with you? Listen to the full 38-minute AFTER NINE 4K Non-Stop Mix here: {mix_url}"
        post_comment(vid, cmt)

    print("\n=== UPLOAD SESSION SUMMARY ===", flush=True)
    if state.get("playlist_id"):
        print(f"PLAYLIST: https://www.youtube.com/playlist?list={state['playlist_id']}", flush=True)
    for k, v in sorted(state["videos"].items()):
        print(f"  {k:36s} -> https://youtu.be/{v}", flush=True)
    print(f"TOTAL UPLOADED: {len(state['videos'])} / {len(jobs)}", flush=True)

if __name__ == "__main__":
    main()
