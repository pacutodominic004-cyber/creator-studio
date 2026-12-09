import json, os, shutil

AUTO_CELL = r'''#@title ⚡ ONE-TAP AUTOPILOT (Align + Style + 1080p T4 Render + Auto-Disconnect)
auto_disconnect_t4 = True #@param {type:"boolean"}
import runpy, time
from google.colab import drive, runtime

drive.mount('/content/drive', force_remount=False)
runpy.run_path('/content/drive/MyDrive/Studio/scripts/colab_autopilot.py', run_name='__main__')

if auto_disconnect_t4:
    print("\nFlushing finished 1080p MP4 to Google Drive...", flush=True)
    drive.flush_and_unmount()
    time.sleep(3)
    print("All files safely synced! Shutting down & deleting T4 runtime.", flush=True)
    runtime.unassign()
'''

nb_path = os.path.expanduser("~/studio/scripts/Master_Creator_Studio.ipynb")
os.makedirs(os.path.expanduser("~/studio/tmp"), exist_ok=True)
shutil.copy2(nb_path, os.path.expanduser("~/studio/tmp/Master_Creator_Studio.pre_auto.ipynb"))
nb = json.load(open(nb_path, encoding="utf-8"))

ls = AUTO_CELL.splitlines()
src = [l + "\n" for l in ls[:-1]] + [ls[-1]]
cell_obj = {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": src}

cells = nb.get("cells", [])
if cells and "ONE-TAP AUTOPILOT" in "".join(cells[0].get("source", [])):
    cells[0] = cell_obj
    print("Updated existing Cell #0 (ONE-TAP AUTOPILOT)")
else:
    cells.insert(0, cell_obj)
    print("Inserted new Cell #0 (ONE-TAP AUTOPILOT) at the top!")

nb["cells"] = cells
json.dump(nb, open(nb_path, "w", encoding="utf-8"), indent=1)
