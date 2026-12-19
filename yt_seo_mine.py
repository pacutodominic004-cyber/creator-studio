#!/usr/bin/env python3
import json, os, string, sys, urllib.parse, urllib.request

def suggest(q):
    url = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))[1]

if len(sys.argv) < 2:
    print("Usage: python3 yt_seo_mine.py \"late night r&b\"")
    sys.exit(1)

seed = " ".join(sys.argv[1:]).strip()
seen, results = set(), []
queries = [seed] + [f"{seed} {c}" for c in "abcdefghilmnoprstw"] + [f"pov {seed}", f"{seed} 2026"]

for q in queries:
    try:
        for item in suggest(q):
            low = item.lower().strip()
            if low not in seen:
                seen.add(low)
                results.append(low)
    except Exception:
        pass

out_dir = os.path.expanduser("~/studio/research")
os.makedirs(out_dir, exist_ok=True)
slug = "".join(c if c.isalnum() else "_" for c in seed.lower()).strip("_")
out_file = os.path.join(out_dir, f"autocomplete_{slug}.txt")

with open(out_file, "w", encoding="utf-8") as f:
    for line in results:
        f.write(line + "\n")

print(f"Found {len(results)} real YouTube search queries -> {out_file}\n")
for i, line in enumerate(results[:30], 1):
    print(f"{i:2d}. {line}")
