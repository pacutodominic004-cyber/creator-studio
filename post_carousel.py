#!/usr/bin/env python3
"""Authen Dom Multi-Platform Photo Carousel Publisher (FB + TG + Bsky + optional IG)."""
import argparse
import contextlib
import io
import json
import mimetypes
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import fb_poster
import ig_reel_helper
import studio_social_hub
from net_session import make_studio_session, request_with_retry

DEFAULT_SLIDE_NAMES = [
    "01_afro_soul.jpg",
    "02_soul_pop.jpg",
    "03_after_nine.jpg",
    "04_catalog.jpg",
]

DEFAULT_SEARCH_DIRS = [
    Path.home() / "storage" / "downloads" / "Studio_Exports",
    Path("/sdcard/Download/Studio_Exports"),
    Path.home() / "studio" / "exports" / "Campaigns" / "2027-01-04_twilight_carousel",
]

RCLONE_REMOTE_DIR = "gdrive:Studio/exports/Campaigns/2027-01-04_twilight_carousel"
DEFAULT_PULL_DEST = Path.home() / "studio" / "exports" / "Campaigns" / "2027-01-04_twilight_carousel"
DEFAULT_QUEUE_PATH = SCRIPT_DIR / "release_queue.json"
DEFAULT_FALLBACK_CAPTION = (
    "Four sides of the Authen Dom catalog at dusk — Afro-Soul, Soul-Pop, AFTER NINE, "
    "and full mixes on YouTube (@authendom). Which cover pulls you in first?"
)
BSKY_MAX_IMAGES = 4
BSKY_MAX_IMAGE_BYTES = 976_560  # Bluesky blob limit ~1 MB (976.56 KiB)


def load_default_carousel_caption(queue_path=DEFAULT_QUEUE_PATH):
    try:
        data = json.loads(Path(queue_path).read_text(encoding="utf-8"))
        for item in data.get("items", []):
            if item.get("id") == "twilight_carousel" or item.get("type") == "carousel":
                return item.get("meta_caption") or DEFAULT_FALLBACK_CAPTION
    except Exception:
        pass
    return DEFAULT_FALLBACK_CAPTION


def pull_from_drive(dest_dir=None):
    target = Path(dest_dir).expanduser() if dest_dir else DEFAULT_PULL_DEST
    target.mkdir(parents=True, exist_ok=True)
    cmd = ["rclone", "copy", RCLONE_REMOTE_DIR, str(target), "--progress"]
    print(f"[DRIVE] Running: {' '.join(cmd)}")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        raise RuntimeError(f"rclone copy failed with exit code {res.returncode}")
    return target


def find_carousel_slides(slide_names=None, search_dir=None, extra_dirs=None):
    """Locate carousel slide files either from explicit paths, --dir, or standard export dirs.

    Returns (resolved_paths, missing_entries, matched_dir).
    """
    names = list(slide_names) if slide_names else list(DEFAULT_SLIDE_NAMES)

    # Check if every entry is already an explicit path pointing to an existing file
    explicit = [Path(n).expanduser() for n in names]
    if explicit and all(p.is_file() for p in explicit):
        return explicit, [], explicit[0].parent

    candidate_dirs = []
    if search_dir:
        candidate_dirs.append(Path(search_dir).expanduser())
    else:
        candidate_dirs.extend(DEFAULT_SEARCH_DIRS)
        if extra_dirs:
            candidate_dirs.extend(Path(d).expanduser() for d in extra_dirs)

    for d in candidate_dirs:
        if not d.is_dir():
            continue
        found = [d / Path(n).name for n in names]
        if all(p.is_file() for p in found):
            return found, [], d

    # Report missing slides relative to best directory
    ref_dir = candidate_dirs[0] if candidate_dirs else Path(".")
    resolved = []
    missing = []
    for n in names:
        p = Path(n).expanduser()
        if p.is_file():
            resolved.append(p)
        else:
            cand = ref_dir / p.name
            if cand.is_file():
                resolved.append(cand)
            else:
                missing.append(p.name)
    return resolved, missing, ref_dir


