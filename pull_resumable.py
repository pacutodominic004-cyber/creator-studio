#!/usr/bin/env python3
import json, os, subprocess, sys, time

prefix = sys.argv[1] if len(sys.argv) > 1 else ""
dl_dir = os.path.expanduser("~/storage/downloads/Studio_Exports")
os.makedirs(dl_dir, exist_ok=True)

subprocess.run(["rclone", "lsd", "gdrive:Studio/exports/"], check=True, stdout=subprocess.DEVNULL)
ls_raw = subprocess.check_output(
    ["rclone", "lsjson", "gdrive:Studio/exports/", "--include", f"{prefix}*"],
    text=True
)
items = [x for x in json.loads(ls_raw) if not x.get("IsDir")]
if not items:
    print(f"No files matching '{prefix}*' found in gdrive:Studio/exports/.")
    sys.exit(1)

for item in items:
    name = item["Name"]
    expected = int(item["Size"])
    file_id = item["ID"]
    final_path = os.path.join(dl_dir, name)
    part_path = final_path + ".part"

    if os.path.exists(final_path) and os.path.getsize(final_path) == expected:
        print(f"[SKIP] {name} already complete ({expected / (1024*1024):.1f} MiB)")
        continue

    print(f"[PULL] {name} ({expected / (1024*1024):.1f} MiB) with byte-offset resume...")
    while True:
        cur = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        if cur >= expected:
            break
        subprocess.run(["rclone", "lsd", "gdrive:Studio/exports/"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cfg = json.loads(subprocess.check_output(["rclone", "config", "dump"], text=True))
        token = json.loads(cfg["gdrive"]["token"])["access_token"]
        url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media"
        subprocess.run([
            "curl", "-L", "-C", "-",
            "--connect-timeout", "25",
            "--speed-limit", "10240", "--speed-time", "25",
            "--retry", "0",
            "-H", f"Authorization: Bearer {token}",
            url, "-o", part_path
        ], check=False)
        new_cur = os.path.getsize(part_path) if os.path.exists(part_path) else 0
        if new_cur >= expected:
            break
        print(f"  Paused at {new_cur / (1024*1024):.1f} / {expected / (1024*1024):.1f} MiB — resuming in 4s...")
        time.sleep(4)

    actual = os.path.getsize(part_path)
    assert actual == expected, f"Size mismatch for {name}: got {actual}, expected {expected}"
    os.replace(part_path, final_path)
    print(f"[DONE] {final_path} ({actual / (1024*1024):.1f} MiB)")
