import bpy, glob, json, math, os, sys
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
data = json.load(open(argv[0], encoding="utf-8"))
out_dir = argv[1]
n_frames, fps = int(data["n_frames"]), int(data["fps"])
drums, bass = data["drums"], data["bass"]
rig_dir = data.get("rig_dir", "")

PAL = {
    "candlelight_gold": (1.0, 0.74, 0.30),
    "champagne_ivory":  (0.98, 0.93, 0.84),
    "teal_moonlight":   (0.32, 0.90, 0.88),
}
rim_rgb = PAL.get(data.get("waveform_style", "candlelight_gold"), PAL["candlelight_gold"])

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 8
scene.cycles.max_bounces = 1
scene.cycles.diffuse_bounces = 1
scene.cycles.glossy_bounces = 1
scene.cycles.use_adaptive_sampling = True
scene.cycles.use_denoising = False
scene.render.film_transparent = True
scene.render.resolution_x = 420
scene.render.resolution_y = 620
scene.render.resolution_percentage = 100
scene.render.fps = fps
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.render.image_settings.color_depth = "8"
try:
    scene.view_settings.view_transform = "Standard"
except Exception:
    pass
scene.frame_start, scene.frame_end = 1, n_frames

def make_rim_mat(name, strength=5.5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader")
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.50
    body = nt.nodes.new("ShaderNodeBsdfPrincipled")
    body.inputs["Base Color"].default_value = (0.18, 0.14, 0.10, 1.0)
    body.inputs["Metallic"].default_value = 0.80
    body.inputs["Roughness"].default_value = 0.25
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = (*rim_rgb, 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(lw.outputs["Facing"], mix.inputs["Fac"])
    nt.links.new(body.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m, em

mat_body, em_node = make_rim_mat("DancerRim", 5.5)

rigs = []
if rig_dir and os.path.isdir(rig_dir):
    for ext in ("*.glb", "*.gltf", "*.fbx"):
        rigs.extend(sorted(glob.glob(os.path.join(rig_dir, ext))))

if rigs:
    rp = rigs[0]
    if rp.lower().endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=rp)
    else:
        bpy.ops.import_scene.gltf(filepath=rp)
    root = bpy.data.objects.new("RigRoot", None)
    scene.collection.objects.link(root)
    meshes = [o for o in scene.objects if o.type == "MESH"]
    for o in list(scene.objects):
        if o != root and o.parent is None:
            o.parent = root
    zs = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    if zs:
        min_z, max_z = min(v.z for v in zs), max(v.z for v in zs)
        sc = 1.75 / max(0.01, max_z - min_z)
        root.scale = (sc, sc, sc)
        root.location = (0, 0, -min_z * sc)
    for f in range(1, n_frames + 1):
        t = 2.0 * math.pi * (f - 1) / n_frames
        root.rotation_euler.z = 0.25 * math.sin(t)
        root.keyframe_insert("rotation_euler", frame=f)
else:
    def add_part(name, loc, scale, parent=None, sphere=False):
        if sphere:
            bpy.ops.mesh.primitive_uv_sphere_add(segments=18, ring_count=12, radius=1.0, location=loc)
        else:
            bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=1.0, depth=2.0, location=loc)
        o = bpy.context.active_object
        o.name, o.scale = name, scale
        o.data.materials.append(mat_body)
        for poly in o.data.polygons:
            poly.use_smooth = True
        if parent:
            o.parent = parent
        return o

    pelvis = bpy.data.objects.new("Pelvis", None); pelvis.location = (0, 0, 0.94); scene.collection.objects.link(pelvis)
    add_part("Hips", (0, 0, 0), (0.16, 0.11, 0.09), pelvis, sphere=True)
    chest = bpy.data.objects.new("Chest", None); chest.location = (0, 0, 0.28); chest.parent = pelvis; scene.collection.objects.link(chest)
    add_part("Torso", (0, 0, 0.08), (0.19, 0.11, 0.22), chest)
    head = bpy.data.objects.new("Head", None); head.location = (0, 0, 0.42); head.parent = chest; scene.collection.objects.link(head)
    add_part("Skull", (0, 0, 0.09), (0.11, 0.12, 0.13), head, sphere=True)

    arms, legs = [], []
    for s, tag in ((-1, "L"), (1, "R")):
        sh = bpy.data.objects.new(f"Sh_{tag}", None); sh.location = (s * 0.24, 0, 0.26); sh.parent = chest; scene.collection.objects.link(sh)
        add_part(f"UA_{tag}", (0, 0, -0.15), (0.050, 0.050, 0.16), sh)
        el = bpy.data.objects.new(f"El_{tag}", None); el.location = (0, 0, -0.31); el.parent = sh; scene.collection.objects.link(el)
        add_part(f"FA_{tag}", (0, 0, -0.14), (0.042, 0.042, 0.15), el)
        arms.append((s, sh, el))

        hp = bpy.data.objects.new(f"Hp_{tag}", None); hp.location = (s * 0.11, 0, -0.04); hp.parent = pelvis; scene.collection.objects.link(hp)
        add_part(f"Th_{tag}", (0, 0, -0.22), (0.068, 0.068, 0.22), hp)
        kn = bpy.data.objects.new(f"Kn_{tag}", None); kn.location = (0, 0, -0.44); kn.parent = hp; scene.collection.objects.link(kn)
        add_part(f"Cf_{tag}", (0, 0, -0.22), (0.050, 0.050, 0.22), kn)
        legs.append((s, hp, kn))

    for f in range(1, n_frames + 1):
        t = 2.0 * math.pi * (f - 1) / n_frames
        d_e, b_e = drums[(f - 1) % len(drums)], bass[(f - 1) % len(bass)]
        pelvis.location = (0.14 * math.sin(2 * t), 0.04 * math.cos(2 * t), 0.94 - 0.07 * abs(math.sin(4 * t)) - 0.04 * d_e)
        pelvis.rotation_euler = (0.06 * b_e, 0.11 * math.sin(2 * t), 0.28 * math.sin(t))
        pelvis.keyframe_insert("location", frame=f); pelvis.keyframe_insert("rotation_euler", frame=f)

        chest.rotation_euler = (0.10 * math.sin(4 * t + 0.5) + 0.08 * d_e, -0.12 * math.sin(2 * t), -0.22 * math.sin(2 * t))
        chest.keyframe_insert("rotation_euler", frame=f)
        head.rotation_euler = (-0.14 * d_e + 0.08 * math.cos(4 * t), 0.08 * math.sin(2 * t), 0.15 * math.sin(t))
        head.keyframe_insert("rotation_euler", frame=f)

        for s, sh, el in arms:
            ph = 2 * t + (0.0 if s < 0 else math.pi)
            sh.rotation_euler = (0.45 * math.sin(ph) + 0.35 * d_e, s * (0.28 + 0.24 * math.cos(ph)), s * 0.15 * math.sin(t))
            el.rotation_euler = (-0.95 - 0.38 * math.sin(ph + 0.6), 0, 0)
            sh.keyframe_insert("rotation_euler", frame=f); el.keyframe_insert("rotation_euler", frame=f)
        for s, hp, kn in legs:
            ph = 2 * t + (0.0 if s < 0 else math.pi)
            hp.rotation_euler = (0.28 * math.sin(ph) - 0.12 * b_e, s * 0.07, 0)
            kn.rotation_euler = (0.35 + 0.28 * abs(math.sin(ph)), 0, 0)
            hp.keyframe_insert("rotation_euler", frame=f); kn.keyframe_insert("rotation_euler", frame=f)

cam_d = bpy.data.cameras.new("Cam"); cam = bpy.data.objects.new("Cam", cam_d)
scene.collection.objects.link(cam); scene.camera = cam
cam.location = (0.0, -3.55, 1.02); cam.rotation_euler = (math.radians(88), 0, 0)

for nm, loc, eng in (("RimL", (-1.8, 0.8, 1.8), 350), ("RimR", (1.8, 0.8, 1.6), 320), ("KeyF", (0.3, -2.2, 1.7), 260)):
    ld = bpy.data.lights.new(nm, type="POINT"); ld.energy = eng; ld.color = rim_rgb; ld.shadow_soft_size = 0.6
    lo = bpy.data.objects.new(nm, ld); lo.location = loc; scene.collection.objects.link(lo)

for f in range(1, n_frames + 1):
    em_node.inputs["Strength"].default_value = 4.5 + 3.5 * drums[(f - 1) % len(drums)]
    em_node.inputs["Strength"].keyframe_insert("default_value", frame=f)

scene.render.filepath = os.path.join(out_dir, "frame_")
bpy.ops.render.render(animation=True)
