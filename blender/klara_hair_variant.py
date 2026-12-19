# One hairstyle variant for Klara (Changeling) under her cap, built from scratch on the hair of another
# Pathologic 2 character (work/game/<base>/: OBJ + textures + manifest.json from extract_game.py).
#   blender -b --python klara_hair_variant.py -- <base> [--no-render]   (build-blend.ps1 runs it for nata and martha)
# Bases and what is done with each are in BASES below. Every variant:
#   1) shell transfer: each hair vertex keeps its height above the scalp (rays from the head centre; source skin and
#      eyes come from the base's manifest) and is put on Klara's head (face v11) in the same direction;
#   2) optional per-base reshaping: length scale below the eyes, strands dropped (ponytails: pieces standing far off
#      the head), volume;
#   3) the hair hugs the head at the cap rim and flares out below it (allowed height grows by GROW per unit below the
#      rim, soft tanh squeeze), under the cap it is pressed 3 mm under the cap;
#   4) the fringe is cut as whole strands (pieces with > 15 % of their vertices in front of the forehead below the rim);
#   5) the base's own hair texture recoloured dark auburn (make_auburn.py, run before this script).
# Output: work/hair/<OUT_NAME or base>/klara_hair_<base>.blend (object KlaraHair) and renders <base>_front/34/side.png.
# The face is work/face/v11_v10_soft_outer_brows/ (klara_variant.py).
# BASES lists every character tried while making the mod; this script is run for nata and martha only (the others are not
# exported by extract_game.py).
import bpy, bmesh, os, sys, math, json
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("KLARA_WORK", os.path.join(HERE, "work"))   # build-blend.ps1 output (git-ignored)
VAR_ROOT = os.path.join(WORK, "face")
FACE = "v11_v10_soft_outer_brows"

# per base: hair parts (OBJ names), length scale below the eyes, volume scale, growth below the rim,
# drop pieces whose highest point stands more than DROP m off the skin (ponytails), fringe cut on/off
BASES = {
    "lara":      dict(hair=["Lara_Hair"], length=1.0, volume=1.0, grow=1.1, drop=None, fringe=True,
                      note="Lara (Sticky's sister): uneven chin-length bob with a side fringe"),
    "klava":     dict(hair=["Klara_Hair_Fade"], length=1.0, volume=1.0, grow=1.1, drop=None, fringe=True,
                      note="Klava (townswoman): her hair mesh is named Klara_Hair in the game files; straight bob"),
    "capella":   dict(hair=["Hair_Fade1"], length=1.0, volume=1.0, grow=1.0, drop=None, fringe=True,
                      note="Capella: smooth chin-length bob with a side part"),
    "martha":    dict(hair=["Woman_Martha_Hair_Fade"], length=0.85, volume=1.0, grow=1.3, drop=None, fringe=True,
                      note="Martha (townswoman): messy layered bob, shortened to the chin (x0.85 below the eyes)"),
    "nata":      dict(hair=["GirlA_Hair_Fade"], length=1.35, volume=1.1, grow=1.2, drop=0.045, fringe=True,
                      note="Nata (girl): ponytails dropped, the short side hair lengthened x1.35 below the eyes"),
    "charlotte": dict(hair=["Charlotte_Hair_Fade"], length=1.0, volume=1.0, grow=1.1, drop=None, fringe=True,
                      note="Charlotte (townswoman): hair made to come out from under a knitted cap"),
    "gavroche":  dict(hair=["BoyA_Hair_Fade"], length=1.15, volume=1.0, grow=1.1, drop=None, fringe=True,
                      note="Gavroche (boy): hair under a cap covering the ears, lengthened x1.15 below the eyes"),
}

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BASE = argv[0]
CFG = BASES[BASE]
NO_RENDER = "--no-render" in argv
SAMPLES = int(os.environ.get("SAMPLES", "128"))
BD = os.path.join(WORK, "game", BASE)
OUT = os.path.join(WORK, "hair", os.environ.get("OUT_NAME", BASE))
os.makedirs(OUT, exist_ok=True)
MAN = json.load(open(os.path.join(BD, "manifest.json"), encoding="utf-8"))

