import json, os, shutil

AUTO_CELL = r'''#@title ⚡ ONE-TAP AUTOPILOT (Zero-Popup Rclone + Demucs Sync + 1080p T4 + Auto-Disconnect)
auto_disconnect_t4 = True #@param {type:"boolean"}
import base64, os, runpy, subprocess, time
from google.colab import runtime, userdata

use_rclone = False
try:
    rc = userdata.get('RCLONE_CONF')
except Exception:
    rc = None

if rc and rc.strip():
    raw = rc.strip()
    if not raw.startswith('['):
        raw = base64.b64decode(''.join(raw.split())).decode('utf-8')
    os.makedirs('/root/.config/rclone', exist_ok=True)
    with open('/root/.config/rclone/rclone.conf', 'w') as f:
        f.write(raw.strip() + '\n')
    os.chmod('/root/.config/rclone/rclone.conf', 0o600)
    if subprocess.run(['which', 'rclone'], capture_output=True).returncode != 0:
        print('-> Installing rclone...', flush=True)
        subprocess.run('apt-get -qq update && apt-get -qq install -y rclone', shell=True, check=False)
    os.makedirs('/content/work/scripts', exist_ok=True)
    chk = subprocess.run(['rclone', 'copy', 'gdrive:Studio/scripts/colab_autopilot.py', '/content/work/scripts/'], capture_output=True, text=True)
    if chk.returncode == 0 and os.path.exists('/content/work/scripts/colab_autopilot.py'):
        subprocess.run(['rclone', 'copy', 'gdrive:Studio/scripts/style_ass.py', '/content/work/scripts/'], check=True)
        use_rclone = True
        print('OK: Connected to Google Drive via RCLONE_CONF (zero popups!)', flush=True)
    else:
        print('Note: RCLONE_CONF failed — falling back to drive.mount.', flush=True)
        print(chk.stderr.strip()[:250], flush=True)

if use_rclone:
    os.environ['STUDIO_MODE'] = 'rclone'
    runpy.run_path('/content/work/scripts/colab_autopilot.py', run_name='__main__')
else:
    from google.colab import drive
    os.environ['STUDIO_MODE'] = 'drive'
    drive.mount('/content/drive', force_remount=False)
    runpy.run_path('/content/drive/MyDrive/Studio/scripts/colab_autopilot.py', run_name='__main__')

if auto_disconnect_t4:
    if not use_rclone:
        print('\nFlushing finished 1080p MP4 to Google Drive...', flush=True)
        drive.flush_and_unmount()
        time.sleep(3)
    print('All files safely synced! Shutting down & deleting T4 runtime.', flush=True)
    runtime.unassign()
'''

nb_path = os.path.expanduser("~/studio/scripts/Master_Creator_Studio.ipynb")
os.makedirs(os.path.expanduser("~/studio/tmp"), exist_ok=True)
shutil.copy2(nb_path, os.path.expanduser("~/studio/tmp/Master_Creator_Studio.pre_b64.ipynb"))
nb = json.load(open(nb_path, encoding="utf-8"))
ls = AUTO_CELL.splitlines()
src = [l + "\n" for l in ls[:-1]] + [ls[-1]]
cell_obj = {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": src}
cells = nb.get("cells", [])
if cells and "ONE-TAP AUTOPILOT" in "".join(cells[0].get("source", [])):
    cells[0] = cell_obj
else:
    cells.insert(0, cell_obj)
nb["cells"] = cells
json.dump(nb, open(nb_path, "w", encoding="utf-8"), indent=1)
print("Patched Cell #0 with Base64 RCLONE_CONF decoder!")
