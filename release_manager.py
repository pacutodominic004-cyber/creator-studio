#!/usr/bin/env python3
"""Authen Dom One-Command Rollout Orchestrator (AFTER NINE 13-Item Queue)."""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import post_carousel

EAT = timezone(timedelta(hours=3))
DEFAULT_QUEUE_PATH = SCRIPT_DIR / "release_queue.json"
DEFAULT_MEDIA_DIR = Path("/sdcard/Download/After_Nine_Shorts")
DEFAULT_STATE_PATH = Path.home() / ".config" / "studio" / "release_state.json"
DEFAULT_YT_LINKS_PATH = Path.home() / "studio" / "release_packs" / "After_Nine_youtube_links.json"
DEFAULT_YT_FALLBACK = "https://youtube.com/@authendom"

ALL_PLATFORMS = ("fb", "ig", "tg", "bsky", "tt")
CAROUSEL_DEFAULT_PLATFORMS = ("fb", "tg", "bsky")
PLATFORM_ALIASES = {
    "fb": "fb",
    "facebook": "fb",
    "ig": "ig",
    "instagram": "ig",
    "tg": "tg",
    "telegram": "tg",
    "bsky": "bsky",
    "bluesky": "bsky",
    "tt": "tt",
    "tiktok": "tt",
}


def now_eat_iso():
    return datetime.now(EAT).isoformat(timespec="seconds")


