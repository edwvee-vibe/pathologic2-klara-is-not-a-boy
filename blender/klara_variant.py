# Builds one Klara (Changeling) face variant in Blender: imports the game mesh in bind pose,
# adds one shape key per edit (1 unit = 1 mm), sets the variant's values, renders front and 3/4,
# saves a .blend with relative texture paths.
#
# usage: blender -b --python klara_variant.py -- <variant_id> [--no-render]   (build-blend.ps1 runs it)
# Input: work/game/klara/ (OBJ, textures, klara_rig.npz from extract_game.py). Output: work/face/<variant_id>/.
# Variant definitions: variants.json (the mod uses v11_v10_soft_outer_brows).
import bpy, os, sys, json, math
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("KLARA_WORK", os.path.join(HERE, "work"))   # build-blend.ps1 output (git-ignored)
SRC = os.path.join(WORK, "game", "klara")
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
VID = argv[0]
NO_RENDER = "--no-render" in argv
VARIANTS = json.load(open(os.path.join(HERE, "variants.json"), encoding="utf-8"))
VAR = VARIANTS[VID]
OUT = os.path.join(WORK, "face", VID)
os.makedirs(OUT, exist_ok=True)
SAMPLES = int(os.environ.get("SAMPLES", "128"))

bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene

# ---------------- materials (plain Principled BSDF, not the game's shaders) ----------------
def img(name, color=True):
    p = os.path.join(SRC, name)
    if not os.path.exists(p):
        return None
    im = bpy.data.images.load(p)
    if not color:
        im.colorspace_settings.name = "Non-Color"
    return im

def make_mat(name, diff=None, norm=None, rough=0.5, alpha_from_diff=False, sss=0.0, spec=None, transparent=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = rough
    if diff:
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img(diff)
        nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha_from_diff:
            nt.links.new(t.outputs["Alpha"], bsdf.inputs["Alpha"])
    if norm:
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img(norm, False)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(t.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if spec:  # Unity specular/gloss: alpha = smoothness
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img(spec, False)
        inv = nt.nodes.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
        nt.links.new(t.outputs["Alpha"], inv.inputs[1])
        nt.links.new(inv.outputs[0], bsdf.inputs["Roughness"])
    if sss:
        bsdf.inputs["Subsurface Weight"].default_value = sss
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
        bsdf.inputs["Subsurface Scale"].default_value = 0.004
    if transparent:
        bsdf.inputs["Alpha"].default_value = 0.0
    return m

mats = {
    "Skin": make_mat("Skin", "Skin_MainTex.png", "Skin_BumpMap.png", sss=0.25, spec="Skin_SpecGlossMap.png"),
    "Clothes": make_mat("Clothes", "Clothes_MainTex.png", "Clothes_BumpMap.png", rough=0.8),
    "Mouth": make_mat("Mouth", "Mouth_MainTex.png", "Mouth_BumpMap.png", rough=0.3),
    "Eyes": make_mat("Eyes", "Eyes_MainTex.png", "Eyes_BumpMap.png", rough=0.15),
    "EyeLayer": make_mat("EyeLayer", transparent=True),
    "Lashes": make_mat("Lashes", "Eyelashes_MainTex.png", rough=0.6, alpha_from_diff=True),
}
parts = {"Skin": ["Skin"], "Cap": ["Clothes"], "Clothes": ["Clothes"], "Shawl": ["Clothes"],
         "Mouth": ["Mouth"], "Eyes": ["Eyes", "EyeLayer"], "Hair": ["Lashes"]}

def group_face_counts(path):
    counts = []
    for line in open(path):
        if line.startswith("g ") and "_" in line:
            counts.append(0)
        elif line.startswith("f ") and counts:
            counts[-1] += 1
    return counts

O = {}
for name, ml in parts.items():
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=os.path.join(SRC, name + ".obj"), up_axis="Z", forward_axis="Y")
    o = list(set(bpy.data.objects) - before)[0]
    o.name = name
    o.data.materials.clear()
    for mm in ml:
        o.data.materials.append(mats[mm])
    for p in o.data.polygons:
        p.use_smooth = True
    O[name] = o
c = group_face_counts(os.path.join(SRC, "Eyes.obj"))
for i, p in enumerate(O["Eyes"].data.polygons):
    p.material_index = 0 if i < c[0] else 1

# ---------------- edit fields (game mesh space: OBJ coords, metres; face looks to -Y, Z up) ----------------
R = np.load(os.path.join(SRC, "klara_rig.npz"))

def coords(o):
    a = np.empty(len(o.data.vertices) * 3)
    o.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3)

