# Step 1 of the Blender pipeline: exports from the player's own copy of the game what the Blender scripts start from.
# Nothing here is shipped: the output goes to work/game/ (git-ignored).
#   python extract_game.py <GameDir> <out dir, e.g. work/game>
# For each character prefab (resources.assets) below: every skinned part as OBJ in bind pose (UnityPy's export, the
# game's mesh space with x negated, Z up, metres), the textures of its materials as PNG (_BumpMap turned from the
# game's DXT5nm into an ordinary RGB normal map, for Blender only) and manifest.json (parts, their materials, which are
# skin). For Klara also klara_rig.npz: per part the OBJ vertices (<part>_V), bone weights (<part>_W, one column per
# bone of the renderer) and the bone names (<part>_names).
# Needs numpy, UnityPy, Pillow. Only reads the game.
import json, os, sys
import numpy as np
import UnityPy
from PIL import Image
from UnityPy.helpers.MeshHelper import MeshHandler

# out dir name -> (prefab GameObject name, a part it must have, path id in build 2.1.31648 to try first)
PREFABS = {
    "klara": ("Changeling", "Skin", 63301),                  # Klara, the Changeling
    "capella": ("Capella_Model", "Hair_Fade1", 51429),
    "nata": ("Girl_Teen_Nata_1_Simple", "GirlA_Hair_Fade", 162616),
    "martha": ("Woman_Martha_1_Simple", "Woman_Martha_Hair_Fade", 180736),
}
RIG_PARTS = ("Cap", "Eyes", "Hair", "Mouth", "Skin")         # Klara's parts written to klara_rig.npz

game, out_root = sys.argv[1], sys.argv[2]
DATA = os.path.join(game, "Pathologic_Data")
envs = {}


def load(fn):
    if fn not in envs:
        e = UnityPy.load(os.path.join(DATA, fn))
        f = [x for x in e.files.values() if hasattr(x, "externals")][0]
        envs[fn] = ({o.path_id: o for o in e.objects}, [x.path.split("/")[-1] for x in f.externals])
    return envs[fn]


def resolve(fn, pptr):
    objs, ext = load(fn)
    if pptr["m_FileID"] == 0:
        return fn, objs.get(pptr["m_PathID"])
    efn = ext[pptr["m_FileID"] - 1]
    return efn, load(efn)[0].get(pptr["m_PathID"])


def parts_of(fn, gid):
    """(GameObject name, SkinnedMeshRenderer typetree, GameObject typetree) for every skinned part under gid."""
    objs = load(fn)[0]
    res = []
    def walk(gid):
        g = objs[gid].read_typetree()
        tr = None
        for c in g["m_Component"]:
            co = objs.get(c["component"]["m_PathID"])
            if co is None:
                continue
            if co.type.name == "Transform":
                tr = co.read_typetree()
            elif co.type.name == "SkinnedMeshRenderer":
                res.append((g["m_Name"], co.read_typetree(), g))
        for ch in tr["m_Children"]:
            walk(objs[ch["m_PathID"]].read_typetree()["m_GameObject"]["m_PathID"])
    walk(gid)
    return res


def find_prefab(name, part, pid):
    fn = "resources.assets"
    objs = load(fn)[0]
    cands = [pid] + [o.path_id for o in objs.values() if o.type.name == "GameObject" and o.path_id != pid
                     and o.peek_name() == name]
    for c in cands:
        o = objs.get(c)
        if o is None or o.type.name != "GameObject" or o.peek_name() != name:
            continue
        if any(p[0] == part for p in parts_of(fn, c)):
            return fn, c
    raise SystemExit(f"prefab {name} (with part {part}) not found in {fn}: is this Pathologic 2 (2.1)?")


def export_mat(fn, mo, out, manifest):
    t = mo.read_typetree()
    name = t["m_Name"]
    if name in manifest["materials"]:
        return name
    floats = {k: v for k, v in t["m_SavedProperties"]["m_Floats"]}
    texs = {}
    for k, v in t["m_SavedProperties"]["m_TexEnvs"]:
        if v["m_Texture"]["m_PathID"] == 0 or k not in ("_MainTex", "_BumpMap", "_SpecGlossMap", "_OcclusionMap"):
            continue
        _, to = resolve(fn, v["m_Texture"])
        if to is None:
            continue
        img = to.read().image
        p = f"{name}{k}.png"
        if k == "_BumpMap":  # DXT5nm -> regular normal map
            a = np.asarray(img.convert("RGBA")).astype(np.float32) / 255
            x = a[..., 3] * 2 - 1; y = a[..., 1] * 2 - 1
            if a[..., 0].min() < 0.9:  # already an RGB normal map
                x = a[..., 0] * 2 - 1
            z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
            img = Image.fromarray(((np.stack([x, y, z], -1) * 0.5 + 0.5) * 255).astype(np.uint8))
        img.save(os.path.join(out, p))
        texs[k] = p
    manifest["materials"][name] = {"tex": texs, "mode": floats.get("_Mode", 0),
                                   "skin": "_DepthMap" in dict(t["m_SavedProperties"]["m_TexEnvs"]) or "Skin" in name}
    return name


def bone_name(fn, pptr):
    _, tr = resolve(fn, pptr)
    tt = tr.read_typetree()
    _, go = resolve(fn, tt["m_GameObject"])
    return go.peek_name()


for key, (name, part, pid) in PREFABS.items():
    fn, gid = find_prefab(name, part, pid)
    out = os.path.join(out_root, key)
    os.makedirs(out, exist_ok=True)
    manifest = {"prefab": name, "parts": [], "materials": {}}
    rig = {}
    for pname, t, g in parts_of(fn, gid):
        mfn, mo = resolve(fn, t["m_Mesh"])
        if mo is None:
            continue
        m = mo.read()
        obj = m.export()
        with open(os.path.join(out, pname + ".obj"), "w", encoding="utf-8", newline="\n") as f:
            f.write(obj)
        mats = [export_mat(*resolve(fn, mp), out, manifest) for mp in t["m_Materials"] if resolve(fn, mp)[1] is not None]
        manifest["parts"].append({"name": pname, "mesh": m.m_Name, "mats": mats,
                                  "enabled": bool(g.get("m_IsActive", 1)) and bool(t.get("m_Enabled", 1))})
        if key == "klara" and pname in RIG_PARTS:
            v = np.array([[float(a) for a in l.split()[1:4]] for l in obj.splitlines() if l.startswith("v ")])
            h = MeshHandler(m); h.process()
            names = [bone_name(fn, b) for b in t["m_Bones"]]
            W = np.zeros((len(v), len(names)))
            bws = h.m_BoneWeights or [(1.0, 0.0, 0.0, 0.0)] * len(v)   # one bone per vertex: no weights stored (Eyes)
            for i, (bi, bw) in enumerate(zip(h.m_BoneIndices, bws)):
                for b, w in zip(bi, bw):
                    if w:
                        W[i, b] += w
            used = np.nonzero(W.any(0))[0]    # only bones that weigh on this part
            rig[pname + "_V"] = v
            rig[pname + "_W"] = W[:, used]
            rig[pname + "_names"] = np.array([names[i] for i in used])
        print(key, pname, m.m_Name, mats)
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    if rig:
        miss = [p for p in RIG_PARTS if p + "_V" not in rig]
        if miss:
            raise SystemExit(f"Klara parts missing: {miss}")
        np.savez(os.path.join(out, "klara_rig.npz"), **rig)
    print("wrote", out)
