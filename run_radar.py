import datetime, json, os, subprocess
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
CH_FILE = os.path.join(BASE, "radar_channels.txt")
REP_DIR = os.path.join(BASE, "reports")
os.makedirs(REP_DIR, exist_ok=True)

def main():
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    out_md = os.path.join(REP_DIR, f"radar_{today}.md")
    lines = [f"# Daily Competitor Radar ({today})", ""]
    tags_counter = Counter()
    for raw_line in open(CH_FILE, encoding="utf-8"):
        line = raw_line.strip()
        if not line or line.startswith("#"): continue
        cat, url = [x.strip() for x in line.split("|", 1)] if "|" in line else ("General", line)
        print(f"Scanning [{cat}] {url}...")
        res = subprocess.run(["yt-dlp", "--no-warnings", "--ignore-errors", "--dump-json", "--playlist-end", "6", url], capture_output=True, text=True)
        vids = []
        for row in res.stdout.splitlines():
            if not row.strip(): continue
            try:
                d = json.loads(row)
                views = d.get("view_count") or 0
                dt = datetime.datetime.strptime(d.get("upload_date") or today.replace("-", ""), "%Y%m%d").replace(tzinfo=datetime.timezone.utc)
                age = max(1, (datetime.datetime.now(datetime.timezone.utc) - dt).days)
                for t in (d.get("tags") or []): tags_counter[t.lower()] += 1
                vids.append((int(views / age), views, age, d.get("title", "Untitled"), d.get("id", "")))
            except Exception:
                continue
        vids.sort(reverse=True)
        lines.append(f"## [{cat}] {url}")
        for vpd, views, age, title, vid in vids:
            flag = "OUTLIER" if vpd >= 5000 else "TRACK"
            lines.append(f"- **[{flag}] {title}** — **{vpd:,} views/day** ({views:,} in {age}d) | [Watch](https://youtu.be/{vid})")
        lines.append("")
    if tags_counter:
        lines.append("## Top Recurring Tags")
        for tag, cnt in tags_counter.most_common(25): lines.append(f"- `{tag}` ({cnt})")
    open(out_md, "w", encoding="utf-8").write("\n".join(lines))
    print("Saved report ->", out_md)

if __name__ == "__main__":
    main()
