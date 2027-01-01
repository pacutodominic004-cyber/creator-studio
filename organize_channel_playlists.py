#!/usr/bin/env python3
"""
Phase 1 (Read-only dry-run preview — makes ZERO changes):
  python3 ~/studio/scripts/organize_channel_playlists.py

Phase 2 (Hide personal third-party playlists to Private — NEVER deletes videos):
  python3 ~/studio/scripts/organize_channel_playlists.py --hide-personal <ID1> <ID2> ...

Phase 3 (Create & populate your 3 clean original-music playlists):
  python3 ~/studio/scripts/organize_channel_playlists.py --apply

Optional flags:
  --include-after-nine   Also queue the 12 scheduled AFTER NINE singles into Late Night Soul & R&B Originals
  --include-shorts       Also build a separate 'Trending Lyric Shorts' playlist for your 117 lyric Shorts
"""
import collections, json, os, re, sys, urllib.error, urllib.parse, urllib.request

TOK_P  = os.path.expanduser("~/.config/studio/yt_token.json")
PLAN_P = os.path.expanduser("~/studio/release_packs/playlist_plan_v2.json")
os.makedirs(os.path.dirname(PLAN_P), exist_ok=True)

APPLY          = "--apply" in sys.argv
INC_AFTER_NINE = "--include-after-nine" in sys.argv
INC_SHORTS     = "--include-shorts" in sys.argv

AMAPIANO_KW = (
    "amapiano", "yanos", "log drum", "monate", "asambe", "bamba",
    "chomi", "woza", "dezemba", "siyabangena", "dlala", "grootman",
    "vibe-a-licious", "kumnandi", "shaya", "siyagida", "phakama", "groova",
)
RNB_KW = (
    "r&b", "rnb", "soul", "after nine", "slow jam", "late night",
    "midnight", "velvet", "candlelit", "ballad", "situationship",
    "no rush", "if you were me", "good enough to stay", "before we raise",
    "only moved rooms", "five minutes out", "come back around",
    "still on my side", "we might just make it", "keep the porch light",
    "ordinary sunday", "home isn't a place",
)
MIX_KW   = ("full album", "non-stop", "nonstop", "mix", "continuous", "compilation")
SKIP_IDS = {"vUD0m3iNHD4"}  # Empty 0:00 live stream placeholder

PLAYLIST_DEFS = {
    "full_mixes": {
        "title": "Authen Dom — Full Albums & Non-Stop Mixes",
        "description": (
            "Uninterrupted full-album sessions by Authen Dom (@authendom): AFTER NINE (4K Late Night Soul R&B), "
            "Good Enough To Stay (Neo-Soul), and Monate Nation (Amapiano). Press play for 95+ minutes of continuous music."
        ),
    },
    "rnb_originals": {
        "title": "Authen Dom — Late Night Soul & R&B Originals",
        "description": (
            "Original candlelit Soul, Neo-Soul, and Late Night R&B by Authen Dom (@authendom), featuring "
            "No Rush, Bad At Being Friends, Walking On Glass, Good Enough To Stay, and AFTER NINE. "
            "Dim the lights, put on headphones, and let the room slow down."
        ),
    },
    "monate_amapiano": {
        "title": "Authen Dom — Monate Nation | Amapiano & Yanos Anthems",
        "description": (
            "The complete Monate Nation Amapiano collection by Authen Dom (@authendom) — deep log drums, "
            "groove-heavy Yanos anthems, official lyric videos, and the 35-minute non-stop Amapiano mix."
        ),
    },
    "viral_shorts": {
        "title": "Trending Lyric Shorts | R&B, Afrobeats & Pop Lyrics",
        "description": "Curated vertical lyric Shorts across R&B, Afrobeats, Pop, and Acoustic favorites.",
    },
}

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

def parse_dur_sec(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)

def fetch_all_videos(tok):
    ch = yt_req("GET", "https://www.googleapis.com/youtube/v3/channels?part=snippet,contentDetails&mine=true", tok)
    item = ch["items"][0]
    uploads_pid = item["contentDetails"]["relatedPlaylists"]["uploads"]
    vid_ids, page = [], ""
    while True:
        u = f"https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&playlistId={uploads_pid}&maxResults=50"
        if page:
            u += f"&pageToken={page}"
        res = yt_req("GET", u, tok)
        vid_ids += [it["contentDetails"]["videoId"] for it in res.get("items", [])]
        page = res.get("nextPageToken", "")
        if not page:
            break

    videos = []
    for i in range(0, len(vid_ids), 50):
        chunk = ",".join(vid_ids[i:i + 50])
        res = yt_req("GET", f"https://www.googleapis.com/youtube/v3/videos?part=snippet,contentDetails,status,statistics&id={chunk}", tok)
        for v in res.get("items", []):
            sn, st, cd, stat = v.get("snippet", {}), v.get("status", {}), v.get("contentDetails", {}), v.get("statistics", {})
            videos.append({
                "id": v["id"],
                "title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "tags": sn.get("tags", []),
                "publishedAt": sn.get("publishedAt", ""),
                "privacy": st.get("privacyStatus", ""),
                "publishAt": st.get("publishAt", ""),
                "dur_s": parse_dur_sec(cd.get("duration", "")),
                "views": int(stat.get("viewCount", 0)),
            })
    return item["snippet"]["title"], videos