bpy.ops.wm.open_mainfile(filepath=os.path.join(VAR_ROOT, FACE, f"klara_{FACE}.blend"))
scn = bpy.context.scene
R = np.load(os.path.join(WORK, "game", "klara", "klara_rig.npz"))


def obj_read(path):
    """Vertices and faces of an OBJ, faces tagged with their submesh index (from 'g <name>_<k>' lines)."""
    vs, fs, gi = [], [], -1
    for l in open(path, encoding="utf-8", errors="replace"):
        if l.startswith("v "):
            vs.append(list(map(float, l.split()[1:4])))
        elif l.startswith("g ") and l.strip().rsplit("_", 1)[-1].isdigit():
            gi += 1
        elif l.startswith("f "):
            fs.append((max(gi, 0), [int(t.split("/")[0]) - 1 for t in l.split()[1:]]))
    vs = np.array(vs)
    if vs[:, 1].mean() > vs[:, 2].mean() + 0.3:   # Y-up export: turn to Z-up
        vs = np.c_[vs[:, 0], -vs[:, 2], vs[:, 1]]
    return vs, fs


# source skin and eyes, by material, from all enabled non-hair parts
skin_f, skin_v, eye_pts = [], [], []
for p in MAN["parts"]:
    if not p.get("enabled", True) or p["name"] in CFG["hair"]:
        continue
    vs, fs = obj_read(os.path.join(BD, p["name"] + ".obj"))
    base = len(skin_v) and sum(len(x) for x in skin_v)
    used = False
    for k, idx in fs:
        mn = p["mats"][min(k, len(p["mats"]) - 1)]
        ml = mn.lower()
        if MAN["materials"][mn].get("skin"):
            skin_f.append([i + base for i in idx]); used = True
        elif "eye" in ml and "layer" not in ml:
            eye_pts += [vs[i] for i in idx]
    skin_v.append(vs)
skin_v = np.vstack(skin_v)
eye_pts = np.array(eye_pts)
l_eye_z = eye_pts[:, 2].mean()
k_eye_z = R["Eyes_V"][:, 2].mean()
sk = np.unique(np.array([i for f in skin_f for i in f]))
SV = skin_v[sk]


def cranium(skin, eye_z):
    s = skin[(skin[:, 2] > eye_z) & (np.abs(skin[:, 0]) < 0.15)]
    return s.min(0), s.max(0)


s_lo, s_hi = cranium(SV, l_eye_z)
t_lo, t_hi = cranium(R["Skin_V"], k_eye_z)
CL = Vector(((s_lo[0] + s_hi[0]) / 2, (s_lo[1] + s_hi[1]) / 2 + 0.01, l_eye_z))
CK = Vector(((t_lo[0] + t_hi[0]) / 2, (t_lo[1] + t_hi[1]) / 2 + 0.01, k_eye_z))
src_bvh = BVHTree.FromPolygons([Vector(v) for v in skin_v], [f for f in skin_f if skin_v[f, 2].min() > l_eye_z - 0.35])
S = (t_hi - t_lo) / (s_hi - s_lo)
print(BASE, "source cranium", s_lo, s_hi, "eye z", l_eye_z)


def bvh_obj(name):
    o = bpy.data.objects[name]
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = ev.to_mesh()
    b = BVHTree.FromPolygons([o.matrix_world @ v.co for v in m.vertices], [tuple(p.vertices) for p in m.polygons])
    ev.to_mesh_clear()
    return b


skin_bvh, cap_bvh = bvh_obj("Skin"), bvh_obj("Cap")


def hit(bvh, c, d, maxd=0.5):
    return bvh.ray_cast(c, d, maxd)[3]


# import the hair parts as one object
objs = []
for part in CFG["hair"]:
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(filepath=os.path.join(BD, part + ".obj"), up_axis="Z", forward_axis="Y")
    objs.append(list(set(bpy.data.objects) - before)[0])
bpy.ops.object.select_all(action="DESELECT")
for o in objs:
    o.select_set(True)
bpy.context.view_layer.objects.active = objs[0]
if len(objs) > 1:
    bpy.ops.object.join()