def validate_slides(slide_paths):
    """Inspect slide files via Pillow and return verified metadata dicts."""
    infos = []
    for p in slide_paths:
        path = Path(p).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"Slide not found: {path}")
        size_bytes = path.stat().st_size
        if size_bytes <= 0:
            raise ValueError(f"Slide is empty (0 bytes): {path}")
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            width, height = img.size
            fmt = (img.format or path.suffix.lstrip(".") or "JPEG").upper()
        mime, _ = mimetypes.guess_type(str(path))
        if not mime:
            mime = "image/jpeg" if fmt in ("JPEG", "JPG") else f"image/{fmt.lower()}"
        infos.append({
            "path": path,
            "name": path.name,
            "width": int(width),
            "height": int(height),
            "format": fmt,
            "size_bytes": int(size_bytes),
            "mime": mime,
        })
    return infos


def _prepare_bsky_image_bytes(info):
    """Return image bytes + mime within Bluesky's 1 MB blob limit."""
    raw = info["path"].read_bytes()
    if len(raw) <= BSKY_MAX_IMAGE_BYTES:
        return raw, info["mime"]
    with Image.open(info["path"]) as img:
        rgb = img.convert("RGB")
        for quality in (88, 80, 72, 64):
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=quality, optimize=True)
            data = buf.getvalue()
            if len(data) <= BSKY_MAX_IMAGE_BYTES:
                return data, "image/jpeg"
        return data, "image/jpeg"


def publish_fb_carousel(slide_infos, caption, target="authen", sched_ts=None, session=None):
    cfg, page_id, token, ver, page_name = fb_poster.load_creds(target)
    sess = session or make_studio_session()
    fb_poster.announce_target(page_name, page_id, token, ver, session=sess)
    base = f"https://graph.facebook.com/{ver}"

    media_ids = []
    for idx, info in enumerate(slide_infos, 1):
        print(f"[FACEBOOK] Uploading unpublished slide {idx}/{len(slide_infos)}: {info['name']}...")
        with info["path"].open("rb") as fh:
            resp = sess.post(
                f"{base}/{page_id}/photos",
                data={"published": "false", "access_token": token},
                files={"source": (info["name"], fh, info["mime"])},
                timeout=120,
            ).json()
        if "error" in resp or "id" not in resp:
            raise RuntimeError(f"Facebook photo upload failed for {info['name']}: {resp}")
        media_ids.append(str(resp["id"]))

    feed_payload = {
        "message": caption,
        "access_token": token,
    }
    for idx, fbid in enumerate(media_ids):
        feed_payload[f"attached_media[{idx}]"] = json.dumps({"media_fbid": fbid})
    if sched_ts:
        feed_payload["published"] = "false"
        feed_payload["scheduled_publish_time"] = str(sched_ts)

    post_resp = sess.post(f"{base}/{page_id}/feed", data=feed_payload, timeout=60).json()
    if "error" in post_resp or "id" not in post_resp:
        raise RuntimeError(f"Facebook carousel feed post failed: {post_resp}")

    post_id = str(post_resp["id"])
    state_label = "scheduled" if sched_ts else "published"
    print(f"[FACEBOOK] OK | Post ID: {post_id} ({state_label}, {len(media_ids)} slides)")
    return post_id


def publish_tg_carousel(slide_infos, caption, url="", session=None):
    cfg = studio_social_hub.load_conf()
    tg = cfg.get("telegram")
    if not tg:
        raise RuntimeError("Telegram is not configured in ~/.config/studio/social_tokens.json")
    sess = session or make_studio_session()
    full_cap = f"{caption}\n\n{url}" if url and url not in caption else caption
    media_group = []
    files = {}

    with contextlib.ExitStack() as stack:
        for idx, info in enumerate(slide_infos):
            field = f"slide_{idx}"
            entry = {"type": "photo", "media": f"attach://{field}"}
            if idx == 0:
                entry["caption"] = full_cap[:1024]
            media_group.append(entry)
            fh = stack.enter_context(info["path"].open("rb"))
            files[field] = (info["name"], fh, info["mime"])

        print(f"[TELEGRAM] Sending {len(slide_infos)}-photo album to {tg['chat_id']}...")
        r = sess.post(
            f"https://api.telegram.org/bot{tg['bot_token']}/sendMediaGroup",
            data={"chat_id": tg["chat_id"], "media": json.dumps(media_group)},
            files=files,
            timeout=120,
        )
    res = r.json()
    if not res.get("ok"):
        raise RuntimeError(f"Telegram sendMediaGroup failed: {res}")
    msg_ids = [str(m["message_id"]) for m in res.get("result", [])]
    print(f"[TELEGRAM] OK | Message IDs: {','.join(msg_ids)}")
    return msg_ids


