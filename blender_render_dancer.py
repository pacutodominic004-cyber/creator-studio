import bpy, json, math, os, sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
fbx_path, out_dir = argv[0], argv[1]
bpm, palette = float(argv[2]), argv[3]
W, H, SAMPLES, FPS = int(argv[4]), int(argv[5]), int(argv[6]), 24

os.makedirs(out_dir, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.fps = FPS

bpy.ops.import_scene.fbx(filepath=fbx_path, automatic_bone_orientation=True)
arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
assert meshes, f"No mesh found in {fbx_path}"

act = arms[0].animation_data.action if (arms and arms[0].animation_data and arms[0].animation_data.action) else (bpy.data.actions[0] if bpy.data.actions else None)
if act and arms and (not arms[0].animation_data or not arms[0].animation_data.action):
    arms[0].animation_data_create()
    arms[0].animation_data.action = act

bar_sec = 240.0 / max(40.0, bpm)
f0, f1 = act.frame_range if (act and act.fcurves) else (1.0, 49.0)
best_bars = min([1, 2, 4, 8], key=lambda b: abs(math.log((b * bar_sec) / max(0.8, (f1 - f0) / 24.0))))
n_frames = max(24, int(round(best_bars * bar_sec * FPS)))

if act and act.fcurves and (f1 - f0) > 1.0:
    sx = n_frames / (f1 - f0)
    for fc in act.fcurves:
        for kp in fc.keyframe_points:
            kp.co.x = 1.0 + (kp.co.x - f0) * sx
            kp.handle_left.x = 1.0 + (kp.handle_left.x - f0) * sx
            kp.handle_right.x = 1.0 + (kp.handle_right.x - f0) * sx
        fc.update()

sc.frame_start, sc.frame_end = 1, n_frames
mins, maxs = [1e9, 1e9, 1e9], [-1e9, -1e9, -1e9]
for fr in sorted(set(int(1 + i * (n_frames - 1) / 6) for i in range(7))):
    sc.frame_set(fr)
    deps = bpy.context.evaluated_depsgraph_get()
    for m in meshes:
        ev = m.evaluated_get(deps)
        for c in ev.bound_box:
            w = ev.matrix_world @ Vector(c)
            for k in range(3):
                mins[k], maxs[k] = min(mins[k], w[k]), max(maxs[k], w[k])

cx, cy, min_z, char_h = (mins[0] + maxs[0]) * 0.5, (mins[1] + maxs[1]) * 0.5, mins[2], max(0.2, maxs[2] - mins[2])
for o in bpy.data.objects:
    if o.parent is None and o.type in ("ARMATURE", "MESH", "EMPTY"):
        o.location.x -= cx; o.location.y -= cy; o.location.z -= min_z

bpy.ops.mesh.primitive_plane_add(size=char_h * 2.6, location=(0.0, 0.0, 0.0))
bpy.context.active_object.is_shadow_catcher = True

cam_d = bpy.data.cameras.new("Cam")
cam_d.lens = 58.0
cam = bpy.data.objects.new("Cam", cam_d)
bpy.context.collection.objects.link(cam)
dist = char_h * 2.55
cam.location = (dist * 0.14, -dist, char_h * 0.52)
cam.rotation_euler = (Vector((0.0, 0.0, char_h * 0.49)) - cam.location).to_track_quat("-Z", "Y").to_euler()
sc.camera = cam

PALS = {
    "candlelight_gold": ((1.0, 0.91, 0.78), (1.0, 0.70, 0.34), (0.30, 0.18, 0.42)),
    "champagne_ivory":  ((1.0, 0.95, 0.88), (1.0, 0.88, 0.68), (0.22, 0.26, 0.40)),
    "teal_moonlight":   ((0.84, 0.93, 1.0), (0.36, 0.88, 0.90), (0.14, 0.20, 0.36)),
}
c_key, c_rim, c_fill = PALS.get(palette, PALS["candlelight_gold"])
es = (char_h / 1.75) ** 2

def add_area(name, loc, target, col, watts, sz):
    ld = bpy.data.lights.new(name, type="AREA")
    ld.color, ld.energy, ld.size = col, watts * es, sz * (char_h / 1.75)
    lo = bpy.data.objects.new(name, ld)
    bpy.context.collection.objects.link(lo)
    lo.location = loc
    lo.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

add_area("Key",  (-char_h * 1.4, -char_h * 1.6, char_h * 1.5), (0, 0, char_h * 0.55), c_key, 160, 1.4)
add_area("Rim",  ( char_h * 1.3,  char_h * 1.5, char_h * 1.35),(0, 0, char_h * 0.60), c_rim, 340, 1.1)
add_area("Fill", ( char_h * 1.6, -char_h * 1.1, char_h * 0.8), (0, 0, char_h * 0.45), c_fill, 55, 2.0)

w = bpy.data.worlds.new("DarkWorld")
sc.world = w
w.use_nodes = True
bg = w.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value, bg.inputs[1].default_value = (0.04, 0.03, 0.06, 1.0), 0.25

sc.render.engine = "CYCLES"
sc.cycles.samples, sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.glossy_bounces = SAMPLES, 4, 2, 2
sc.cycles.use_denoising = True
try: sc.cycles.denoiser = "OPENIMAGEDENOISE"
except Exception: pass
sc.render.film_transparent = True
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = W, H, 100
sc.render.image_settings.file_format, sc.render.image_settings.color_mode = "PNG", "RGBA"
try: sc.view_settings.view_transform = "AgX"
except Exception: pass

prefs = bpy.context.preferences.addons["cycles"].preferences
sc.cycles.device = "CPU"
for dt in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = dt
        prefs.get_devices()
        if any(d.type == dt for d in prefs.devices):
            for d in prefs.devices: d.use = (d.type == dt)
            sc.cycles.device = "GPU"
            print(f"-> Blender Cycles GPU active: {dt}", flush=True)
            break
    except Exception:
        pass

sc.render.filepath = os.path.join(out_dir, "f_")
bpy.ops.render.render(animation=True)
json.dump({"bars": best_bars, "frames": n_frames, "bpm": bpm}, open(os.path.join(out_dir, "meta.json"), "w"))
print(f"-> Rendered {n_frames} frames ({best_bars} bars @ {bpm:.1f} BPM) -> {out_dir}", flush=True)
