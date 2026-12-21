#!/usr/bin/env python3
"""One-command zero-prompt Facebook permanent Page token refresher for Authen Dom."""
import json, os, shutil, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path

APP_ID, PAGE_ID, GRAPH = "1898372938164847", "1510166482182362", "https://graph.facebook.com/v27.0"
if len(sys.argv) < 2:
    sys.exit('Usage: fbrefresh "SHORT_LIVED_EAA_TOKEN"')

short_tok = sys.argv[1].strip()
cfg_dir = Path.home() / ".config/studio"
fb_path, hub_path = cfg_dir / "fb_page_token.json", cfg_dir / "social_tokens.json"
fb_cfg = json.loads(fb_path.read_text())
hub_cfg = json.loads(hub_path.read_text())
secret = fb_cfg.get("app_secret", "").strip()
if not secret:
    sys.exit("[ERROR] app_secret missing from ~/.config/studio/fb_page_token.json")

def api(ep, params):
    url = f"{GRAPH}/{ep.lstrip('/')}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        sys.exit(f"[META ERROR {e.code}] {e.read().decode()}")

long_u = api("oauth/access_token", {
    "grant_type": "fb_exchange_token", "client_id": APP_ID,
    "client_secret": secret, "fb_exchange_token": short_tok,
})["access_token"]
page_tok = api(PAGE_ID, {"fields": "id,name,access_token", "access_token": long_u})["access_token"]
dbg = api("debug_token", {"input_token": page_tok, "access_token": f"{APP_ID}|{secret}"}).get("data", {})

def patch(d):
    for k, v in list(d.items()):
        if isinstance(v, str) and (v.startswith("EAA") or "token" in k.lower()):
            d[k] = long_u if "user" in k.lower() else page_tok

for p, data in [(fb_path, fb_cfg), (hub_path, hub_cfg)]:
    shutil.copy2(p, p.with_suffix(".json.bak"))
    os.chmod(p.with_suffix(".json.bak"), 0o600)
patch(fb_cfg)
patch(hub_cfg["facebook"])
fb_path.write_text(json.dumps(fb_cfg, indent=2) + "\n"); os.chmod(fb_path, 0o600)
hub_path.write_text(json.dumps(hub_cfg, indent=2) + "\n"); os.chmod(hub_path, 0o600)
exp = "NEVER" if dbg.get("expires_at") == 0 else dbg.get("expires_at")
print(f"[OK] Refreshed Authen Dom ({PAGE_ID}) | Valid: {dbg.get('is_valid')} | Expires: {exp}")
