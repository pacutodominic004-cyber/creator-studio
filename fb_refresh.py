#!/usr/bin/env python3
"""One-command zero-prompt Facebook + Instagram token refresher for Authen Dom (Graph API v27.0)."""
import json, os, shutil, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

APP_ID, PAGE_ID, GRAPH = "1898372938164847", "1510166482182362", "https://graph.facebook.com/v27.0"
if len(sys.argv) < 2:
    sys.exit('Usage: fbrefresh "SHORT_LIVED_EAA_TOKEN"')

short_tok = sys.argv[1].strip()
cfg_dir = Path.home() / ".config/studio"
fb_path = cfg_dir / "fb_page_token.json"
ig_path = cfg_dir / "ig_tokens.json"
hub_path = cfg_dir / "social_tokens.json"

fb_cfg = json.loads(fb_path.read_text())
hub_cfg = json.loads(hub_path.read_text()) if hub_path.exists() else {}
secret = fb_cfg.get("app_secret", "").strip()
if not secret:
    sys.exit("[ERROR] app_secret missing from ~/.config/studio/fb_page_token.json")

def api(ep, params, fatal=True):
    url = f"{GRAPH}/{ep.lstrip('/')}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        if fatal:
            sys.exit(f"[META ERROR {e.code}] {body}")
        return {"_http_error": e.code, "_body": body}

long_u = api("oauth/access_token", {
    "grant_type": "fb_exchange_token",
    "client_id": APP_ID,
    "client_secret": secret,
    "fb_exchange_token": short_tok,
})["access_token"]

page_res = api(PAGE_ID, {"fields": "id,name,access_token", "access_token": long_u})
page_tok = page_res["access_token"]
dbg = api("debug_token", {"input_token": page_tok, "access_token": f"{APP_ID}|{secret}"}).get("data", {})
dbg_u = api("debug_token", {"input_token": long_u, "access_token": f"{APP_ID}|{secret}"}).get("data", {})
scopes = dbg.get("scopes") or dbg_u.get("scopes") or fb_cfg.get("scopes", [])
now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

for p in (fb_path, hub_path, ig_path):
    if p.exists():
        shutil.copy2(p, p.with_suffix(".json.bak"))
        os.chmod(p.with_suffix(".json.bak"), 0o600)

fb_cfg.update({
    "access_token": page_tok,
    "page_access_token": page_tok,
    "page_token": page_tok,
    "user_access_token": long_u,
    "scopes": scopes,
    "updated_at_utc": now_iso,
})
hub_cfg.setdefault("facebook", {})
for k, v in list(hub_cfg["facebook"].items()):
    if isinstance(v, str) and (v.startswith("EAA") or "token" in k.lower()):
        hub_cfg["facebook"][k] = long_u if "user" in k.lower() else page_tok
hub_cfg["facebook"]["page_id"] = PAGE_ID
hub_cfg["facebook"]["page_access_token"] = page_tok
hub_cfg["facebook"]["user_access_token"] = long_u

fb_path.write_text(json.dumps(fb_cfg, indent=2) + "\n")
os.chmod(fb_path, 0o600)

exp = "NEVER" if dbg.get("expires_at") == 0 else dbg.get("expires_at")
print(f"[FACEBOOK ] OK -> Authen Dom ({PAGE_ID}) | Valid: {dbg.get('is_valid')} | Expires: {exp}")
print(f"            Scopes: {', '.join(scopes)}")

ig_lookup = api(
    PAGE_ID,
    {"fields": "instagram_business_account{id,username,name},connected_instagram_account{id,username}", "access_token": long_u},
    fatal=False,
)
ig_acc = None
if isinstance(ig_lookup, dict):
    ig_acc = ig_lookup.get("instagram_business_account") or ig_lookup.get("connected_instagram_account")

if ig_acc and ig_acc.get("id"):
    ig_id = str(ig_acc["id"])
    probe_page = api(f"{ig_id}/content_publishing_limit", {"fields": "quota_usage", "access_token": page_tok}, fatal=False)
    if isinstance(probe_page, dict) and "data" in probe_page:
        ig_tok, tok_kind = page_tok, "PAGE (NEVER EXPIRES)"
    else:
        ig_tok, tok_kind = long_u, "USER (~60 DAYS)"

    ig_cfg = {
        "ig_user_id": ig_id,
        "username": ig_acc.get("username", ""),
        "name": ig_acc.get("name", ""),
        "page_id": PAGE_ID,
        "graph_version": "v27.0",
        "access_token": ig_tok,
        "user_access_token": long_u,
        "token_type": tok_kind,
        "scopes": scopes,
        "updated_at_utc": now_iso,
    }
    ig_path.write_text(json.dumps(ig_cfg, indent=2) + "\n")
    os.chmod(ig_path, 0o600)
    hub_cfg["instagram"] = ig_cfg
    print(f"[INSTAGRAM] OK -> @{ig_cfg['username']} (ID: {ig_id}) | Token: {tok_kind}")
else:
    print("[INSTAGRAM] Not linked yet — confirm IG is switched to Professional & linked to Page 1510166482182362.")
    print(f"            Meta response: {json.dumps(ig_lookup)}")

hub_path.write_text(json.dumps(hub_cfg, indent=2) + "\n")
os.chmod(hub_path, 0o600)
