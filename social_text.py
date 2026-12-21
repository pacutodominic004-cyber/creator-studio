#!/usr/bin/env python3
"""Zero-prompt text, photo, and Telegram poll publisher for Authen Dom."""
import argparse, json, mimetypes, os, re, sys, uuid, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path

HUB_PATH = Path.home() / ".config/studio/social_tokens.json"

def load_hub():
    if not HUB_PATH.exists():
        sys.exit(f"[ERROR] Missing {HUB_PATH}")
    return json.loads(HUB_PATH.read_text())

def pick(d, keys, default=""):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return default

def http_json(url, payload=None, headers=None):
    hdrs = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"[HTTP {e.code}] {url}\n{e.read().decode('utf-8', 'ignore')}")

def tg_creds(cfg):
    tg = cfg.get("telegram", {})
    token = pick(tg, ["bot_token", "token", "api_token"])
    if not token:
        token = next((v.strip() for v in tg.values() if isinstance(v, str) and ":" in v), "")
    chat = pick(tg, ["chat_id", "channel_id", "channel"], "@authendom")
    if not token:
        sys.exit("[ERROR] Telegram bot token not found in social_tokens.json")
    return token, chat

def tg_send_photo(token, chat, photo_path, caption):
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(photo_path)[0] or "image/jpeg"
    body = bytearray()
    for name, val in [("chat_id", chat), ("caption", caption)]:
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode()
    fname = os.path.basename(photo_path)
    body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{fname}\"\r\nContent-Type: {mime}\r\n\r\n".encode()
    body += Path(photo_path).read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendPhoto",
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        sys.exit(f"[TELEGRAM PHOTO ERROR {e.code}] {e.read().decode('utf-8', 'ignore')}")

def post_telegram(cfg, text, photo=None, poll_q=None, poll_opts=None, pin=False):
    token, chat = tg_creds(cfg)
    base = f"https://api.telegram.org/bot{token}"
    if poll_q:
        opts = [o.strip() for o in (poll_opts or "").split("|") if o.strip()]
        if len(opts) < 2:
            sys.exit("[ERROR] --options needs at least 2 pipe-separated choices")
        res = http_json(f"{base}/sendPoll", {
            "chat_id": chat,
            "question": poll_q,
            "options": [{"text": o} for o in opts],
            "is_anonymous": True,
        })
        msg_id = res["result"]["message_id"]
        print(f"[TELEGRAM] OK -> Poll posted to {chat} (message_id={msg_id})")
    elif photo:
        res = tg_send_photo(token, chat, photo, text or "")
        msg_id = res["result"]["message_id"]
        print(f"[TELEGRAM] OK -> Photo posted to {chat} (message_id={msg_id})")
    else:
        res = http_json(f"{base}/sendMessage", {
            "chat_id": chat,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": False,
        })
        msg_id = res["result"]["message_id"]
        print(f"[TELEGRAM] OK -> Message posted to {chat} (message_id={msg_id})")
    if pin:
        http_json(f"{base}/pinChatMessage", {
            "chat_id": chat,
            "message_id": msg_id,
            "disable_notification": True,
        })
        print(f"[TELEGRAM] OK -> Pinned message_id={msg_id}")

def build_facets(text):
    facets = []
    for m in re.finditer(r"https?://[^\s]+", text):
        url = m.group(0).rstrip(".,!?;:)")
        s = len(text[:m.start()].encode("utf-8"))
        e = s + len(url.encode("utf-8"))
        facets.append({"index": {"byteStart": s, "byteEnd": e},
                       "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}]})
    for m in re.finditer(r"(?:^|(?<=\s))#([A-Za-z0-9_]+)", text):
        s = len(text[:m.start()].encode("utf-8"))
        e = len(text[:m.end()].encode("utf-8"))
        facets.append({"index": {"byteStart": s, "byteEnd": e},
                       "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group(1)}]})
    return facets

def post_bluesky(cfg, text, photo=None, alt=""):
    bs = cfg.get("bluesky", {})
    ident = pick(bs, ["handle", "identifier", "username", "did"], "authendom.bsky.social").lstrip("@")
    pw = pick(bs, ["app_password", "password", "pass", "secret"])
    pds = pick(bs, ["pds", "service", "host"], "https://bsky.social")
    if not pds.startswith("http"):
        pds = "https://" + pds
    if not pw:
        sys.exit("[ERROR] Bluesky app password not found in social_tokens.json")

    sess = http_json(f"{pds.rstrip('/')}/xrpc/com.atproto.server.createSession",
                     {"identifier": ident, "password": pw})
    jwt, did = sess["accessJwt"], sess["did"]
    for svc in sess.get("didDoc", {}).get("service", []):
        if svc.get("id") == "#atproto_pds" and svc.get("serviceEndpoint"):
            pds = svc["serviceEndpoint"]
            break

    record = {
        "$type": "app.bsky.feed.post",
        "text": text,
        "langs": ["en"],
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    facets = build_facets(text)
    if facets:
        record["facets"] = facets

    if photo:
        mime = mimetypes.guess_type(photo)[0] or "image/jpeg"
        req = urllib.request.Request(
            f"{pds.rstrip('/')}/xrpc/com.atproto.repo.uploadBlob",
            data=Path(photo).read_bytes(),
            headers={"Authorization": f"Bearer {jwt}", "Content-Type": mime},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as r:
            blob = json.loads(r.read().decode("utf-8"))["blob"]
        record["embed"] = {
            "$type": "app.bsky.embed.images",
            "images": [{"alt": alt or "Authen Dom", "image": blob}],
        }

    res = http_json(f"{pds.rstrip('/')}/xrpc/com.atproto.repo.createRecord",
                    {"repo": did, "collection": "app.bsky.feed.post", "record": record},
                    headers={"Authorization": f"Bearer {jwt}"})
    rkey = res["uri"].split("/")[-1]
    print(f"[BLUESKY ] OK -> https://bsky.app/profile/{ident}/post/{rkey}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--platforms", default="telegram,bluesky")
    ap.add_argument("--text", default="")
    ap.add_argument("--photo", default=None)
    ap.add_argument("--alt", default="")
    ap.add_argument("--poll", default=None)
    ap.add_argument("--options", default=None)
    ap.add_argument("--pin", action="store_true")
    args = ap.parse_args()
    cfg = load_hub()
    plats = [p.strip().lower() for p in args.platforms.split(",") if p.strip()]
    if "telegram" in plats:
        post_telegram(cfg, args.text, args.photo, args.poll, args.options, args.pin)
    if "bluesky" in plats and args.text:
        post_bluesky(cfg, args.text, args.photo, args.alt)

if __name__ == "__main__":
    main()
