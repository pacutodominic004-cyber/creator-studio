import datetime, json, os, statistics, subprocess
from collections import Counter

BASE = os.path.dirname(os.path.abspath(__file__))
CH_FILE = os.path.join(BASE, "radar_channels.txt")
REP_DIR = os.path.join(BASE, "reports")
os.makedirs(REP_DIR, exist_ok=True)

def main():
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    out_md = os.path.join(REP_DIR, f"radar_{today}.md")
    lines = [f"# Daily Competitor & Essay Radar ({today})", "", "Flagged as **OUTLIER** when a video hits **2.0x+** its channel median views/day.", ""]
    tags_counter, top_outliers = Counter(), []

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
                vids.append((int(views / age), views, age, d.get("title", "Untitled"), d.get("id", ""), d.get("duration_string", "")))
            except Exception:
                continue
        if not vids: continue
        med = max(1, statistics.median(v[0] for v in vids))
        vids.sort(reverse=True)
        lines.append(f"## [{cat}] {url} *(median: {int(med):,} views/day)*")
        for vpd, views, age, title, vid, dur in vids:
            mult = round(vpd / med, 1)
            tag_lbl = f"OUTLIER {mult}x" if mult >= 2.0 else f"{mult}x"
            entry = f"- **[{tag_lbl}] {title}** ({dur}) — **{vpd:,} views/day** ({views:,} in {age}d) | [Watch](https://youtu.be/{vid})"
            lines.append(entry)
            if mult >= 2.0: top_outliers.append((mult, cat, entry))
        lines.append("")

    if top_outliers:
        top_outliers.sort(key=lambda x: x[0], reverse=True)
        summary = ["## Top Breakout Outliers Across All Niches"] + [f"- **[{c}]** {e[2:]}" for _, c, e in top_outliers[:10]] + [""]
        lines = lines[:4] + summary + lines[4:]

    if tags_counter:
        lines.append("## Top Recurring Tags")
        for tag, cnt in tags_counter.most_common(25): lines.append(f"- `{tag}` ({cnt})")

    open(out_md, "w", encoding="utf-8").write("\n".join(lines))
    print("Saved report ->", out_md)

if __name__ == "__main__":
    main()