def fetch_existing_playlists(tok):
    pls, page = [], ""
    while True:
        u = "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status,contentDetails&mine=true&maxResults=50"
        if page:
            u += f"&pageToken={page}"
        res = yt_req("GET", u, tok)
        for p in res.get("items", []):
            pid = p["id"]
            existing_vids, ppage = set(), ""
            while True:
                pu = f"https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&playlistId={pid}&maxResults=50"
                if ppage:
                    pu += f"&pageToken={ppage}"
                pres = yt_req("GET", pu, tok)
                for pit in pres.get("items", []):
                    existing_vids.add(pit["contentDetails"]["videoId"])
                ppage = pres.get("nextPageToken", "")
                if not ppage:
                    break
            pls.append({
                "id": pid,
                "title": p["snippet"]["title"],
                "privacy": p.get("status", {}).get("privacyStatus", ""),
                "video_ids": sorted(existing_vids),
            })
        page = res.get("nextPageToken", "")
        if not page:
            break
    return pls

def hide_personal_playlists(tok, ids):
    print("=== MOVING PERSONAL PLAYLISTS TO PRIVATE (ZERO SONGS DELETED) ===")
    for pid in ids:
        res = yt_req("GET", f"https://www.googleapis.com/youtube/v3/playlists?part=snippet,status&id={pid}", tok)
        items = res.get("items", [])
        if not items:
            print(f"  [SKIP] Playlist {pid} not found.")
            continue
        cur = items[0]
        if cur.get("status", {}).get("privacyStatus") == "private":
            print(f"  [ALREADY PRIVATE] {cur['snippet']['title']} ({pid})")
            continue
        yt_req("PUT", "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status", tok, {
            "id": pid,
            "snippet": {"title": cur["snippet"]["title"], "description": cur["snippet"].get("description", "")},
            "status": {"privacyStatus": "private"},
        })
        print(f"  [SET PRIVATE] {cur['snippet']['title']} ({pid})")

def run_scan(tok):
    ch_title, videos = fetch_all_videos(tok)
    existing_pls = fetch_existing_playlists(tok)
    by_title = {p["title"].strip().lower(): p for p in existing_pls}

    buckets = collections.defaultdict(list)
    uncat = []

    for v in videos:
        vid = v["id"]
        if vid in SKIP_IDS or v["dur_s"] == 0:
            continue
        is_pub = v["privacy"] == "public"
        is_sched = (v["privacy"] == "private" and bool(v["publishAt"]))
        is_after_nine_mix = (vid == "6XuCxmZEFJQ")

        if not is_pub:
            if is_after_nine_mix:
                buckets["full_mixes"].append(v)
                continue
            if not (INC_AFTER_NINE and is_sched):
                continue

        title_lo = v["title"].lower()
        hay = " ".join([v["title"], v["description"][:350], " ".join(v["tags"])]).lower()
        is_short = (0 < v["dur_s"] <= 61) or ("#shorts" in hay)
        is_mix = v["dur_s"] >= 600 or (v["dur_s"] >= 360 and any(k in title_lo for k in MIX_KW))

        if is_short:
            if INC_SHORTS:
                buckets["viral_shorts"].append(v)
            continue

        if is_mix:
            buckets["full_mixes"].append(v)

        # Exclusive genre check: Amapiano is matched first so it NEVER leaks into Soul & R&B
        if any(k in title_lo for k in AMAPIANO_KW) or "amapiano" in hay:
            buckets["monate_amapiano"].append(v)
        elif any(k in hay for k in RNB_KW) or "authen dom" in title_lo:
            buckets["rnb_originals"].append(v)
        else:
            uncat.append(v)

    # Smart retention ordering per playlist
    mix_order = {"6XuCxmZEFJQ": 0, "BEUTfcGhMXE": 1, "LwuxjuoZi9c": 2}
    buckets["full_mixes"].sort(key=lambda x: (mix_order.get(x["id"], 9), -x["views"]))
    buckets["monate_amapiano"].sort(key=lambda x: (0 if x["dur_s"] >= 600 else 1, -x["views"]))
    buckets["rnb_originals"].sort(key=lambda x: (-x["views"], x["publishedAt"]))
    buckets["viral_shorts"].sort(key=lambda x: -x["views"])

    plan = {"channel": ch_title, "playlists": []}
    total_adds, new_pls = 0, 0
    print(f"=== CLEAN ARTIST PLAYLIST BLUEPRINT v2 ({ch_title}) ===")
    for key in ("full_mixes", "rnb_originals", "monate_amapiano", "viral_shorts"):
        vlist = buckets.get(key, [])
        if not vlist:
            continue
        meta = PLAYLIST_DEFS[key]
        match_pl = by_title.get(meta["title"].strip().lower())
        existing_set = set(match_pl["video_ids"]) if match_pl else set()
        to_add = [v for v in vlist if v["id"] not in existing_set]
        total_adds += len(to_add)
        if not match_pl:
            new_pls += 1

        plan["playlists"].append({
            "key": key,
            "playlist_id": match_pl["id"] if match_pl else None,
            "title": meta["title"],
            "description": meta["description"],
            "videos": [{"id": v["id"], "title": v["title"], "views": v["views"], "dur_s": v["dur_s"]} for v in vlist],
        })

        st_lbl = f"EXISTS {match_pl['id']}" if match_pl else "NEW PLAYLIST"
        print(f"\n[{key.upper()}] {meta['title']}  ({st_lbl} | {len(vlist)} tracks, {len(to_add)} to add)")
        for rank, v in enumerate(vlist, 1):
            mark = "SKIP(exists)" if v["id"] in existing_set else "ADD"
            mins = f"{v['dur_s']//60}:{v['dur_s']%60:02d}"
            print(f"  {rank:2d}. [{mark:12s}] {v['id']} | {v['views']:5d} views | {mins:>5s} | {v['title'][:64]}")

    if uncat:
        print(f"\n--- UNCATEGORIZED LONG-FORM ({len(uncat)}) ---")
        for v in uncat:
            print(f"  {v['id']} | {v['views']:5d} views | {v['title']}")

    open(PLAN_P, "w", encoding="utf-8").write(json.dumps(plan, indent=2))
    est_units = (new_pls + total_adds) * 50
    print(f"\nSaved verified blueprint -> {PLAN_P}")
    print(f"Estimated quota to apply: ~{est_units} units (daily limit: 10,000 units | Shorts excluded by default).")

