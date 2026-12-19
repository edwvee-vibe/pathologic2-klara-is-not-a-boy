# Builds src/KlaraHairData.bin.gz: Klara's hair variants under the cap, from data/hair_<style>.npz of this repository
# and the player's own copy of the game (read only):
#   - the mesh: vertices modelled for Klara are in the npz as they are; vertices of a game hair mesh fitted to her
#     (NataOriginal, Martha: npz "src" >= 0, "base") are the game mesh's vertex + the offset from the npz, and its UV;
#   - the textures: the hair textures of the base character from the game (game_assets.py), the colour one recoloured
#     dark auburn, compressed to DXT5 with the whole mip chain: the mod loads them with LoadRawTextureData, ~1 ms,
#     instead of decoding PNGs and building mips on the main thread (~100 ms for the 2048 px textures of Capella the
#     first time Klara was seen), and they take 4 times less video memory than RGBA32.
# usage: python build-hair-data.py <GameDir> <out.bin.gz> <name>=<hair.npz>,<texture base: capella|nata|martha> ...
# Format "KHR3": int count, then per variant: string name, int nv, int nt, nv * (pos 3f, nrm 3f, uv 2f, w 2f),
# nt * 3 ints, 3 x (int width, int height, int mip count, int length, DXT5 bytes of all mips, largest first, rows from
# the bottom as Unity keeps them). Strings: int length + UTF-8. A texture equal to the previous variant's is written
# with width 0 and nothing else (the reader reuses the previous one): the Nata-based cuts share theirs.
# Mips: 2x2 box filter; for the colour texture the colour is averaged weighted by alpha, so the black colour of the
# transparent texels does not darken the strand edges at a distance.
import gzip, os, struct, sys
import numpy as np
import etcpak
from game_assets import texture, mesh, auburn, AXES


def dxt5_chain(rgba, alpha_weighted):
    a = np.asarray(rgba, dtype=np.float32)[::-1]   # Unity rows start at the bottom
    h, w = a.shape[:2]
    if w % 4 or h % 4:
        raise SystemExit(f"texture {w}x{h} is not a multiple of 4")
    out, n = bytearray(), 0
    while True:
        lvl = np.clip(np.rint(a), 0, 255).astype(np.uint8)
        if lvl.shape[0] < 4 or lvl.shape[1] < 4:   # the last levels: padded to one 4x4 block by repeating
            lvl = np.pad(lvl, ((0, max(4 - lvl.shape[0], 0)), (0, max(4 - lvl.shape[1], 0)), (0, 0)), mode="edge")
        out += etcpak.compress_to_dxt5(np.ascontiguousarray(lvl).tobytes(), lvl.shape[1], lvl.shape[0])
        n += 1
        if a.shape[0] == 1 and a.shape[1] == 1:
            break
        hh, ww = max(a.shape[0] // 2, 1), max(a.shape[1] // 2, 1)
        b = a[:hh * 2 if a.shape[0] > 1 else 1, :ww * 2 if a.shape[1] > 1 else 1]
        b = b.reshape(hh, b.shape[0] // hh, ww, b.shape[1] // ww, 4)
        if alpha_weighted:
            al = b[..., 3:4]
            s = al.sum(axis=(1, 3))
            rgb = np.where(s > 0, (b[..., :3] * al).sum(axis=(1, 3)) / np.maximum(s, 1e-6), b[..., :3].mean(axis=(1, 3)))
            a = np.concatenate([rgb, b[..., 3].mean(axis=(1, 3))[..., None]], -1)
        else:
            a = b.mean(axis=(1, 3))
    return w, h, n, bytes(out)


game, out, specs = sys.argv[1], sys.argv[2], sys.argv[3:]
prev = None
blob = bytearray(b"KHR3") + struct.pack("<i", len(specs))
for spec in specs:
    name, files = spec.split("=", 1)
    npz, tex = files.split(",")
    H = np.load(npz)
    pos, nrm, uv, w, tri = (H[k].astype(np.float32) for k in ("pos", "nrm", "uv", "w", "tri"))
    tri = H["tri"].astype(np.int32)
    src = H["src"] if "src" in H.files else np.full(len(pos), -1, np.int32)
    m = src >= 0
    if m.any():   # a game hair mesh fitted to Klara: game vertex + offset, game UV
        V, N, UV = mesh(game, str(H["base"]))
        pos[m] = (V[src[m]] @ AXES).astype(np.float32) + pos[m]
        n_ = (N[src[m]] @ AXES).astype(np.float32) + nrm[m]
        nrm[m] = n_ / np.linalg.norm(n_, axis=1, keepdims=True)
        uv[m] = UV[src[m]]
    nb = name.encode("utf-8")
    blob += struct.pack("<i", len(nb)) + nb + struct.pack("<ii", len(pos), len(tri))
    blob += np.hstack([pos, nrm, uv, w]).astype("<f4").tobytes()
    blob += tri.astype("<i4").tobytes()
    for k in range(3):
        if tex == prev:
            blob += struct.pack("<i", 0)
            continue
        img = texture(game, tex, k)
        rgba = auburn(img) if k == 0 else np.asarray(img)
        tw, th, mips, data = dxt5_chain(rgba, alpha_weighted=(k == 0))
        blob += struct.pack("<iiii", tw, th, mips, len(data)) + data
        print(f"  {tex} {('colour', 'normal', 'gloss')[k]}: {tw}x{th}, {mips} mips, DXT5 {len(data) / 2**20:.1f} MB")
    prev = tex
    print(f"{name}: {len(pos)} vertices ({int(m.sum())} from the game mesh), {len(tri)} triangles")
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
with gzip.open(out, "wb") as f:
    f.write(bytes(blob))
print("Wrote", out, len(blob), "bytes,", len(specs), "hair variants")
