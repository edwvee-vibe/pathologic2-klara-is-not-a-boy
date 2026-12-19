# Builds src/KlaraFaceData.bin.gz from the game files and one or more data/<variant>_deltas.npz (edits made in Blender).
# usage: python build-face-data.py <GameDir> <out.bin.gz> <name>=<deltas.npz> [<name>=<deltas.npz> ...]
# The first variant is the main one.
# Needs numpy and UnityPy. Only reads the game.
#
# For each of Klara's meshes Skin, Eyes and Hair (sharedassets0.assets, shared by every Changeling prefab) the file
# lists the vertices that change: index, original position (the mod checks it against the game's mesh), new position,
# new normal and tangent. The game's own normals are kept and turned by the rotation of the surface: the area-weighted
# normal of each welded position is computed before and after the edit, and the vertex normal and tangent are turned
# by the rotation between the two. UV seams stay closed and the hand-made normals stay as they are elsewhere.
import gzip, os, struct, sys
import numpy as np
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler

game, out = sys.argv[1:3]
variants = [a.split("=", 1) for a in sys.argv[3:]]
if not variants:
    sys.exit("no variants given")
D = np.load(variants[0][1])
env = UnityPy.load(os.path.join(game, "Pathologic_Data", "sharedassets0.assets"))

want = {"Skin": int(D["Skin_count"]), "Eyes": int(D["Eyes_count"]), "Hair": int(D["Hair_count"])}
found = {}
for o in env.objects:
    if o.type.name != "Mesh":
        continue
    name = o.peek_name()
    if name in want and name not in found:
        t = o.read_typetree()
        if t["m_VertexData"]["m_VertexCount"] == want[name] and len(t["m_BindPose"]) in (95, 4, 5):
            found[name] = o
missing = set(want) - set(found)
if missing:
    sys.exit(f"Klara meshes not found in sharedassets0.assets: {sorted(missing)}")


def vertex_normals(P, tris, group):
    """Area-weighted normals summed over welded positions (group[i] = weld id of vertex i)."""
    fn = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
    acc = np.zeros((group.max() + 1, 3))
    for k in range(3):
        np.add.at(acc, group[tris[:, k]], fn)
    mag = np.linalg.norm(acc, axis=1, keepdims=True)
    return acc / np.maximum(mag, 1e-20), mag.ravel()


def rotate(a, b, v):
    """Rotate vectors v by the rotations taking unit a to unit b (row-wise, Rodrigues)."""
    axis = np.cross(a, b)
    s = np.linalg.norm(axis, axis=1, keepdims=True)
    c = np.sum(a * b, axis=1, keepdims=True)
    k = axis / np.maximum(s, 1e-20)
    return v * c + np.cross(k, v) * s + k * np.sum(k * v, axis=1, keepdims=True) * (1 - c)


blob = bytearray(b"KFD2")
blob += struct.pack("<i", len(variants))
meshes = {}
for name in ("Skin", "Eyes", "Hair"):
    h = MeshHandler(found[name].read())
    h.process()
    meshes[name] = (np.array(h.m_Vertices, float), np.array(h.m_Normals, float), np.array(h.m_Tangents, float),
                    np.concatenate([np.array(s, int).reshape(-1, 3) for s in h.get_triangles()]))
for vname, vpath in variants:
    D = np.load(vpath)
    print(f"== {vname}: {', '.join(str(k) for k in D['keys'])}")
    vb = vname.encode("utf-8")
    blob += struct.pack("<i", len(vb)) + vb + struct.pack("<i", len(meshes))
    for name in ("Skin", "Eyes", "Hair"):
        P0, N0, T0, tris = meshes[name]
        assert int(D[name + "_count"]) == len(P0), (vname, name)
        idx, d = D[name + "_idx"], D[name + "_d"].astype(float)
        P1 = P0.copy()
        P1[idx] += d
        N1, T1 = N0.copy(), T0.copy()
        _, group = np.unique(np.round(P0, 6), axis=0, return_inverse=True)
        group = group.ravel()
        g0, m0 = vertex_normals(P0, tris, group)
        g1, m1 = vertex_normals(P1, tris, group)
        a, b = g0[group], g1[group]
        # Welded points whose face normals cancel out (coincident layers, e.g. the eye and its EyeLAYER shell) have no
        # usable surface normal: leave them alone. A rigid move does not turn anything either.
        solid = np.minimum(m0, m1)[group] > 0.05 * np.median(m0)
        turned = solid & (np.sum(a * b, axis=1) < 1 - 1e-9)
        N1[turned] = rotate(a[turned], b[turned], N0[turned])
        T1[turned, :3] = rotate(a[turned], b[turned], T0[turned, :3])
        changed = np.nonzero(turned | (np.abs(P1 - P0).max(1) > 0))[0]
        ang = np.where(turned, np.degrees(np.arccos(np.clip(np.sum(a * b, axis=1), -1, 1))), 0.0)
        print(f"{name}: {len(changed)} of {len(P0)} vertices change, max move {np.linalg.norm(P1 - P0, axis=1).max() * 1000:.2f} mm, "
              f"normal turn max {ang.max():.2f} deg, 99th pct {np.percentile(ang[turned], 99) if turned.any() else 0:.2f} deg")
        if ang.max() > 25:
            for i in np.argsort(-ang)[:5]:
                print(f"   v{i} turn {ang[i]:.1f} deg at {np.round(P0[i] * 100, 2)} cm, move {np.linalg.norm(P1[i] - P0[i]) * 1000:.2f} mm")
        nb = name.encode("utf-8")
        blob += struct.pack("<i", len(nb)) + nb + struct.pack("<ii", len(P0), len(changed))
        for i in changed:
            blob += struct.pack("<i3f3f3f4f", int(i), *P0[i], *P1[i], *N1[i], *T1[i])
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
with gzip.open(out, "wb") as f:
    f.write(bytes(blob))
print("Wrote", out, len(blob), "bytes;", len(variants), "variants")
