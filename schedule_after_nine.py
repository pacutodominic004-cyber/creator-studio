#!/usr/bin/env python3
"""
Dry-run preview (makes no changes):
  python3 ~/studio/scripts/schedule_after_nine.py

Schedule Tracks 01-12 every 48h at 5:00 PM EAT (leaves Video #13 Unlisted):
  python3 ~/studio/scripts/schedule_after_nine.py --apply

Schedule Video #13 (Today 5:00 PM EAT) + Tracks 01-12 together:
  python3 ~/studio/scripts/schedule_after_nine.py --apply --include-mix
"""
import datetime, json, os, sys, urllib.error, urllib.parse, urllib.request

APPLY       = "--apply" in sys.argv
INCLUDE_MIX = "--include-mix" in sys.argv
links_p     = os.path.expanduser("~/studio/release_packs/After_Nine_youtube_links.json")
tok_p       = os.path.expanduser("~/.config/studio/yt_token.json")
state       = json.load(open(links_p, encoding="utf-8"))
vids        = state.get("videos", {})

eat_tz    = datetime.timezone(datetime.timedelta(hours=3))
mix_utc   = datetime.datetime(2026, 12, 21, 14, 0, 0, tzinfo=datetime.timezone.utc)  # Mon Dec 21, 5:00 PM EAT
start_utc = datetime.datetime(2026, 12, 23, 14, 0, 0, tzinfo=datetime.timezone.utc)  # Wed Dec 23, 5:00 PM EAT

plan = []
if INCLUDE_MIX and "00_NonStop_Mix" in vids:
    plan.append(("00_NonStop_Mix", vids["00_NonStop_Mix"], mix_utc))

singles = sorted([(k, v) for k, v in vids.items() if k != "00_NonStop_Mix"])
for i, (k, v) in enumerate(singles):
    plan.append((k, v, start_utc + datetime.timedelta(days=2 * i)))

tok = None
if APPLY:
    t = json.load(open(tok_p, encoding="utf-8"))
    tok = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode({
            "client_id": t["client_id"], "client_secret": t["client_secret"],
            "refresh_token": t["refresh_token"], "grant_type": "refresh_token"
        }).encode(), method="POST"
    ), timeout=20).read())["access_token"]

mode_lbl = "APPLYING LIVE" if APPLY else "DRY-RUN PREVIEW"
print(f"\n=== AFTER NINE SCHEDULE — 5:00 PM EAT PEAK LAUNCH ({mode_lbl}) ===")
if not INCLUDE_MIX:
    print("Flagship Video #13 (6XuCxmZEFJQ): Left UNLISTED for your 4K QC (add --include-mix to schedule for today 5:00 PM EAT).\n")

for key, vid, dt_utc in plan:
    dt_eat = dt_utc.astimezone(eat_tz)
    iso_utc = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not APPLY:
        print(f"  {key:34s} ({vid}) -> {dt_eat.strftime('%a %b %d, %Y at %I:%M %p EAT')}  [{iso_utc}]")
        continue
    body = json.dumps({
        "id": vid,
        "status": {
            "privacyStatus": "private",
            "publishAt": iso_utc,
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
        },
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/videos?part=status",
        data=body, method="PUT",
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    )
    try:
        urllib.request.urlopen(req, timeout=30).read()
        print(f"  SCHEDULED {key:32s} -> {dt_eat.strftime('%a %b %d, %Y %I:%M %p EAT')}")
    except urllib.error.HTTPError as e:
        print(f"  FAILED    {key:32s} -> HTTP {e.code}: {e.read().decode('utf-8', errors='ignore')[:180]}")

if not APPLY:
    print("\nTo lock in Tracks 01-12 only:   python3 ~/studio/scripts/schedule_after_nine.py --apply")
    print("To lock in Mix #13 + 01-12 all: python3 ~/studio/scripts/schedule_after_nine.py --apply --include-mix")
