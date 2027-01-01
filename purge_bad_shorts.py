#!/usr/bin/env python3
import argparse, json, os, sys, urllib.parse, requests

CONF_P = os.path.expanduser("~/.config/studio/social_tokens.json")
LOG_P  = os.path.expanduser("~/studio/release_packs/social_post_log.json")

def load_conf():
    if not os.path.isfile(CONF_P):
        raise SystemExit(f"Missing {CONF_P}")
    return json.load(open(CONF_P, encoding="utf-8"))

def bsky_session(bs):
    r = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": bs["handle"], "password": bs["app_password"]},
        timeout=25,
    )
    r.raise_for_status()
    sdata = r.json()
    pds = "https://bsky.social"
    for svc in sdata.get("didDoc", {}).get("service", []):
        if svc.get("id") == "#atproto_pds" and svc.get("serviceEndpoint"):
            pds = svc["serviceEndpoint"].rstrip("/")
            break
    return sdata, pds

def audit_bluesky(cfg, limit=30):
    bs = cfg.get("bluesky")
    if not bs:
        print("[BLUESKY] Not configured.")
        return []
    sdata, pds = bsky_session(bs)
    r = requests.get(
        f"{pds}/xrpc/com.atproto.repo.listRecords",
        params={"repo": sdata["did"], "collection": "app.bsky.feed.post", "limit": limit},
        headers={"Authorization": f"Bearer {sdata['accessJwt']}"},
        timeout=25,
    )
    r.raise_for_status()
    recs = r.json().get("records", [])
    print(f"\n=== BLUESKY RECENT POSTS ({len(recs)}) ===")
    targets = []
    for rec in recs:
        uri = rec.get("uri", "")
        rkey = uri.split("/")[-1] if uri else ""
        val = rec.get("value", {})
        emb = val.get("embed") or {}
        etype = emb.get("$type", "")
        is_vid = "video" in etype.lower()
        txt = (val.get("text") or "").replace("\n", " ")[:90]
        tag = "VIDEO/SHORT" if is_vid else "TEXT/IMG   "
        print(f"  [{tag}] rkey={rkey} | {txt}")
        if is_vid:
            targets.append(rkey)
    return targets

def delete_bluesky_rkeys(cfg, rkeys):
    bs = cfg.get("bluesky")
    sdata, pds = bsky_session(bs)
    for rkey in rkeys:
        r = requests.post(
            f"{pds}/xrpc/com.atproto.repo.deleteRecord",
            headers={"Authorization": f"Bearer {sdata['accessJwt']}", "Content-Type": "application/json"},
            json={"repo": sdata["did"], "collection": "app.bsky.feed.post", "rkey": rkey},
            timeout=25,
        )
        print(f"  [BSKY DEL] rkey={rkey} -> HTTP {r.status_code}")

def audit_and_delete_telegram(cfg, msg_ids, apply=False):
    tg = cfg.get("telegram")
    if not tg:
        print("[TELEGRAM] Not configured.")
        return
    base = f"https://api.telegram.org/bot{tg['bot_token']}"
    print(f"\n=== TELEGRAM TARGET MESSAGE IDS ({len(msg_ids)}) ===")
    for mid in msg_ids:
        print(f"  message_id={mid}")
    if not apply:
        return
    for mid in msg_ids:
        r = requests.post(f"{base}/deleteMessage", json={"chat_id": tg["chat_id"], "message_id": int(mid)}, timeout=20).json()
        print(f"  [TG DEL] message_id={mid} -> ok={r.get('ok')} ({r.get('description','')})")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Actually delete flagged Bluesky video posts & specified Telegram message IDs")
    ap.add_argument("--bsky-rkeys", default="", help="Comma-separated rkeys to delete (default: all recent video posts)")
    ap.add_argument("--tg-ids", default="", help="Comma-separated Telegram message_ids to delete")
    ap.add_argument("--limit", type=int, default=30)
    args = ap.parse_args()

    cfg = load_conf()
    vid_rkeys = audit_bluesky(cfg, limit=args.limit)
    chosen_rkeys = [x.strip() for x in args.bsky_rkeys.split(",") if x.strip()] or vid_rkeys
    tg_ids = [x.strip() for x in args.tg_ids.split(",") if x.strip()]
    if not tg_ids and os.path.isfile(LOG_P):
        try:
            log = json.load(open(LOG_P, encoding="utf-8"))
            tg_ids = [str(x) for x in log.get("telegram_message_ids", [])]
        except Exception:
            pass

    audit_and_delete_telegram(cfg, tg_ids, apply=False)

    if not args.apply:
        print("\n[DRY-RUN] Nothing deleted.")
        print("To delete Bluesky video posts & Telegram IDs above:")
        print(f"  python3 ~/studio/scripts/purge_bad_shorts.py --apply --bsky-rkeys \"{','.join(chosen_rkeys)}\" --tg-ids \"{','.join(tg_ids)}\"")
        return

    if chosen_rkeys:
        delete_bluesky_rkeys(cfg, chosen_rkeys)
    if tg_ids:
        audit_and_delete_telegram(cfg, tg_ids, apply=True)

if __name__ == "__main__":
    main()
