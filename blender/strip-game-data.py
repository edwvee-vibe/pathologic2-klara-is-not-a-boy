# Last step of the Blender pipeline (build-blend.ps1 runs it): turns a hair mesh exported by export_hair.py into
# data/hair_<style>.npz of the mod. Vertices that come from a game hair mesh (src >= 0, the NataOriginal and Martha
# haircuts) keep only their offsets from that mesh (position and normal, in the mod's axes) and no UV:
# tools/build-hair-data.py adds the game mesh back from the player's copy of the game. Vertices modelled for Klara
# (src = -1) are kept as they are.
#   python strip-game-data.py <GameDir> <exported.npz> <base: nata|martha|-> <out.npz>
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
from game_assets import mesh, AXES

game, src_npz, base, out = sys.argv[1:5]
H = dict(np.load(src_npz))
src = H.get("src", np.full(len(H["pos"]), -1, np.int32))
keep = {k: H[k] for k in ("pos", "nrm", "uv", "tri", "w")}
m = src >= 0
if m.any():
    if base not in ("nata", "martha"):
        raise SystemExit("the mesh has game vertices: give the base (nata or martha)")
    V, N, UV = mesh(game, base)
    if np.abs(H["uv"][m] - UV[src[m]]).max() > 1e-6:
        raise SystemExit("UVs do not match the game mesh: wrong base or game build")
    keep["pos"] = H["pos"].astype(float).copy(); keep["nrm"] = H["nrm"].astype(float).copy(); keep["uv"] = H["uv"].copy()
    keep["pos"][m] -= V[src[m]] @ AXES
    keep["nrm"][m] -= N[src[m]] @ AXES
    keep["uv"][m] = 0.0
    print(f"{m.sum()} of {len(src)} vertices from the game mesh {base}: offsets up to "
          f"{np.abs(keep['pos'][m]).max():.3f} m stored, positions and UVs left out")
np.savez_compressed(out, pos=keep["pos"].astype(np.float32), nrm=keep["nrm"].astype(np.float32),
                    uv=keep["uv"].astype(np.float32), tri=keep["tri"].astype(np.int32), w=keep["w"].astype(np.float32),
                    src=src.astype(np.int32), base=np.array(base if m.any() else ""))
print("Wrote", out)