hair = objs[0]
hair.name = "KlaraHair"
me = hair.data
n = len(me.vertices)
# "src": the vertex index in the game's hair mesh (the OBJ keeps the game's vertex order; one hair part only). It goes
# through to export_hair.py, so the mod can store offsets from the game mesh instead of the mesh itself.
if len(objs) == 1:
    _src = me.attributes.new("src", "INT", "POINT")
    _src.data.foreach_set("value", list(range(n)))
P0 = np.empty(n * 3); me.vertices.foreach_get("co", P0); P0 = P0.reshape(-1, 3)
if P0[:, 1].mean() > P0[:, 2].mean() + 0.3:
    P0 = np.c_[P0[:, 0], -P0[:, 2], P0[:, 1]]

# pieces (connected parts of the mesh)
bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table()
island = np.full(n, -1); ni = 0
for v0 in bm.verts:
    if island[v0.index] >= 0:
        continue
    stack = [v0]; island[v0.index] = ni
    while stack:
        v = stack.pop()
        for e in v.link_edges:
            w = e.other_vert(v)
            if island[w.index] < 0:
                island[w.index] = ni; stack.append(w)
    ni += 1
bm.free()

# ---- 1) shell transfer ----
D = np.zeros((n, 3)); H = np.zeros(n); RK = np.zeros(n); RC = np.full(n, np.nan)
miss = 0
for i in range(n):
    p = Vector(P0[i]); d = p - CL; r = d.length; d.normalize()
    rl, rk = hit(src_bvh, CL, d), hit(skin_bvh, CK, d)
    if rl is None or rk is None:
        miss += 1
        q = Vector(np.array(CK) + (P0[i] - np.array(CL)) * S)
        d = q - CK; rk = d.length; d.normalize(); h = 0.0
    else:
        h = max(r - rl, 0.0015)
    D[i] = d; H[i] = h; RK[i] = rk
    rc = hit(cap_bvh, CK, d)
    if rc is not None:
        RC[i] = rc
print("shell transfer: rays missing a skin", miss, "of", n)

# ---- 2) per-base reshaping ----
drop = np.zeros(n, bool)
if CFG["drop"]:
    far = np.zeros(ni)
    np.maximum.at(far, island, H)
    drop = far[island] > CFG["drop"]
    print("pieces dropped (standing off more than %.0f mm): %d of %d" % (CFG["drop"] * 1000, int((far > CFG["drop"]).sum()), ni))
H = H * CFG["volume"]

# ---- 3) cap rim ----
GA = np.arange(-180, 180, 2.5)
rim_el = np.full(len(GA), np.nan); rim_room = np.full(len(GA), np.nan)
for j, a_ in enumerate(GA):
    for e_ in np.arange(-45, 70, 0.5):
        ar, er = math.radians(a_), math.radians(e_)
        d = Vector((math.sin(ar) * math.cos(er), -math.cos(ar) * math.cos(er), math.sin(er)))
        rc, rk = hit(cap_bvh, CK, d), hit(skin_bvh, CK, d)
        if rc is not None and rk is not None and -0.005 < rc - rk < 0.03:
            rim_el[j], rim_room[j] = e_, rc - rk
            break
ok = ~np.isnan(rim_el)
rim_el = np.interp(GA, GA[ok], rim_el[ok], period=360)
rim_room = np.interp(GA, GA[ok], rim_room[ok], period=360)
for _ in range(4):
    rim_el = (np.roll(rim_el, 1) + 2 * rim_el + np.roll(rim_el, -1)) / 4
    rim_room = (np.roll(rim_room, 1) + 2 * rim_room + np.roll(rim_room, -1)) / 4