for n in ("Skin", "Eyes", "Hair"):
    d = np.abs(coords(O[n]) - R[n + "_V"]).max()
    assert d < 1e-5, (n, d)  # Blender vertex i == game vertex i

def ss(e0, e1, x):  # smoothstep, works for e0 > e1 too
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)

def band(z, lo0, lo1, hi0, hi1):  # 0 below lo0, 1 on [lo1, hi0], 0 above hi1
    return ss(lo0, lo1, z) * (1 - ss(hi0, hi1, z))

V = R["Skin_V"]; x, y, z = V[:, 0], V[:, 1], V[:, 2]; ax = np.abs(x)
W = R["Skin_W"]; wn = list(R["Skin_names"])
def w(*names): return W[:, [wn.index(n) for n in names]].sum(1)
front = ss(-0.085, -0.105, y)          # only the front of the face
MM = 0.001

fields = {}  # key -> {object: (N,3) displacement for value 1 (= 1 mm)}
# Distance from every skin vertex to the eyeballs and lashes, and the eyelid bone weights: the lids are kept still.
EL = np.vstack([R["Eyes_V"], R["Hair_V"]])
dist = np.full(len(V), np.inf)
for s0 in range(0, len(EL), 128):
    dist = np.minimum(dist, np.linalg.norm(V[:, None, :] - EL[None, s0:s0 + 128, :], axis=2).min(1))
lid = np.clip(w("l_u_eyelid_joint", "l_d_eyelid_joint", "r_u_eyelid_joint", "r_d_eyelid_joint"), 0, 1)
# Lower edge of the forehead edits. Over the eyes it starts above the upper lids (160.0 cm). Between the eyes
# (abs(x) < 2 cm, blending out by 3 cm) it starts at the deepest point of the nose root (159.3 cm) and grows slowly:
# with the short ramp the vertex row at 160.0 cm stayed put while the next row (160.65 cm) went 3 mm back, which made a
# crease and a lit triangle on the nose root (seen in game, 2026-12-18). Lid skin and skin within 2 mm of the eye are
# kept still (fading in by 6 mm) instead of relying on the height alone.
mid = 1 - ss(0.020, 0.030, ax)
lo0 = 1.600 * (1 - mid) + 1.593 * mid
keep = 1 - np.maximum(lid, 1 - ss(0.002, 0.006, dist))
def lower(zz):
    return ss(lo0, 1.608, zz) * keep
