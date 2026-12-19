# Game assets the hair is built from (read from the player's own copy of the game, never shipped): the hair textures
# of Capella, Nata and Martha (their strands are what the haircuts show) and the hair meshes of Nata and Martha (the
# NataOriginal and Martha haircuts are these meshes fitted to Klara: the mod ships only per-vertex offsets).
# Each asset: file in Pathologic_Data, path id in that file (Pathologic 2 build 2.1.31648) and its name; if the path id
# no longer holds an object of that name (another game build), the file is searched by name.
import os
import numpy as np
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler

# texture sets: base -> (_MainTex, _BumpMap, _SpecGlossMap)
TEXTURES = {
    "capella": (("sharedassets0.assets", 725, "Capella_Hair_DIFF"),
                ("sharedassets0.assets", 347, "Capella_Hair_NORM"),
                ("sharedassets0.assets", 191, "Capella_Hair_SPEC")),
    "nata": (("resources.assets", 1416, "GirlA_HairV1_DIFF"),
             ("resources.assets", 1162, "GirlA_Hair_NORM"),
             ("resources.assets", 2668, "GirlA_Hair_SPEC")),
    "martha": (("resources.assets", 1225, "WomanA_HairV1_DIFF"),
               ("resources.assets", 3143, "WomanA_Hair_NORM"),
               ("resources.assets", 4438, "WomanA_Hair_SPEC")),
}
# hair meshes: base -> (file, path id, name, vertex count)
MESHES = {
    "nata": ("resources.assets", 6201, "GirlA_Hair_Fade", 6008),
    "martha": ("resources.assets", 5645, "Woman_Martha_Hair_Fade", 3191),
}
# From the game mesh's axes to the mod's (Klara's Skin mesh space, as export_hair.py writes it): out = raw @ AXES
AXES = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])

_envs = {}


def _load(game, fn):
    if fn not in _envs:
        env = UnityPy.load(os.path.join(game, "Pathologic_Data", fn))
        _envs[fn] = {o.path_id: o for o in env.objects}
    return _envs[fn]


def _find(game, fn, path_id, name, type_name):
    objs = _load(game, fn)
    o = objs.get(path_id)
    if o is not None and o.type.name == type_name and o.read().m_Name == name:
        return o.read()
    hits = [x for x in objs.values() if x.type.name == type_name and x.read().m_Name == name]
    if len(hits) != 1:
        raise SystemExit(f"{type_name} {name} not found (or not unique) in {fn}: is this Pathologic 2 (2.1)?")
    return hits[0].read()


def texture(game, base, slot):
    """RGBA image (PIL) of a hair texture: slot 0 _MainTex, 1 _BumpMap, 2 _SpecGlossMap."""
    fn, pid, name = TEXTURES[base][slot]
    return _find(game, fn, pid, name, "Texture2D").image.convert("RGBA")


def mesh(game, base):
    """Vertices, normals, UVs of a hair mesh as stored in the game (float64 arrays)."""
    fn, pid, name, count = MESHES[base]
    h = MeshHandler(_find(game, fn, pid, name, "Mesh"))
    h.process()
    v = np.array(h.m_Vertices, float).reshape(-1, 3)
    if len(v) != count:
        raise SystemExit(f"mesh {name} has {len(v)} vertices, {count} expected")
    return v, np.array(h.m_Normals, float).reshape(-1, 3), np.array(h.m_UV0, float).reshape(-1, 2)


def auburn(img):
    """Dark auburn recolour of a hair texture (also used by blender/make_auburn.py for the Blender scenes):
    the strand brightness picks a colour on a ramp from near-black brown through brown to copper. Alpha is kept."""
    ramp_x = np.array([0.0, 0.55, 1.0, 1.5, 2.2])
    ramp_c = np.array([[5, 3, 3], [13, 8, 6], [25, 15, 10], [44, 25, 15], [68, 39, 24]], float)
    a = np.asarray(img).astype(float)
    alpha = a[..., 3]; lum = a[..., :3].mean(2)
    rel = np.clip(lum / max(lum[alpha > 60].mean(), 1), 0, 3)
    rel = np.clip(1.0 + (rel - 1.0) * 2.0, 0, 3)   # more contrast between strands
    rgb = np.stack([np.interp(rel, ramp_x, ramp_c[:, i]) for i in range(3)], -1)
    return np.dstack([np.clip(rgb, 0, 255), alpha]).astype(np.uint8)