az = np.degrees(np.arctan2(D[:, 0], -D[:, 1]))
el = np.degrees(np.arcsin(np.clip(D[:, 2], -1, 1)))
v_rim_el = np.interp(az, GA, rim_el, period=360)
v_room = np.maximum(np.interp(az, GA, rim_room, period=360) - 0.002, 0.002)
below = np.radians(np.maximum(v_rim_el - el, 0)) * RK
hmax = v_room + CFG["grow"] * below
under = el > v_rim_el
hmax[under] = np.minimum(v_room[under], np.where(np.isnan(RC[under]), v_room[under], RC[under] - RK[under] - 0.003))
hmax = np.maximum(hmax, 0.0008)
H2 = hmax * np.tanh(H / hmax)
P = np.array(CK) + D * (RK + H2)[:, None]
if CFG["length"] != 1.0:
    lo = P[:, 2] < k_eye_z
    P[lo, 2] = k_eye_z + (P[lo, 2] - k_eye_z) * CFG["length"]
me.vertices.foreach_set("co", P.ravel())

# ---- 4) fringe and dropped pieces ----
kill_v = drop.copy()
if CFG["fringe"]:
    fringe = (np.abs(az) < 50) & (P[:, 2] > k_eye_z - 0.005) & (el < v_rim_el)
    share = np.bincount(island, weights=fringe, minlength=ni) / np.bincount(island, minlength=ni)
    kill_v |= share[island] > 0.15
    print("fringe pieces cut", int((share > 0.15).sum()))
# pieces in front of the face at eye height: some hair meshes carry the character's own eyelashes (Nata's has her
# lower lashes), which landed under Klara's eyes as a second row of lower lashes
face = (np.abs(az) < 45) & (np.abs(P[:, 2] - k_eye_z) < 0.03)
fshare = np.bincount(island, weights=face, minlength=ni) / np.bincount(island, minlength=ni)
kill_v |= fshare[island] > 0.3
print("pieces at the eyes cut", int((fshare > 0.3).sum()))
bm = bmesh.new(); bm.from_mesh(me); bm.verts.ensure_lookup_table()
bmesh.ops.delete(bm, geom=[f for f in bm.faces if any(kill_v[v.index] for v in f.verts)], context="FACES")
bm.to_mesh(me); bm.free()
for p in me.polygons:
    p.use_smooth = True

# ---- 5) material: the base's hair texture, recoloured ----
out_tex = os.path.join(WORK, "textures", f"{BASE}_hair_MainTex_auburn.png")   # made by make_auburn.py (Blender has no PIL)
assert os.path.exists(out_tex), "run make_auburn.py first: " + out_tex
m = bpy.data.materials.new("KlaraHair")
m.use_nodes = True
nt = m.node_tree
b = nt.nodes["Principled BSDF"]
t = nt.nodes.new("ShaderNodeTexImage"); t.image = bpy.data.images.load(out_tex)
nt.links.new(t.outputs["Color"], b.inputs["Base Color"]); nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
b.inputs["Roughness"].default_value = 0.55
b.inputs["Specular IOR Level"].default_value = 0.35
hair.data.materials.clear(); hair.data.materials.append(m)

# ---- cameras and render ----
center = bpy.data.objects["Cam_front"].location + Vector((0, 0.42, 0))
cams = {"front": bpy.data.objects["Cam_front"], "34": bpy.data.objects["Cam_34"]}
cd = bpy.data.cameras.new("Cam_side"); cd.sensor_fit = "VERTICAL"; cd.angle_y = math.radians(42)
cam = bpy.data.objects.new("Cam_side", cd); scn.collection.objects.link(cam)
a_ = math.radians(-85)
cam.location = center + Vector((math.sin(a_) * 0.42, -math.cos(a_) * 0.42, 0.0))
cam.rotation_euler = (center + Vector((0, 0, 0.004)) - cam.location).to_track_quat("-Z", "Y").to_euler()
cams["side"] = cam
scn.cycles.samples = SAMPLES
blend = os.path.join(OUT, f"klara_hair_{BASE}.blend")
bpy.ops.wm.save_as_mainfile(filepath=blend)
bpy.ops.file.make_paths_relative()
bpy.ops.wm.save_mainfile()
print("SAVED", blend)
if not NO_RENDER:
    for vn, c in cams.items():
        scn.camera = c
        scn.render.filepath = os.path.join(OUT, f"{BASE}_{vn}.png")
        bpy.ops.render.render(write_still=True)
        print("WROTE", scn.render.filepath)
    scn.camera = cams["34"]
    bpy.ops.wm.save_mainfile()
