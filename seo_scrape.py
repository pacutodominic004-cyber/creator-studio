#!/usr/bin/env python3
import collections, json, os, subprocess, sys, urllib.parse, urllib.request

if len(sys.argv) < 2:
    sys.exit('Usage: seoscrape "late night rnb"')

seed = " ".join(sys.argv[1:]).strip()
HOME = os.path.expanduser("~")
TMP, RES = f"{HOME}/studio/tmp", f"{HOME}/studio/research"
os.makedirs(TMP, exist_ok=True); os.makedirs(RES, exist_ok=True)
ENV = {**os.environ, "TMPDIR": TMP}

def suggest(q):
    u = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q=" + urllib.parse.quote(q)
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))[1]

ac_err = ""
def get_ac(base):
    global ac_err
    seen, out = set(), []
    for q in [base, f"pov {base}", f"{base} 2026"] + [f"{base} {c}" for c in "abdfhlmnprsw"]:
        try:
            for x in suggest(q):
                low = x.lower().strip()
                if low not in seen: seen.add(low); out.append(low)
        except Exception as e:
            ac_err = str(e)
    return out

ac_base = seed.lower().replace("r&b", "rnb")
ac = get_ac(ac_base)
w = [x for x in ac_base.split() if x not in ("song","songs","music","lyrics")]
if len(ac) < 5 and len(w) >= 3: ac = get_ac(f"{w[0]} {w[1]} {w[-1]}")
if len(ac) < 5 and len(w) >= 2: ac = get_ac(f"{w[0]} {w[-1]}")

def yts(q):
    return subprocess.run(["yt-dlp", f"ytsearch12:{q}", "--dump-json", "--no-warnings", "--ignore-errors"],
                          capture_output=True, text=True, env=ENV)

is_mix = any(k in seed.lower() for k in ("mix", "playlist"))
p = yts(seed if is_mix else f"{seed} -mix -playlist")
if not p.stdout.strip(): p = yts(seed)
if not p.stdout.strip(): p = yts(ac_base)

vids, tags = [], collections.Counter()
for ln in p.stdout.splitlines():
    if not ln.strip(): continue
    try:
        d = json.loads(ln)
        vids.append((d.get("view_count") or 0, d.get("duration_string") or "?",
                     d.get("channel") or "?", (d.get("title") or "")[:48]))
        for t in (d.get("tags") or []):
            tl = t.lower().strip().lstrip("#")
            if len(tl) > 3 and " " in tl: tags[tl] += 1
    except Exception: pass

slug = "".join(c if c.isalnum() else "_" for c in seed.lower()).strip("_")[:40]
out = f"{RES}/seo_{slug}.txt"
lines = [f"=== SEO SCRAPE: {seed} ===\n", "\n--- 1. LIVE YOUTUBE AUTOCOMPLETE (TOP 20) ---\n"]
lines += [f"  - {x}\n" for x in ac[:20]] or [f"  (Empty. Err: {ac_err or 'query filtered/too narrow'})\n"]
lines += ["\n--- 2. TOP COMPETITORS (VIEWS | LEN | CHANNEL | TITLE) ---\n"]
lines += [f"  {v:>9,} | {dur:>6} | {ch[:16]:<16} | {ti}\n" for v, dur, ch, ti in vids[:10]] or [f"  (0 vids. Err: {p.stderr.strip()[:150]})\n"]
lines += ["\n--- 3. MULTI-WORD CONSENSUS TAGS (TOP 20) ---\n"]
lines += [f"  {c:>3}  {t}\n" for t, c in tags.most_common(20)] or ["  (None found)\n"]

with open(out, "w", encoding="utf-8") as f: f.writelines(lines)
print("".join(lines)); print(f"Saved -> {out}")
