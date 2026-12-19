# Exports the hair object KlaraHair of a hair .blend (klara_hair_variant.py, model_hair.py) for the mod:
#   blender -b work/hair/<style>/klara_hair_<base>.blend --python export_hair.py -- <out.npz>
# The result still holds the positions and UVs of game hair meshes: strip-game-data.py makes data/hair_<style>.npz.
# Writes, in the game's mesh space of Klara's Skin (x negated back, triangle winding reversed accordingly):
#   pos, nrm (N,3), uv (N,2), tri (M,3), w (N,2) weights for the bones [Head_M, NeckPart1_M], src (N) the vertex index
#   in the game's hair mesh for a transferred game mesh (klara_hair_variant.py), -1 for hair modelled here.
# Vertices are split where the UV differs (one Unity vertex per position + UV). Weights come from the nearest vertex
# of Klara's skin, keeping only its Head_M and NeckPart1_M parts (like the cap): the hair follows the head and, at the
# nape, a little of the neck, but never the jaw or the face rig.
import bpy, bmesh, os, sys
import numpy as np

out = sys.argv[sys.argv.index("--") + 1]
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("KLARA_WORK", os.path.join(HERE, "work"))
R = np.load(os.path.join(WORK, "game", "klara", "klara_rig.npz"))

o = bpy.data.objects["KlaraHair"]
ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
me = ev.to_mesh()
bm = bmesh.new(); bm.from_mesh(me)
bmesh.ops.triangulate(bm, faces=bm.faces[:])
uvl = bm.loops.layers.uv.active
srcl = bm.verts.layers.int.get("src")   # vertex index in the game's hair mesh, if the hair is a transferred game mesh
key, pos, nrm, uv, tri, src = {}, [], [], [], [], []
mw = o.matrix_world
for f in bm.faces:
    t = []
    for l in f.loops:
        u = l[uvl].uv
        k = (l.vert.index, round(u.x, 6), round(u.y, 6))
        if k not in key:
            key[k] = len(pos)
            pos.append(tuple(mw @ l.vert.co))
            nrm.append(tuple((mw.to_3x3() @ l.vert.normal).normalized()))
            uv.append((u.x, u.y))
            src.append(l.vert[srcl] if srcl is not None else -1)
        t.append(key[k])
    tri.append(t)
bm.free(); ev.to_mesh_clear()
pos, nrm, uv, tri = np.array(pos), np.array(nrm), np.array(uv), np.array(tri, dtype=np.int32)

# weights from the nearest skin vertex (Blender/OBJ space, before negating x)
SV, SW, names = R["Skin_V"], R["Skin_W"], list(R["Skin_names"])
hi, ni = names.index("Head_M"), names.index("NeckPart1_M")
near = np.empty(len(pos), dtype=np.int64)
for s in range(0, len(pos), 256):
    near[s:s + 256] = np.argmin(((pos[s:s + 256, None, :] - SV[None, :, :]) ** 2).sum(2), axis=1)
w = np.c_[SW[near, hi], SW[near, ni]]
tot = w.sum(1)
w[tot < 1e-6] = (1.0, 0.0)
w /= w.sum(1, keepdims=True)

pos[:, 0] *= -1; nrm[:, 0] *= -1
tri = tri[:, ::-1].copy()
np.savez(out, pos=pos.astype(np.float32), nrm=nrm.astype(np.float32), uv=uv.astype(np.float32), tri=tri,
         w=w.astype(np.float32), src=np.array(src, dtype=np.int32))
print("WROTE", out, "vertices", len(pos), "triangles", len(tri), "neck weight max %.2f mean %.2f" % (w[:, 1].max(), w[:, 1].mean()))
