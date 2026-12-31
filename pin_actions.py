import json, os, re, urllib.request

REPO = os.path.expanduser("~/studio/scripts")
WF_DIR = os.path.join(REPO, ".github", "workflows")
os.makedirs(WF_DIR, exist_ok=True)


def get_sha(owner_repo, ref):
    url = f"https://api.github.com/repos/{owner_repo}/commits/{ref}"
    req = urllib.request.Request(url, headers={"User-Agent": "creator-studio-ci"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode())["sha"]


print("Resolving exact 40-char commit SHAs from GitHub...")
sha_co = get_sha("actions/checkout", "v4")
sha_py = get_sha("actions/setup-python", "v5")
sha_th = get_sha("trufflesecurity/trufflehog", "main")
print(f"  checkout@v4     -> {sha_co}")
print(f"  setup-python@v5 -> {sha_py}")
print(f"  trufflehog@main -> {sha_th}")

ci_yml = f"""name: Studio CI & Secret Scan

on:
  push:
    branches: [ main ]
    paths-ignore:
      - 'reports/**'
  pull_request:
    branches: [ main ]
  workflow_dispatch:

permissions:
  contents: read

jobs:
  syntax-and-tests:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@{sha_co} # v4
        with:
          persist-credentials: false
      - name: Set up Python 3.12
        uses: actions/setup-python@{sha_py} # v5
        with:
          python-version: '3.12'
      - name: Install test dependencies
        run: python -m pip install --upgrade pip pytest requests pillow
      - name: Syntax & JSON verification
        run: |
          python -m py_compile *.py
          for f in *.sh; do [ -f "$f" ] && bash -n "$f"; done
          for f in *.json; do [ -f "$f" ] && python -m json.tool "$f" >/dev/null; done
      - name: Run unit tests
        run: python -m pytest -v

  secret-scan:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout full history
        uses: actions/checkout@{sha_co} # v4
        with:
          fetch-depth: 0
          persist-credentials: false
      - name: TruffleHog OSS secret scan
        uses: trufflesecurity/trufflehog@{sha_th} # main
        with:
          extra_args: --results=verified
"""

ci_path = os.path.join(WF_DIR, "ci.yml")
with open(ci_path, "w") as f:
    f.write(ci_yml)
print("Wrote:", ci_path)

radar_path = os.path.join(WF_DIR, "daily_radar.yml")
if os.path.exists(radar_path):
    with open(radar_path) as f:
        txt = f.read()
    txt = re.sub(r"actions/checkout@(?:v\d+(?:\.\d+)*|[0-9a-f]{40})(?:\s*#\s*v\d+(?:\.\d+)*)?", f"actions/checkout@{sha_co} # v4", txt)
    txt = re.sub(r"actions/setup-python@(?:v\d+(?:\.\d+)*|[0-9a-f]{40})(?:\s*#\s*v\d+(?:\.\d+)*)?", f"actions/setup-python@{sha_py} # v5", txt)
    with open(radar_path, "w") as f:
        f.write(txt)
    print("SHA-pinned:", radar_path)
