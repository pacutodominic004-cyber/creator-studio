#!/usr/bin/env python3
"""Zero-prompt TikTok OAuth v2 (Desktop PKCE) setup for Authen Dom Studio."""
import hashlib, http.server, json, os, secrets, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

CFG_DIR = Path.home() / ".config/studio"
TT_PATH = CFG_DIR / "tiktok_tokens.json"
HUB_PATH = CFG_DIR / "social_tokens.json"

def load_tt():
    if not TT_PATH.exists():
        sys.exit(f"[ERROR] Missing {TT_PATH}")
    return json.loads(TT_PATH.read_text())

def save_tokens(tt_cfg):
    if TT_PATH.exists():
        shutil.copy2(TT_PATH, TT_PATH.with_suffix(".json.bak"))
        os.chmod(TT_PATH.with_suffix(".json.bak"), 0o600)
    TT_PATH.write_text(json.dumps(tt_cfg, indent=2) + "\n")
    os.chmod(TT_PATH, 0o600)

    if HUB_PATH.exists():
        shutil.copy2(HUB_PATH, HUB_PATH.with_suffix(".json.bak"))
        os.chmod(HUB_PATH.with_suffix(".json.bak"), 0o600)
        hub = json.loads(HUB_PATH.read_text())
    else:
        hub = {}
    hub["tiktok"] = tt_cfg
    HUB_PATH.write_text(json.dumps(hub, indent=2) + "\n")
    os.chmod(HUB_PATH, 0o600)

def main():
    tt = load_tt()
    key = tt["client_key"].strip()
    secret = tt["client_secret"].strip()
    redirect_uri = tt.get("redirect_uri", "http://127.0.0.1:8765/callback/")
    scopes = tt.get("scopes", "user.info.basic,video.upload")

    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(48)
    challenge = hashlib.sha256(verifier.encode("ascii")).hexdigest()

    auth_url = "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode({
        "client_key": key,
        "scope": scopes,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })

    result = {}

    class ReusableServer(http.server.HTTPServer):
        allow_reuse_address = True

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result["code"] = q.get("code", [None])[0]
            result["state"] = q.get("state", [None])[0]
            result["error"] = q.get("error", [None])[0]
            result["error_description"] = q.get("error_description", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Authen Dom Studio connected! Return to Termux.</h2>")
        def log_message(self, *args):
            pass

    parsed = urllib.parse.urlparse(redirect_uri)
    port = parsed.port or 8765
    srv = ReusableServer(("127.0.0.1", port), CallbackHandler)
    srv.timeout = 180

    print("\n=== AUTHORIZE AUTHEN DOM TIKTOK ===")
    print("Opening browser... (if it doesn't open, tap/copy this link into Chrome):\n")
    print(auth_url + "\n")
    if shutil.which("termux-open-url"):
        subprocess.run(["termux-open-url", auth_url], stderr=subprocess.DEVNULL)

    srv.handle_request()
    srv.server_close()

    if result.get("error"):
        sys.exit(f"[TIKTOK AUTH ERROR] {result['error']}: {result.get('error_description')}")
    if not result.get("code"):
        sys.exit("[ERROR] Timed out or no authorization code received.")
    if result.get("state") != state:
        sys.exit("[ERROR] OAuth state mismatch.")

    body = urllib.parse.urlencode({
        "client_key": key,
        "client_secret": secret,
        "code": result["code"],
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://open.tiktokapis.com/v2/oauth/token/",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            tok = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"[TOKEN EXCHANGE ERROR {e.code}] {e.read().decode('utf-8', 'ignore')}")

    if "access_token" not in tok:
        sys.exit(f"[TOKEN ERROR] {json.dumps(tok)}")

    now = int(time.time())
    tt.update({
        "open_id": tok.get("open_id", ""),
        "scope": tok.get("scope", scopes),
        "access_token": tok["access_token"],
        "expires_at": now + int(tok.get("expires_in", 86400)),
        "refresh_token": tok.get("refresh_token", ""),
        "refresh_expires_at": now + int(tok.get("refresh_expires_in", 31536000)),
    })
    save_tokens(tt)
    print(f"[TIKTOK] OK -> Authorized | open_id={tt['open_id']} | Scopes: {tt['scope']}")
    print("[SAVED] Merged into tiktok_tokens.json & social_tokens.json (Telegram/Bluesky/Facebook untouched).")

if __name__ == "__main__":
    main()
