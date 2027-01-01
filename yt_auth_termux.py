#!/usr/bin/env python3
import configparser, http.server, json, os, subprocess, urllib.error, urllib.parse, urllib.request

RCLONE_CONF = os.path.expanduser("~/.config/rclone/rclone.conf")
TOKEN_OUT   = os.path.expanduser("~/.config/studio/yt_token.json")
PORT        = 53682
REDIRECT    = f"http://127.0.0.1:{PORT}/"
SCOPE       = "https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/youtube.force-ssl"

cfg = configparser.ConfigParser()
cfg.read(RCLONE_CONF)
sec = "gdrive" if "gdrive" in cfg else cfg.sections()[0]
cid = cfg[sec].get("client_id", "").strip()
csec = cfg[sec].get("client_secret", "").strip()
if not cid or not csec:
    raise SystemExit("client_id/client_secret not found in ~/.config/rclone/rclone.conf")

auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": cid,
    "redirect_uri": REDIRECT,
    "response_type": "code",
    "scope": SCOPE,
    "access_type": "offline",
    "prompt": "consent",
})

got = {}
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        qs = urllib.parse.parse_qs(parsed.query)
        if "code" in qs:
            got["code"] = qs["code"][0]
        elif "error" in qs:
            got["error"] = qs["error"][0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        msg = "YouTube authorization complete! Switch back to Termux." if got.get("code") else f"Error: {got.get('error')}"
        self.wfile.write(f"<html><body style='font-family:sans-serif;padding:2rem'><h2>{msg}</h2></body></html>".encode())
    def log_message(self, *args):
        pass

srv = http.server.HTTPServer(("127.0.0.1", PORT), Handler)
print("\nOpening Google sign-in... Select your Authen Dom channel and tap Allow.")
print("(If Google shows 'app not verified', tap Advanced -> Go to app -> Allow)\n")
print(auth_url + "\n")
try:
    subprocess.Popen(["termux-open-url", auth_url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except Exception:
    pass

while "code" not in got and "error" not in got:
    srv.handle_request()
srv.server_close()

if not got.get("code"):
    raise SystemExit(f"Authorization failed: {got.get('error')}")

data = urllib.parse.urlencode({
    "code": got["code"],
    "client_id": cid,
    "client_secret": csec,
    "redirect_uri": REDIRECT,
    "grant_type": "authorization_code",
}).encode("utf-8")

req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
try:
    tok = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))
except urllib.error.HTTPError as e:
    raise SystemExit("Token exchange failed: " + e.read().decode("utf-8", errors="ignore"))

if not tok.get("refresh_token"):
    raise SystemExit("No refresh_token returned. Revoke the app at myaccount.google.com/permissions and re-run.")

saved = {
    "client_id": cid,
    "client_secret": csec,
    "refresh_token": tok["refresh_token"],
    "access_token": tok.get("access_token", ""),
}
with open(TOKEN_OUT, "w", encoding="utf-8") as f:
    json.dump(saved, f, indent=2)
os.chmod(TOKEN_OUT, 0o600)

ch_req = urllib.request.Request(
    "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
    headers={"Authorization": f"Bearer {saved['access_token']}"}
)
try:
    ch = json.loads(urllib.request.urlopen(ch_req, timeout=30).read().decode("utf-8"))
    items = ch.get("items", [])
    if items:
        sn = items[0]["snippet"]
        print(f"\nVERIFIED YOUTUBE CHANNEL: {sn.get('title')} (ID: {items[0]['id']})")
        print(f"Saved token -> {TOKEN_OUT}")
    else:
        print("\nWARNING: Authorized Google account has no YouTube channel linked. Re-run and pick your channel.")
except urllib.error.HTTPError as e:
    print("Channel check failed:", e.read().decode("utf-8", errors="ignore"))
