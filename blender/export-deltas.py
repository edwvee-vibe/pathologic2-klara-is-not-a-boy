# Run inside Blender on a face variant .blend (klara_variant.py; build-blend.ps1 runs it):
#   blender -b work/face/<variant>/klara_<variant>.blend --python export-deltas.py -- <out.npz>
# Writes, for the objects Skin, Eyes and Hair, the vertex offsets of the current shape key mix from Basis,
# converted to the game's mesh space (x negated back), metres, only for vertices that move.
import bpy, sys
import numpy as np

out = sys.argv[sys.argv.index("--") + 1]
res = {}
dg = bpy.context.evaluated_depsgraph_get()
for name in ("Skin", "Eyes", "Hair"):
    o = bpy.data.objects[name]
    kb = o.data.shape_keys.key_blocks
    n = len(o.data.vertices)
    base = np.empty(n * 3); kb["Basis"].data.foreach_get("co", base)
    ev = o.evaluated_get(dg).to_mesh()
    assert len(ev.vertices) == n, name
    cur = np.empty(n * 3); ev.vertices.foreach_get("co", cur)
    o.evaluated_get(dg).to_mesh_clear()
    d = (cur - base).reshape(-1, 3)
    d[:, 0] *= -1.0
    idx = np.nonzero(np.abs(d).max(1) > 1e-7)[0]
    res[name + "_idx"] = idx.astype(np.int32)
    res[name + "_d"] = d[idx].astype(np.float32)
    res[name + "_count"] = np.int32(n)
    print(name, "moved", len(idx), "of", n, "max %.3f mm" % (np.linalg.norm(d, axis=1).max() * 1000))
res["keys"] = np.array([f"{k.name}={k.value:g}" for k in bpy.data.objects["Skin"].data.shape_keys.key_blocks[1:] if k.value])
np.savez(out, **res)
print("WROTE", out, list(res["keys"]))
