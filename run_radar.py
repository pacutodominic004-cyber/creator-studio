import datetime, json, os, re, statistics, urllib.request, xml.etree.ElementTree as ET
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
CH_FILE = os.path.join(BASE, "radar_channels.txt")
REP_DIR = os.path.join(BASE, "reports")
os.makedirs(REP_DIR, exist_ok=True)
API_KEY = os.environ.get("YT_API_KEY", "").strip()
HDRS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36", "Cookie": "SOCS=CAI"}

def fetch(url):
    req = urllib.request.Request(url, headers=HDRS)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", errors="ignore")

def resolve_cid(url):
    m = re.search(r"/channel/(UC[\w-]{20,26})", url)
    if m: return m.group(1)
    html = fetch(re.sub(r"/(videos|shorts|streams)/?$", "", url.rstrip("/")))
    for pat in [r"feeds/videos\.xml\?channel_id=(UC[\w-]{20,26})", r'"externalId":"(UC[\w-]{20,26})"', r'"channelId":"(UC[\w-]{20,26})"']:
        m = re.search(pat, html)
        if m: return m.group(1)
    return None

def scan_rss(url, now):
    cid = resolve_cid(url)
    if not cid: return [], []
    xml_txt = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}
    vids = []
    for e in ET.fromstring(xml_txt).findall("a:entry", ns)[:8]:
        title = e.findtext("a:title", "Untitled", ns)
        vid = e.findtext("yt:videoId", "", ns)
        pub = e.findtext("a:published", "", ns)
        st = e.find(".//m:statistics", ns)
        views = int(st.attrib.get("views", "0")) if st is not None else 0
        dt = datetime.datetime.fromisoformat(pub.replace("Z", "+00:00")) if pub else now
        age = max(1, (now - dt).days)
        vids.append((int(views / age), views, age, title, vid))
    return vids, []

def scan_api(url, now):
    m = re.search(r"/@([^/]+)", url)
    q = f"forHandle={m.group(1)}" if m else f"id={resolve_cid(url) or ''}"
    ch = json.loads(fetch(f"https://www.googleapis.com/youtube/v3/channels?part=contentDetails&{q}&key={API_KEY}"))
    items = ch.get("items") or []
    if not items: return [], []
    up = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = json.loads(fetch(f"https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&playlistId={up}&maxResults=8&key={API_KEY}"))
    ids = [x["contentDetails"]["videoId"] for x in pl.get("items", [])]
    if not ids: return [], []
    vd = json.loads(fetch(f"https://www.googleapis.com/youtube/v3/videos?part=snippet,statistics&id={','.join(ids)}&key={API_KEY}"))
    vids, tags = [], []
    for x in vd.get("items", []):
        sn, st = x.get("snippet", {}), x.get("statistics", {})
        views = int(st.get("viewCount", 0))
        dt = datetime.datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
        age = max(1, (now - dt).days)
        tags.extend(t.lower() for t in sn.get("tags", []))
        vids.append((int(views / age), views, age, sn.get("title", "Untitled"), x["id"]))
    return vids, tags

def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    today = now.strftime("%Y-%m-%d")
    out_md = os.path.join(REP_DIR, f"radar_{today}.md")
    mode = "YouTube Data API v3" if API_KEY else "YouTube RSS Feed"
    lines = [f"# Daily Competitor & Essay Radar ({today})", f"*Source: {mode} | Flagged **OUTLIER** at 2.0x+ channel median views/day.*", ""]
    tags_counter, outliers = Counter(), []
    for raw in open(CH_FILE, encoding="utf-8"):
        line = raw.strip()
        if not line or line.startswith("#"): continue
        cat, url = [x.strip() for x in line.split("|", 1)] if "|" in line else ("General", line)
        try:
            vids, tags = scan_api(url, now) if API_KEY else scan_rss(url, now)
        except Exception as ex:
            print(f"Warn [{url}]: {ex}")
            vids, tags = [], []
        print(f"Scanned [{cat}] {url} -> {len(vids)} videos")
        if not vids: continue
        for t in tags: tags_counter[t] += 1
        med = max(1, statistics.median(v[0] for v in vids))
        vids.sort(reverse=True)
        lines.append(f"## [{cat}] {url} *(median: {int(med):,} views/day)*")
        for vpd, views, age, title, vid in vids:
            mult = round(vpd / med, 1)
            lbl = f"OUTLIER {mult}x" if mult >= 2.0 else f"{mult}x"
            row = f"- **[{lbl}] {title}** — **{vpd:,} views/day** ({views:,} in {age}d) | [Watch](https://youtu.be/{vid})"
            lines.append(row)
            if mult >= 2.0: outliers.append((mult, cat, row))
        lines.append("")
    if outliers:
        outliers.sort(key=lambda x: x[0], reverse=True)
        top = ["## Top Breakout Outliers Across All Niches"] + [f"- **[{c}]** {r[2:]}" for _, c, r in outliers[:10]] + [""]
        lines = lines[:3] + top + lines[3:]
    if tags_counter:
        lines.append("## Top Recurring Tags")
        for t, c in tags_counter.most_common(25): lines.append(f"- `{t}` ({c})")
    open(out_md, "w", encoding="utf-8").write("\n".join(lines))
    print("Saved report ->", out_md)

if __name__ == "__main__":
    main()
