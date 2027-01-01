#!/usr/bin/env python3
import datetime, json, os, urllib.parse, urllib.request

links_p = os.path.expanduser("~/studio/release_packs/After_Nine_youtube_links.json")
tok_p   = os.path.expanduser("~/.config/studio/yt_token.json")
state   = json.load(open(links_p, encoding="utf-8"))
vids    = state.get("videos", {})
pid     = state.get("playlist_id")

t = json.load(open(tok_p, encoding="utf-8"))
access = json.loads(urllib.request.urlopen(urllib.request.Request(
    "https://oauth2.googleapis.com/token",
    data=urllib.parse.urlencode({
        "client_id": t["client_id"], "client_secret": t["client_secret"],
        "refresh_token": t["refresh_token"], "grant_type": "refresh_token"
    }).encode(), method="POST"
), timeout=20).read())["access_token"]

# Check playlist status
pl_priv = "?"
if pid:
    pl_res = json.loads(urllib.request.urlopen(urllib.request.Request(
        f"https://www.googleapis.com/youtube/v3/playlists?part=snippet,status&id={pid}",
        headers={"Authorization": f"Bearer {access}"}
    ), timeout=20).read())
    if pl_res.get("items"):
        pl_priv = pl_res["items"][0].get("status", {}).get("privacyStatus", "?")

ids = ",".join(vids.values())
data = json.loads(urllib.request.urlopen(urllib.request.Request(
    f"https://www.googleapis.com/youtube/v3/videos?part=snippet,status,contentDetails,processingDetails&id={ids}",
    headers={"Authorization": f"Bearer {access}"}
), timeout=20).read())

eat_tz = datetime.timezone(datetime.timedelta(hours=3))
by_id = {it["id"]: it for it in data.get("items", [])}
print(f"PLAYLIST: https://www.youtube.com/playlist?list={pid}  [privacy: {pl_priv}]")
print("-" * 116)
print(f"{'KEY':34s} | {'VIDEO ID':11s} | {'PRIVACY':7s} | {'PROC':10s} | {'DEF':3s} | {'DUR':8s} | {'SCHEDULE (EAT)'}")
print("-" * 116)
for k, vid in sorted(vids.items()):
    it = by_id.get(vid, {})
    st = it.get("status", {})
    cd = it.get("contentDetails", {})
    pd = it.get("processingDetails", {})
    pub = st.get("publishAt", "")
    sched_str = "-"
    if pub:
        dt = datetime.datetime.fromisoformat(pub.replace("Z", "+00:00")).astimezone(eat_tz)
        sched_str = dt.strftime("%a %b %d %I:%M %p EAT")
    print(f"{k:34s} | {vid:11s} | {st.get('privacyStatus','?'):7s} | {pd.get('processingStatus','?'):10s} | {cd.get('definition','?'):3s} | {cd.get('duration','?'):8s} | {sched_str}")