# 1) brow ridge / lower forehead pushed into the head. The push fades out upward slowly, from 161.4 cm to 169 cm, well
# under the cap (its rim at the front is at 163-165 cm and stands 4-5 mm off the skin, so the skin can move under it):
# the forehead must keep sloping back toward the cap. With the push ending at the cap rim (fades 162.4-164.5 and
# 161.2-165.5 cm) the pushed lower forehead met the unmoved top, the forehead went upright and its top stood out with a
# dent below it (seen in game, 2026-12-19).
m = lower(z) * (1 - ss(1.614, 1.690, z)) * (1 - ss(0.050, 0.068, ax)) * front
fields["ridge_back"] = {"Skin": np.c_[0 * m, m, 0 * m] * MM}
ridge_m = m
# 2) glabella (between the brows) extra push, same gentle start at the nose root
m = np.exp(-0.5 * (x / 0.009) ** 2) * lower(z) * (1 - ss(1.614, 1.628, z)) * front
fields["glabella_back"] = {"Skin": np.c_[0 * m, m, 0 * m] * MM}
# 3) brows up (moves the painted brows with the skin), flat and arched profiles
vert = band(z, 1.599, 1.606, 1.618, 1.638) * front
flat = 1 - ss(0.055, 0.070, ax)
arch = np.interp(ax, [0, 0.016, 0.037, 0.055, 0.070], [0.3, 0.55, 1.0, 0.9, 0.0])
fields["brows_up_flat"] = {"Skin": np.c_[0 * z, 0 * z, vert * flat] * MM}
fields["brows_up_arched"] = {"Skin": np.c_[0 * z, 0 * z, vert * arch] * MM}
# 4) eyes forward: eyeballs and lashes rigidly; the skin moves by its distance to them: fully within 3 mm (lids and
# eye corners must keep up with the eyeball, or it shows through them: with a falloff around the eye centre the outer
# corner moved only 0.3 mm and the eyeball poked out there, seen in game 2026-12-18), down to 0 at 12 mm.
m = np.maximum(lid, 1 - ss(0.003, 0.012, dist))
fields["eyes_forward"] = {"Skin": np.c_[0 * m, -m, 0 * m] * MM,
                          "Eyes": np.tile([0, -MM, 0], (len(R["Eyes_V"]), 1)),
                          "Hair": np.tile([0, -MM, 0], (len(R["Hair_V"]), 1))}
# 4b) part of ridge_back given back toward the outer end of the brows (0 up to 2.8 cm from the midline, full by
# 5.5 cm): with the full push the outer brows looked pressed in (seen in game 2026-12-19)
m = ridge_m * ss(0.028, 0.055, ax)
fields["ridge_outer_less"] = {"Skin": np.c_[0 * m, -m, 0 * m] * MM}
# 4c) area under the eyes forward (cheek just below the lower lids). The lid skin and skin within 3 mm of the eye stay
# with the eyes (eyes_forward), fading in by 8 mm, so the lower lid does not come off the eyeball.
m = (band(z, 1.553, 1.563, 1.578, 1.586) * ss(0.012, 0.020, ax) * (1 - ss(0.048, 0.062, ax)) * front
     * (1 - lid) * ss(0.003, 0.008, dist))
fields["under_eyes_forward"] = {"Skin": np.c_[0 * m, -m, 0 * m] * MM}
# 5) jaw narrower: lower-face sides move toward the midline
m = np.clip(w("Jaw_M"), 0, 1) * ss(0.030, 0.052, ax) * band(z, 1.462, 1.478, 1.525, 1.540) * ss(-0.0, -0.03, y)
fields["jaw_narrow"] = {"Skin": np.c_[-np.sign(x) * m, 0 * m, 0 * m] * MM}

# shape keys: Basis + one key per edit on Skin (Eyes/Hair follow eyes_forward through a driver)
for n in ("Skin", "Eyes", "Hair"):
    O[n].shape_key_add(name="Basis", from_mix=False)
for key, per_obj in fields.items():
    for n, dsp in per_obj.items():
        o = O[n]
        k = o.shape_key_add(name=key, from_mix=False)
        k.slider_max = 10.0
        k.data.foreach_set("co", (R[n + "_V"] + dsp).ravel())
        k.value = VAR["keys"].get(key, 0.0)
for n in ("Eyes", "Hair"):
    k = O[n].data.shape_keys.key_blocks["eyes_forward"]
    fc = k.driver_add("value"); dr = fc.driver; dr.type = "AVERAGE"
    v = dr.variables.new(); v.name = "v"; v.type = "SINGLE_PROP"
    v.targets[0].id_type = "KEY"; v.targets[0].id = O["Skin"].data.shape_keys
    v.targets[0].data_path = 'key_blocks["eyes_forward"].value'

# ---------------- scene: game-like light (warm low sun behind, face lit by sky + bounce) ----------------
ws = [O["Skin"].matrix_world @ v.co for v in O["Skin"].data.vertices]
top = max(v.z for v in ws)
head = [v for v in ws if v.z > top - 0.27]
center = Vector((sum(v.x for v in head) / len(head), sum(v.y for v in head) / len(head), top - 0.13))