def publish_bsky_carousel(slide_infos, caption, url="", session=None):
    cfg = studio_social_hub.load_conf()
    bs = cfg.get("bluesky")
    if not bs:
        raise RuntimeError("Bluesky is not configured in ~/.config/studio/social_tokens.json")
    sess = session or make_studio_session()
    selected = slide_infos[:BSKY_MAX_IMAGES]
    if len(slide_infos) > BSKY_MAX_IMAGES:
        print(f"[BLUESKY ] Notice: Bluesky supports max {BSKY_MAX_IMAGES} images; using first {BSKY_MAX_IMAGES}.")

    sdata, pds_url = studio_social_hub.bsky_login(bs, session=sess)
    did = sdata["did"]
    access_jwt = sdata["accessJwt"]

    embed_images = []
    for idx, info in enumerate(selected, 1):
        img_bytes, mime = _prepare_bsky_image_bytes(info)
        print(f"[BLUESKY ] Uploading image {idx}/{len(selected)}: {info['name']} ({info['width']}x{info['height']})...")
        up = request_with_retry(
            sess,
            "POST",
            f"{pds_url}/xrpc/com.atproto.repo.uploadBlob",
            headers={
                "Authorization": f"Bearer {access_jwt}",
                "Content-Type": mime,
            },
            data=img_bytes,
            timeout=60,
        )
        up.raise_for_status()
        blob = up.json().get("blob")
        if not blob:
            raise RuntimeError(f"Bluesky uploadBlob returned no blob for {info['name']}: {up.text[:200]}")
        embed_images.append({
            "image": blob,
            "alt": info["path"].stem.replace("_", " ").strip(),
            "aspectRatio": {"width": info["width"], "height": info["height"]},
        })

    text = f"{caption}\n\n{url}" if url and url not in caption else caption
    if len(text) > 300:
        if url and len(url) + 4 < 300:
            trim_len = 300 - len(url) - 3
            text = f"{caption[:trim_len].rstrip()}…\n\n{url}"
        else:
            text = text[:300]

    from datetime import datetime, timezone
    record = {
        "$type": "app.bsky.feed.post",
        "text": text,
        "facets": studio_social_hub.build_bsky_facets(text),
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "embed": {
            "$type": "app.bsky.embed.images",
            "images": embed_images,
        },
    }
    post_r = sess.post(
        f"{pds_url}/xrpc/com.atproto.repo.createRecord",
        headers={"Authorization": f"Bearer {access_jwt}", "Content-Type": "application/json"},
        json={"repo": did, "collection": "app.bsky.feed.post", "record": record},
        timeout=30,
    )
    post_r.raise_for_status()
    uri = post_r.json().get("uri", "")
    rkey = uri.split("/")[-1]
    post_url = f"https://bsky.app/profile/{bs['handle']}/post/{rkey}"
    print(f"[BLUESKY ] OK | URL: {post_url}")
    return post_url