def run_apply(tok):
    if not os.path.isfile(PLAN_P):
        raise SystemExit(f"Run scan mode first to generate {PLAN_P}")
    plan = json.load(open(PLAN_P, encoding="utf-8"))
    existing_pls = fetch_existing_playlists(tok)
    by_id = {p["id"]: set(p["video_ids"]) for p in existing_pls}
    by_title = {p["title"].strip().lower(): p for p in existing_pls}

    writes = 0
    for pl in plan.get("playlists", []):
        pid = pl.get("playlist_id")
        if not pid and pl["title"].strip().lower() in by_title:
            pid = by_title[pl["title"].strip().lower()]["id"]
            pl["playlist_id"] = pid
        if not pid:
            print(f"\nCreating playlist: {pl['title']}...")
            res = yt_req("POST", "https://www.googleapis.com/youtube/v3/playlists?part=snippet,status", tok, {
                "snippet": {"title": pl["title"], "description": pl["description"], "defaultLanguage": "en"},
                "status": {"privacyStatus": "public"},
            })
            pid = res["id"]
            pl["playlist_id"] = pid
            by_id[pid] = set()
            writes += 1
            print(f"  CREATED -> https://www.youtube.com/playlist?list={pid}")

        existing_set = by_id.get(pid, set())
        print(f"\nPopulating [{pl['key']}] ({pid})...")
        for v in pl.get("videos", []):
            if v["id"] in existing_set:
                continue
            try:
                yt_req("POST", "https://www.googleapis.com/youtube/v3/playlistItems?part=snippet", tok, {
                    "snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": v["id"]}}
                })
                existing_set.add(v["id"])
                writes += 1
                print(f"  + Added {v['id']} | {v['title'][:65]}")
            except urllib.error.HTTPError as e:
                err = e.read().decode("utf-8", errors="ignore")
                print(f"  ! Failed {v['id']} (HTTP {e.code}): {err[:160]}")
                if "quotaExceeded" in err:
                    open(PLAN_P, "w", encoding="utf-8").write(json.dumps(plan, indent=2))
                    return

    open(PLAN_P, "w", encoding="utf-8").write(json.dumps(plan, indent=2))
    print(f"\n=== ALL ORIGINAL PLAYLISTS LIVE! ({writes} writes, ~{writes*50} quota units) ===")
    for pl in plan.get("playlists", []):
        print(f"  {pl['title']} -> https://www.youtube.com/playlist?list={pl['playlist_id']}")

def main():
    tok = get_token()
    if "--hide-personal" in sys.argv:
        idx = sys.argv.index("--hide-personal")
        ids = [a for a in sys.argv[idx + 1:] if not a.startswith("--")]
        if not ids:
            raise SystemExit("Pass one or more playlist IDs after --hide-personal")
        hide_personal_playlists(tok, ids)
        return
    if APPLY:
        run_apply(tok)
    else:
        run_scan(tok)

if __name__ == "__main__":
    main()