def look_at(ob, target):
    ob.rotation_euler = (target - ob.location).to_track_quat("-Z", "Y").to_euler()

scn.world = bpy.data.worlds.new("Sky"); scn.world.use_nodes = True
bg = scn.world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.62, 0.55, 0.47, 1); bg.inputs["Strength"].default_value = 0.55
sun_d = bpy.data.lights.new("Sun", "SUN"); sun_d.energy = 7; sun_d.color = (1.0, 0.68, 0.40); sun_d.angle = math.radians(2)
sun = bpy.data.objects.new("Sun", sun_d); scn.collection.objects.link(sun)
sun.location = center + Vector((0.55, 0.75, 0.5)).normalized() * 3; look_at(sun, center)
f = bpy.data.lights.new("Bounce", "AREA"); f.energy = 18; f.size = 2.5; f.color = (1.0, 0.86, 0.72)
fo = bpy.data.objects.new("Bounce", f); scn.collection.objects.link(fo)
fo.location = center + Vector((-1.2, -0.9, -0.35)); look_at(fo, center)
# camera rays see a dark warm backdrop, everything else sees the sky colour (no wall geometry needed)
nt = scn.world.node_tree
lp = nt.nodes.new("ShaderNodeLightPath"); bd = nt.nodes.new("ShaderNodeBackground")
bd.inputs["Color"].default_value = (0.09, 0.055, 0.04, 1); bd.inputs["Strength"].default_value = 1.0
mix = nt.nodes.new("ShaderNodeMixShader")
nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs[0])
nt.links.new(bg.outputs[0], mix.inputs[1]); nt.links.new(bd.outputs[0], mix.inputs[2])
nt.links.new(mix.outputs[0], nt.nodes["World Output"].inputs["Surface"])

cams = {}
for vn, yaw in (("front", 0), ("34", -35)):
    cd = bpy.data.cameras.new("Cam_" + vn); cd.sensor_fit = "VERTICAL"; cd.angle_y = math.radians(42)
    cam = bpy.data.objects.new("Cam_" + vn, cd); scn.collection.objects.link(cam)
    a = math.radians(yaw)
    cam.location = center + Vector((math.sin(a) * 0.42, -math.cos(a) * 0.42, 0.0))
    look_at(cam, center + Vector((0, 0, 0.004)))
    cams[vn] = cam
# close-up of the nose root and the inner eye corner from her left, nose to the left of the frame (like the in-game
# screenshot of the crease)
cd = bpy.data.cameras.new("Cam_nose"); cd.sensor_fit = "VERTICAL"; cd.angle_y = math.radians(24)
cam = bpy.data.objects.new("Cam_nose", cd); scn.collection.objects.link(cam)
nasion = Vector((0.012, -0.135, 1.597))
a = math.radians(70)
cam.location = nasion + Vector((math.sin(a) * 0.22, -math.cos(a) * 0.22, 0.012))
look_at(cam, nasion)
cams["nose"] = cam
scn.camera = cams["34"]

scn.render.engine = "CYCLES"; scn.cycles.samples = SAMPLES; scn.cycles.use_denoising = True
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"; prefs.get_devices()
    for d in prefs.devices: d.use = True
    scn.cycles.device = "GPU"
except Exception as e:
    print("GPU fail", e)
scn.render.resolution_x = 1400; scn.render.resolution_y = 1600
scn.view_settings.view_transform = "AgX"; scn.view_settings.look = "AgX - Medium High Contrast"

blend = os.path.join(OUT, f"klara_{VID}.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_mainfile()
print("SAVED", blend)
if not NO_RENDER:
    for vn, cam in cams.items():
        scn.camera = cam
        scn.render.filepath = os.path.join(OUT, f"{VID}_{vn}.png")
        bpy.ops.render.render(write_still=True)
        print("WROTE", scn.render.filepath)
    scn.camera = cams["34"]
    bpy.ops.wm.save_mainfile()