def load_queue(queue_path=DEFAULT_QUEUE_PATH):
    path = Path(queue_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Release queue not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("items", [])
    if not isinstance(items, list) or not items:
        raise ValueError(f"Release queue has no items: {path}")
    return data


def _read_state_file(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data.setdefault("items", {})
        return data
    raise ValueError("State root must be a JSON object")


def load_state(state_path=DEFAULT_STATE_PATH):
    path = Path(state_path).expanduser()
    bak_path = path.with_name(f"{path.name}.bak")
    for idx, candidate in enumerate((path, bak_path)):
        if not candidate.is_file():
            continue
        try:
            data = _read_state_file(candidate)
            if idx == 1:
                print(f"[WARN] Recovered state from backup: {bak_path}", file=sys.stderr)
            return data
        except Exception as exc:
            print(f"[WARN] Corrupt state file {candidate}: {exc}", file=sys.stderr)
    return {"updated_at": None, "items": {}}


def save_state(state, state_path=DEFAULT_STATE_PATH):
    path = Path(state_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    bak_path = path.with_name(f"{path.name}.bak")
    state["updated_at"] = now_eat_iso()
    payload = json.dumps(state, indent=2) + "\n"
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp_path, 0o600)
        if path.is_file():
            try:
                _read_state_file(path)
                bak_tmp = path.with_name(f".{path.name}.bak.tmp.{os.getpid()}")
                bak_tmp.write_bytes(path.read_bytes())
                os.chmod(bak_tmp, 0o600)
                os.replace(bak_tmp, bak_path)
            except Exception:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def record_platform_failure(state, item_id, platform, error, status_code=None, state_path=DEFAULT_STATE_PATH):
    import net_session
    kind = net_session.classify_http_status(status_code)
    items = state.setdefault("items", {})
    plats = items.setdefault(item_id, {"platforms": {}}).setdefault("platforms", {})
    prev = plats.get(platform) or {}
    plats[platform] = {
        "status": "FAILED_PERMANENT" if kind == "permanent" else "FAILED_RETRIABLE",
        "at": now_eat_iso(),
        "http_status": status_code,
        "error": str(error)[:240],
        "attempts": int(prev.get("attempts", 0)) + 1,
    }
    save_state(state, state_path=state_path)



def record_platform_done(state, item_id, platform, post_id=None, manual=False, state_path=DEFAULT_STATE_PATH):
    items = state.setdefault("items", {})
    item_entry = items.setdefault(item_id, {"platforms": {}})
    plats = item_entry.setdefault("platforms", {})
    entry = {
        "status": "DONE",
        "updated_at": now_eat_iso(),
    }
    if post_id:
        entry["post_id"] = str(post_id)
    if manual:
        entry["manual"] = True
    plats[platform] = entry
    save_state(state, state_path=state_path)


def get_platform_status(state, item_id, platform):
    item_entry = state.get("items", {}).get(item_id, {})
    plat_entry = item_entry.get("platforms", {}).get(platform, {})
    st = plat_entry.get("status")
    return st if st in ("DONE", "FAILED_RETRIABLE", "FAILED_PERMANENT", "RUNNING") else "PENDING"


def parse_platforms(raw):
    if raw is None:
        return None
    out = []
    for tok in raw.split(","):
        key = tok.strip().lower()
        if not key:
            continue
        if key not in PLATFORM_ALIASES:
            raise ValueError(f"Unknown platform '{tok}'. Expected subset of: fb,ig,tg,bsky,tt")
        norm = PLATFORM_ALIASES[key]
        if norm not in out:
            out.append(norm)
    return out


def default_platforms_for_item(item):
    if item.get("type") == "carousel":
        return list(CAROUSEL_DEFAULT_PLATFORMS)
    return list(ALL_PLATFORMS)


def resolve_youtube_url(item, yt_links_path=DEFAULT_YT_LINKS_PATH):
    """Resolve YouTube video URL dynamically by yt_lookup_slug or track_num, with channel fallback."""
    path = Path(yt_links_path).expanduser()
    if not path.is_file():
        return DEFAULT_YT_FALLBACK
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_YT_FALLBACK

    videos = raw.get("videos") if isinstance(raw, dict) and isinstance(raw.get("videos"), dict) else raw
    if not isinstance(videos, dict):
        return DEFAULT_YT_FALLBACK

    slug = (item.get("yt_lookup_slug") or "").strip()
    track_num = item.get("track_num")
    matched = None

    if slug:
        if slug in videos:
            matched = videos[slug]
        else:
            slug_lower = slug.lower()
            for k, v in videos.items():
                if str(k).lower() == slug_lower:
                    matched = v
                    break

    if not matched and track_num is not None:
        prefix = f"{int(track_num):02d}_"
        for k, v in videos.items():
            if str(k).startswith(prefix):
                matched = v
                break

    if not matched:
        return DEFAULT_YT_FALLBACK

    val = str(matched).strip()
    if not val:
        return DEFAULT_YT_FALLBACK
    if val.startswith(("http://", "https://")):
        return val
    return f"https://youtu.be/{val}"


def render_caption(template, yt_url):
    text = template or ""
    if "{yt_url}" in text:
        return text.replace("{yt_url}", yt_url)
    return text


def check_item_media(item, media_dir=DEFAULT_MEDIA_DIR, carousel_dir=None):
    """Check whether local media file(s) exist for an item. Returns (ok: bool, detail: str)."""
    if item.get("type") == "carousel":
        files = item.get("files") or list(post_carousel.DEFAULT_SLIDE_NAMES)
        resolved, missing, ref_dir = post_carousel.find_carousel_slides(
            slide_names=files,
            search_dir=carousel_dir,
            extra_dirs=[media_dir] if media_dir else None,
        )
        if not missing and len(resolved) == len(files):
            return True, str(resolved[0].parent)
        return False, f"missing: {', '.join(missing)}"

    filename = item.get("file", "")
    path = Path(media_dir).expanduser() / filename
    return path.is_file(), str(path)


def print_status_table(items, state, media_dir=DEFAULT_MEDIA_DIR, carousel_dir=None):
    hdr = (
        f"{'ID':18s} | {'EAT SCHEDULE':16s} | {'VISUAL WORLD':32s} | {'FILE':7s} | "
        f"{'FB':7s} | {'IG':7s} | {'TG':7s} | {'BSKY':7s} | {'TT':7s}"
    )
    sep = "-" * len(hdr)
    print(hdr)
    print(sep)
    for item in items:
        item_id = item["id"]
        sched = item.get("scheduled_eat", "")
        world = item.get("visual_world", "")[:32]
        ok, _ = check_item_media(item, media_dir=media_dir, carousel_dir=carousel_dir)
        file_col = "OK" if ok else "MISSING"
        cols = {}
        for p in ALL_PLATFORMS:
            st = get_platform_status(state, item_id, p)
            if item.get("type") == "carousel" and p == "tt" and st == "PENDING":
                cols[p] = "N/A"
            else:
                cols[p] = st
        print(
            f"{item_id:18s} | {sched:16s} | {world:32s} | {file_col:7s} | "
            f"{cols['fb']:7s} | {cols['ig']:7s} | {cols['tg']:7s} | {cols['bsky']:7s} | {cols['tt']:7s}"
        )
    print(sep)


def pick_next_item(items, state, requested_platforms=None):
    for item in items:
        target_plats = requested_platforms or default_platforms_for_item(item)
        if item.get("type") == "carousel":
            target_plats = [p for p in target_plats if p != "tt"]
        if any(get_platform_status(state, item["id"], p) != "DONE" for p in target_plats):
            return item
    return None


def print_copy_paste_box(item, yt_url):
    tt_cap = render_caption(item.get("tiktok_caption", ""), yt_url)
    yt_title = render_caption(item.get("yt_title", ""), yt_url)
    yt_desc = render_caption(item.get("yt_description", ""), yt_url)

    bar = "=" * 74
    sub = "-" * 74
    print(f"\n{bar}")
    print(f"MANUAL COPY-PASTE BOX | {item['id']} ({item.get('title', '')})")
    print(f"Resolved YouTube URL  : {yt_url}")
    print(bar)
    print("[1] TIKTOK INBOX CAPTION")
    print(tt_cap)
    print(sub)
    print("[2] YOUTUBE SHORTS TITLE")
    print(yt_title)
    print("\n[3] YOUTUBE SHORTS DESCRIPTION")
    print(yt_desc)
    print(f"{bar}\n")


def run_subprocess(cmd):
    """Execute a child CLI command, streaming output to console and returning (rc, stdout, stderr)."""
    print(f"[EXEC] {shlex.join(cmd)}")
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stdout:
        print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n")
    if proc.stderr:
        print(proc.stderr, end="" if proc.stderr.endswith("\n") else "\n", file=sys.stderr)
    return proc.returncode, proc.stdout, proc.stderr


def _extract_id(pattern, text):
    m = re.search(pattern, text or "")
    return m.group(1) if m else None


def execute_item(
    item,
    state,
    media_dir=DEFAULT_MEDIA_DIR,
    carousel_dir=None,
    state_path=DEFAULT_STATE_PATH,
    yt_links_path=DEFAULT_YT_LINKS_PATH,
    requested_platforms=None,
    dry_run=False,
    force=False,
    public_base_url=None,
):
    item_id = item["id"]
    item_type = item.get("type", "video")
    yt_url = resolve_youtube_url(item, yt_links_path=yt_links_path)

    target_plats = list(requested_platforms) if requested_platforms else default_platforms_for_item(item)
    if item_type == "carousel" and "tt" in target_plats:
        print("[SKIP] tt is not supported for photo carousels (use TikTok app manually if desired).")
        target_plats = [p for p in target_plats if p != "tt"]

    pending = []
    for p in target_plats:
        if not force and get_platform_status(state, item_id, p) == "DONE":
            print(f"[SKIP] {item_id} -> {p} already DONE (pass --force to re-post).")
        else:
            pending.append(p)

    print(f"\n[ITEM] {item_id} | {item.get('scheduled_eat')} EAT | {item.get('visual_world')} | type={item_type}")
    print(f"[URL ] {yt_url}")
    print(f"[PLAN] Pending platforms: {', '.join(pending) if pending else 'NONE'}")

    if not pending:
        print(f"[DONE] All requested platforms for {item_id} are already marked DONE.")
        print_copy_paste_box(item, yt_url)
        return 0

    meta_caption = render_caption(item.get("meta_caption", ""), yt_url)
    hub_caption = render_caption(item.get("hub_caption", ""), yt_url)

    failures = []

    if item_type == "carousel":
        cmd = [
            sys.executable,
            str(SCRIPT_DIR / "post_carousel.py"),
            "--platforms",
            ",".join(pending),
            "--caption",
            meta_caption,
            "--url",
            yt_url,
        ]
        if carousel_dir:
            cmd.extend(["--dir", str(Path(carousel_dir).expanduser())])
        if public_base_url:
            cmd.extend(["--public-base-url", public_base_url])
        if dry_run:
            cmd.append("--dry-run")
            ok, detail = check_item_media(item, media_dir=media_dir, carousel_dir=carousel_dir)
            print(f"[DRY-RUN] Carousel media check: {'OK' if ok else 'MISSING'} ({detail})")
            print(f"[DRY-RUN] Would run: {shlex.join(cmd)}")
            print_copy_paste_box(item, yt_url)
            return 0

        rc, out, _ = run_subprocess(cmd)
        # Record every platform that printed OK even if another platform failed
        markers = {
            "fb": r"\[FACEBOOK\] OK \| Post ID:\s*([^\s(]+)",
            "tg": r"\[TELEGRAM\] OK \| Message IDs:\s*([^\s]+)",
            "bsky": r"\[BLUESKY \] OK \| URL:\s*(\S+)",
            "ig": r"\[INSTAGRAM\] OK \| IG Media ID:\s*([^\s]+)",
        }
        for p in pending:
            pid = _extract_id(markers[p], out)
            if pid:
                record_platform_done(state, item_id, p, post_id=pid, state_path=state_path)
            elif p == "ig" and "[INSTAGRAM] NOTICE:" in out:
                print("[INFO] Instagram carousel skipped with non-fatal notice (remains PENDING).")
            elif rc != 0:
                failures.append(p)
        if rc != 0 and not failures:
            failures.extend(pending)
    else:
        video_path = Path(media_dir).expanduser() / item["file"]
        if not video_path.is_file():
            if dry_run:
                print(f"[DRY-RUN][WARN] Local video file not found yet: {video_path}")
            else:
                print(f"[ERROR] Local video file not found: {video_path}")
                return 1

        # 1) Facebook + Instagram via fb_poster.py --target authen
        meta_plats = [p for p in ("fb", "ig") if p in pending]
        if meta_plats:
            fb_cmd = [
                sys.executable,
                str(SCRIPT_DIR / "fb_poster.py"),
                "--target",
                "authen",
                "--reel",
                str(video_path),
                "--text",
                meta_caption,
            ]
            if meta_plats == ["fb", "ig"]:
                fb_cmd.append("--ig-reel")
            elif meta_plats == ["ig"]:
                fb_cmd.append("--ig-only")

            if dry_run:
                print(f"[DRY-RUN] Would run: {shlex.join(fb_cmd)}")
            else:
                rc, out, _ = run_subprocess(fb_cmd)
                if "fb" in meta_plats:
                    fb_id = _extract_id(r"Video ID:\s*([A-Za-z0-9_-]+)", out)
                    if fb_id:
                        record_platform_done(state, item_id, "fb", post_id=fb_id, state_path=state_path)
                    elif rc == 0:
                        record_platform_done(state, item_id, "fb", state_path=state_path)
                    else:
                        failures.append("fb")
                if "ig" in meta_plats:
                    ig_id = _extract_id(r"IG Media ID:\s*([A-Za-z0-9_-]+)", out)
                    if ig_id:
                        record_platform_done(state, item_id, "ig", post_id=ig_id, state_path=state_path)
                    elif rc == 0:
                        record_platform_done(state, item_id, "ig", state_path=state_path)
                    else:
                        failures.append("ig")

        # 2) Telegram + Bluesky via studio_social_hub.py
        hub_plats = [p for p in ("tg", "bsky") if p in pending]
        if hub_plats:
            hub_cmd = [
                sys.executable,
                str(SCRIPT_DIR / "studio_social_hub.py"),
                "--video",
                str(video_path),
                "--caption",
                hub_caption,
                "--url",
                yt_url,
                "--platforms",
                ",".join(hub_plats),
            ]
            if dry_run:
                print(f"[DRY-RUN] Would run: {shlex.join(hub_cmd)}")
            else:
                rc, out, _ = run_subprocess(hub_cmd)
                if "tg" in hub_plats:
                    tg_id = _extract_id(r"\[TELEGRAM\] LIVE -> message_id\s+(\S+)", out)
                    if tg_id:
                        record_platform_done(state, item_id, "tg", post_id=tg_id, state_path=state_path)
                    elif rc == 0:
                        record_platform_done(state, item_id, "tg", state_path=state_path)
                    else:
                        failures.append("tg")
                if "bsky" in hub_plats:
                    bsky_url = _extract_id(r"\[BLUESKY \] LIVE ->\s+(\S+)", out)
                    if bsky_url:
                        record_platform_done(state, item_id, "bsky", post_id=bsky_url, state_path=state_path)
                    elif rc == 0:
                        record_platform_done(state, item_id, "bsky", state_path=state_path)
                    else:
                        failures.append("bsky")

        # 3) TikTok Inbox via tiktok_poster.py --video
        if "tt" in pending:
            tt_cmd = [
                sys.executable,
                str(SCRIPT_DIR / "tiktok_poster.py"),
                "--video",
                str(video_path),
            ]
            if dry_run:
                print(f"[DRY-RUN] Would run: {shlex.join(tt_cmd)}")
            else:
                rc, out, _ = run_subprocess(tt_cmd)
                tt_id = _extract_id(r"publish_id=([A-Za-z0-9._:-]+)", out)
                if rc == 0:
                    record_platform_done(state, item_id, "tt", post_id=tt_id, state_path=state_path)
                else:
                    failures.append("tt")

    print_copy_paste_box(item, yt_url)

    if failures:
        print(f"[WARN] Some platforms failed for {item_id}: {', '.join(failures)}. Re-run to retry only failed platforms.")
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Authen Dom AFTER NINE Rollout Orchestrator")
    ap.add_argument("--status", action="store_true", help="Print status table for all 13 rollout items")
    ap.add_argument("--next", action="store_true", help="Execute the next pending rollout item")
    ap.add_argument("--id", dest="item_id", default=None, help="Execute a specific rollout item by ID")
    ap.add_argument("--mark-done", dest="mark_done", default=None, help="Mark an item (or subset via --platforms) as DONE in state")
    ap.add_argument("--platforms", default=None, help="Comma-separated subset of platforms: fb,ig,tg,bsky,tt")
    ap.add_argument("--dry-run", action="store_true", help="Preview commands and copy-paste captions without posting or mutating state")
    ap.add_argument("--force", action="store_true", help="Re-run platforms even if already marked DONE")
    ap.add_argument("--media-dir", default=str(DEFAULT_MEDIA_DIR), help=f"Local Shorts directory (default: {DEFAULT_MEDIA_DIR})")
    ap.add_argument("--carousel-dir", default=None, help="Optional directory override for twilight_carousel slides")
    ap.add_argument("--public-base-url", default=None, help="Optional HTTPS base URL forwarded to post_carousel.py for IG")
    ap.add_argument("--queue", default=str(DEFAULT_QUEUE_PATH), help="Path to release_queue.json")
    ap.add_argument("--state-file", default=str(DEFAULT_STATE_PATH), help=f"Runtime state file (default: {DEFAULT_STATE_PATH})")
    ap.add_argument("--yt-links", default=str(DEFAULT_YT_LINKS_PATH), help=f"YouTube links JSON (default: {DEFAULT_YT_LINKS_PATH})")
    args = ap.parse_args(argv)

    queue = load_queue(args.queue)
    items = queue["items"]
    by_id = {it["id"]: it for it in items}
    state = load_state(args.state_file)
    requested_plats = parse_platforms(args.platforms) if args.platforms else None

    if args.mark_done:
        item = by_id.get(args.mark_done)
        if not item:
            print(f"[ERROR] Unknown item ID '{args.mark_done}'. Valid IDs: {', '.join(by_id)}")
            sys.exit(1)
        plats = requested_plats or default_platforms_for_item(item)
        for p in plats:
            record_platform_done(state, item["id"], p, manual=True, state_path=args.state_file)
        print(f"[OK] Marked {item['id']} DONE for: {', '.join(plats)} -> {args.state_file}")
        return 0

    if args.status:
        print_status_table(items, state, media_dir=args.media_dir, carousel_dir=args.carousel_dir)
        return 0

    if args.item_id or args.next:
        if args.item_id:
            target = by_id.get(args.item_id)
            if not target:
                print(f"[ERROR] Unknown item ID '{args.item_id}'. Valid IDs: {', '.join(by_id)}")
                sys.exit(1)
        else:
            target = pick_next_item(items, state, requested_platforms=requested_plats)
            if not target:
                print("[OK] All rollout items are DONE for the requested platforms!")
                return 0

        rc = execute_item(
            target,
            state,
            media_dir=args.media_dir,
            carousel_dir=args.carousel_dir,
            state_path=args.state_file,
            yt_links_path=args.yt_links,
            requested_platforms=requested_plats,
            dry_run=args.dry_run,
            force=args.force,
            public_base_url=args.public_base_url,
        )
        if rc != 0:
            sys.exit(rc)
        return 0

    ap.print_help()
    return 0


if __name__ == "__main__":
    main()