def publish_ig_carousel(
    slide_infos,
    caption,
    public_base_url=None,
    target="authen",
    poll_interval=4,
    max_wait=120,
    session=None,
):
    if not public_base_url:
        print(
            "[INSTAGRAM] NOTICE: Instagram Graph API carousels require public HTTPS image URLs "
            "(pass --public-base-url https://...) or a quick manual 4-slide upload from Studio_Exports "
            "in the Instagram app. Skipping IG without failing fb/tg/bsky."
        )
        return None

    ig_creds = ig_reel_helper.load_ig_creds(target)
    sess = session or make_studio_session()
    ig_user_id = ig_creds["ig_user_id"]
    token = ig_creds["token"]
    ver = ig_creds.get("graph_version", "v27.0")
    base = f"https://graph.facebook.com/{ver}"
    base_url = public_base_url.rstrip("/")

    child_ids = []
    for idx, info in enumerate(slide_infos, 1):
        img_url = f"{base_url}/{info['name']}"
        print(f"[INSTAGRAM] Creating carousel child {idx}/{len(slide_infos)}: {img_url}")
        resp = sess.post(
            f"{base}/{ig_user_id}/media",
            data={
                "image_url": img_url,
                "is_carousel_item": "true",
                "access_token": token,
            },
            timeout=60,
        ).json()
        if "id" not in resp:
            raise RuntimeError(f"Instagram carousel child failed for {info['name']}: {resp}")
        child_ids.append(str(resp["id"]))

    print(f"[INSTAGRAM] Creating CAROUSEL parent container ({len(child_ids)} children)...")
    parent = sess.post(
        f"{base}/{ig_user_id}/media",
        data={
            "media_type": "CAROUSEL",
            "children": ",".join(child_ids),
            "caption": caption,
            "access_token": token,
        },
        timeout=60,
    ).json()
    if "id" not in parent:
        raise RuntimeError(f"Instagram CAROUSEL parent container failed: {parent}")
    parent_id = str(parent["id"])

    max_polls = max(1, max_wait // poll_interval)
    status_code = "IN_PROGRESS"
    for attempt in range(1, max_polls + 1):
        st = request_with_retry(
            sess,
            "GET",
            f"{base}/{parent_id}",
            params={"fields": "status_code,status", "access_token": token},
            timeout=30,
        ).json()
        if "error" in st:
            raise RuntimeError(f"Instagram carousel status poll failed: {st['error']}")
        status_code = st.get("status_code", "FINISHED")
        print(f"            IG Carousel Status ({attempt}/{max_polls}): {status_code}")
        if status_code == "FINISHED":
            break
        if status_code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram carousel container failed ({status_code}): {st}")
        time.sleep(poll_interval)

    if status_code != "FINISHED":
        raise RuntimeError(f"Instagram carousel container timed out in state {status_code} ({parent_id})")

    pub = sess.post(
        f"{base}/{ig_user_id}/media_publish",
        data={"creation_id": parent_id, "access_token": token},
        timeout=60,
    ).json()
    if "id" not in pub:
        raise RuntimeError(f"Instagram carousel publish failed: {pub}")
    media_id = str(pub["id"])
    print(f"[INSTAGRAM] OK | IG Media ID: {media_id}")
    return media_id


def parse_platforms(raw):
    aliases = {
        "fb": "fb",
        "facebook": "fb",
        "tg": "tg",
        "telegram": "tg",
        "bsky": "bsky",
        "bluesky": "bsky",
        "ig": "ig",
        "instagram": "ig",
    }
    ordered = []
    for tok in raw.split(","):
        key = tok.strip().lower()
        if not key:
            continue
        if key not in aliases:
            raise ValueError(f"Unsupported carousel platform '{tok}'. Choose from fb,tg,bsky,ig.")
        norm = aliases[key]
        if norm not in ordered:
            ordered.append(norm)
    return ordered


def print_dry_run_summary(slide_infos, platforms, caption, url, schedule=None, public_base_url=None):
    print("=== CAROUSEL DRY RUN (NO NETWORK CALLS) ===")
    print(f"Slides verified ({len(slide_infos)}):")
    for idx, info in enumerate(slide_infos, 1):
        kb = info["size_bytes"] / 1024.0
        print(
            f"  {idx}. {info['path']} | {info['format']} | "
            f"{info['width']}x{info['height']} | {kb:.1f} KB | {info['mime']}"
        )
    print("\nCaption:")
    print(caption)
    if url:
        print(f"\nURL: {url}")
    if schedule:
        print(f"FB Schedule (EAT): {schedule}")
    print("\nAPI Targets:")
    for p in platforms:
        if p == "fb":
            sched_note = f" [scheduled: {schedule} EAT]" if schedule else ""
            print(f"  - fb  : POST /{{page_id}}/photos (published=false x{len(slide_infos)}) -> POST /{{page_id}}/feed (attached_media){sched_note}")
        elif p == "tg":
            print(f"  - tg  : POST /bot<token>/sendMediaGroup ({len(slide_infos)} photos, caption on slide 1)")
        elif p == "bsky":
            count = min(len(slide_infos), BSKY_MAX_IMAGES)
            print(f"  - bsky: POST com.atproto.repo.uploadBlob (x{count}) -> POST com.atproto.repo.createRecord (app.bsky.embed.images)")
        elif p == "ig":
            if public_base_url:
                base = public_base_url.rstrip("/")
                print(f"  - ig  : POST /{{ig_user_id}}/media (is_carousel_item=true x{len(slide_infos)} from {base}/...) -> CAROUSEL parent -> media_publish")
            else:
                print("  - ig  : NOTICE (non-fatal) — requires --public-base-url HTTPS URLs or manual upload from Studio_Exports")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Authen Dom Multi-Platform Photo Carousel Publisher")
    ap.add_argument("--platforms", default="fb,tg,bsky", help="Comma-separated platforms: fb,tg,bsky,ig (default: fb,tg,bsky)")
    ap.add_argument("--target", choices=["authen", "pacuto"], default="authen", help="Meta target profile (default: authen)")
    ap.add_argument("--dir", dest="search_dir", default=None, help="Directory containing carousel JPEG slides")
    ap.add_argument(
        "--slides",
        default=",".join(DEFAULT_SLIDE_NAMES),
        help="Comma-separated slide filenames or explicit paths",
    )
    ap.add_argument(
        "--pull-drive",
        action="store_true",
        help=f"Pull slides via rclone copy from {RCLONE_REMOTE_DIR} before publishing",
    )
    ap.add_argument("--caption", default=None, help="Post caption (defaults to twilight_carousel caption in release_queue.json)")
    ap.add_argument("--url", default="", help="Optional link URL for Telegram/Bluesky captions")
    ap.add_argument("--schedule", default=None, help="Facebook schedule time in EAT 'YYYY-MM-DD HH:MM' or Unix timestamp")
    ap.add_argument("--public-base-url", default=None, help="Public HTTPS base URL hosting the slides for IG carousel API")
    ap.add_argument("--dry-run", action="store_true", help="Validate local slides with Pillow and print targets without network calls")
    args = ap.parse_args(argv)

    platforms = parse_platforms(args.platforms)
    if not platforms:
        print("[ERROR] No platforms selected.")
        sys.exit(1)

    slide_names = [s.strip() for s in args.slides.split(",") if s.strip()]
    search_dir = args.search_dir

    if args.pull_drive:
        if args.dry_run:
            dest = Path(search_dir).expanduser() if search_dir else DEFAULT_PULL_DEST
            print(f"[DRY-RUN] Would run: rclone copy {RCLONE_REMOTE_DIR} {dest} --progress")
        else:
            pulled_dir = pull_from_drive(search_dir)
            search_dir = str(pulled_dir)

    resolved, missing, ref_dir = find_carousel_slides(slide_names=slide_names, search_dir=search_dir)
    if missing:
        searched = [str(Path(search_dir).expanduser())] if search_dir else [str(d) for d in DEFAULT_SEARCH_DIRS]
        print(f"[ERROR] Missing carousel slide(s): {', '.join(missing)}")
        print(f"        Searched: {', '.join(searched)}")
        print("        Tip: pass --dir <folder> or --pull-drive to sync from Google Drive.")
        sys.exit(1)

    slide_infos = validate_slides(resolved)
    caption = args.caption if args.caption is not None else load_default_carousel_caption()

    if args.dry_run:
        print_dry_run_summary(
            slide_infos,
            platforms,
            caption,
            args.url,
            schedule=args.schedule,
            public_base_url=args.public_base_url,
        )
        return 0

    sched_ts = fb_poster.parse_schedule_eat(args.schedule) if (args.schedule and "fb" in platforms) else None
    session = make_studio_session()

    failures = []
    for plat in platforms:
        try:
            if plat == "fb":
                publish_fb_carousel(slide_infos, caption, target=args.target, sched_ts=sched_ts, session=session)
            elif plat == "tg":
                publish_tg_carousel(slide_infos, caption, url=args.url, session=session)
            elif plat == "bsky":
                publish_bsky_carousel(slide_infos, caption, url=args.url, session=session)
            elif plat == "ig":
                publish_ig_carousel(
                    slide_infos,
                    caption,
                    public_base_url=args.public_base_url,
                    target=args.target,
                    session=session,
                )
        except Exception as exc:
            print(f"[{plat.upper()}] ERROR: {exc}")
            failures.append((plat, str(exc)))

    if failures:
        summary = ", ".join(f"{p}: {msg}" for p, msg in failures)
        print(f"[CAROUSEL] Completed with errors -> {summary}")
        sys.exit(1)
    return 0


if __name__ == "__main__":
    main()
