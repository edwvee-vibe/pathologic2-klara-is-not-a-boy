# Finds the strand cards in a character's hair mesh (work/game/<base>/<part>.obj) and the strip of the hair texture
# each one uses: the UV of the root end and the tip end, and the UV across the card. Writes
# work/strips/strips_<base>.json, used by model_hair.py to put the same texture strips on new, hand-placed cards.
# usage: python strips.py <base>   (build-blend.ps1 runs it for capella and nata)
import os, sys, json
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("KLARA_WORK", os.path.join(HERE, "work"))   # build-blend.ps1 output (git-ignored)
PART = {"klava": "Klara_Hair_Fade", "capella": "Hair_Fade1", "martha": "Woman_Martha_Hair_Fade",
        "nata": "GirlA_Hair_Fade", "charlotte": "Charlotte_Hair_Fade", "gavroche": "BoyA_Hair_Fade"}


def read(path):
    V, T, F = [], [], []
    for l in open(path, encoding="utf-8", errors="replace"):
        if l.startswith("v "):
            V.append(list(map(float, l.split()[1:4])))
        elif l.startswith("vt "):
            T.append(list(map(float, l.split()[1:3])))
        elif l.startswith("f "):
            F.append([tuple(int(x) - 1 for x in t.split("/")[:2]) for t in l.split()[1:]])
    V = np.array(V); T = np.array(T)
    if V[:, 1].mean() > V[:, 2].mean() + 0.3:
        V = np.c_[V[:, 0], -V[:, 2], V[:, 1]]
    return V, T, F


def strips(base):
    V, T, F = read(os.path.join(WORK, "game", base, PART[base] + ".obj"))
    # islands by shared position index
    parent = list(range(len(V)))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for f in F:
        for (a, _), (b, _) in zip(f, f[1:]):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
    groups = {}
    for f in F:
        groups.setdefault(find(f[0][0]), []).append(f)
    out = []
    for fs in groups.values():
        vi = sorted({a for f in fs for a, _ in f}); ti = sorted({b for f in fs for _, b in f})
        P = V[vi]
        c = P.mean(0); u, s, vt = np.linalg.svd(P - c, full_matrices=False)
        ax = vt[0]
        if ax[2] > 0:
            ax = -ax                      # along = downwards
        L = np.ptp((P - c) @ ax); W = np.ptp((P - c) @ vt[1])
        if L < 0.04 or L < 2.5 * W:
            continue
        # UV of every corner with its position along the card
        sv, uvs = [], []
        for f in fs:
            for a, b in f:
                sv.append((V[a] - c) @ ax); uvs.append(T[b])
        sv = np.array(sv); uvs = np.array(uvs)
        A = np.c_[sv, np.ones(len(sv))]
        coef, *_ = np.linalg.lstsq(A, uvs, rcond=None)     # uv ~ s * g + o
        g = coef[0]
        if np.linalg.norm(g) < 1e-6:
            continue
        smin, smax = sv.min(), sv.max()
        root = g * smin + coef[1]; tip = g * smax + coef[1]   # smin = top (root), smax = bottom (tip)
        along = (tip - root); n_ = np.array([-along[1], along[0]]); n_ /= np.linalg.norm(n_)
        off = (uvs - (A @ coef)) @ n_
        out.append(dict(root=root.tolist(), tip=tip.tolist(), across=(n_ * (off.max() - off.min())).tolist(),
                        across0=float(off.min()), length=float(L), width=float(W)))
    return out


def coverage(base, st):
    """Share of the strip's centre line (root to tip) where the texture is mostly opaque."""
    from PIL import Image
    # the alpha of the hair texture (the same in every recolour)
    man = json.load(open(os.path.join(WORK, "game", base, "manifest.json"), encoding="utf-8"))
    hp = next(p for p in man["parts"] if p["name"] == PART[base])
    tex = man["materials"][hp["mats"][0]]["tex"]["_MainTex"]
    im = np.asarray(Image.open(os.path.join(WORK, "game", base, tex)).convert("RGBA"))[..., 3]
    h, w = im.shape
    for s in st:
        r, t = np.array(s["root"]), np.array(s["tip"])
        a = np.array(s["across"]); n_ = a / max(np.linalg.norm(a), 1e-9)
        c = n_ * (s["across0"] + np.linalg.norm(a) / 2)
        pts = [r + (t - r) * k + c for k in np.linspace(0.05, 0.85, 24)]
        vals = [im[min(max(int((1 - p[1] % 1) * h), 0), h - 1), min(max(int(p[0] % 1 * w), 0), w - 1)] for p in pts]
        s["coverage"] = float(np.mean(np.array(vals) > 100))
        s["uvlen"] = float(np.linalg.norm(t - r))
        # where the strand ends: the first empty row across the strip past a third of its length (rows past the
        # texture edge count as empty). Below it a strip can reach into the next clump of the atlas, which then hangs
        # loose under the card's tip.
        al = np.linalg.norm(a)
        cut = 1.0
        for k in np.linspace(0.3, 1.0, 141):
            row = 0
            for x in np.linspace(0.1, 0.9, 13):
                p = r + (t - r) * k + n_ * (s["across0"] + al * x)
                if 0 <= p[0] < 1 and 0 <= p[1] < 1 and im[int((1 - p[1]) * h), int(p[0] * w)] > 60:
                    row += 1
            if row == 0:
                cut = float(k)
                break
        s["tip_cut"] = cut
        # across: keep the opaque band around the strip's middle. At its sides a strip can take in the edge of the
        # next clump of the atlas, which then hangs as a loose sliver beside the card.
        xs = np.linspace(0.0, 1.0, 41)
        cov = []
        for x in xs:
            hits = 0
            ks = np.linspace(0.05, cut * 0.9, 30)
            for k in ks:
                p = r + (t - r) * k + n_ * (s["across0"] + al * x)
                if 0 <= p[0] < 1 and 0 <= p[1] < 1 and im[int((1 - p[1]) * h), int(p[0] * w)] > 60:
                    hits += 1
            cov.append(hits / len(ks))
        cov = np.array(cov)
        c0 = int(np.argmax(cov[10:31])) + 10          # densest column in the middle half
        lo_i = c0
        while lo_i > 0 and cov[lo_i - 1] > 0.15:
            lo_i -= 1
        hi_i = c0
        while hi_i < len(xs) - 1 and cov[hi_i + 1] > 0.15:
            hi_i += 1
        s["across_lo"], s["across_hi"] = float(xs[lo_i]), float(xs[hi_i])
        # per row along the strip (101 rows, root to tip): the opaque band of the strand itself, as fractions across.
        # Low on a strip the strand narrows, and the strip's sides can take in the edge of a neighbouring clump of the
        # atlas, which showed as a loose sliver beside the card; the card's UV follows this band row by row.
        xs2 = np.linspace(0.0, 1.0, 61)
        bands = []
        for k in np.linspace(0.0, 1.0, 101):
            op = []
            for x in xs2:
                p = r + (t - r) * k + n_ * (s["across0"] + al * x)
                op.append(0 <= p[0] < 1 and 0 <= p[1] < 1 and im[int((1 - p[1]) * h), int(p[0] * w)] > 60)
            runs, i0 = [], None
            for i, o in enumerate(op + [False]):
                if o and i0 is None: i0 = i
                if not o and i0 is not None: runs.append((i0, i - 1)); i0 = None
            if runs:
                a_, b_ = max(runs, key=lambda q: (q[1] - q[0] + 1) * (1.0 - abs((xs2[q[0]] + xs2[q[1]]) / 2 - 0.5)))
                bands.append([float(xs2[max(a_ - 1, 0)]), float(xs2[min(b_ + 1, 60)])])
            else:
                bands.append(None)
        last = [0.4, 0.6]
        for i in range(101):                         # fill empty rows from the row above
            if bands[i] is None: bands[i] = list(last)
            last = bands[i]
        B = np.array(bands)
        Bs = np.array([B[max(i - 3, 0):i + 4].mean(0) for i in range(101)])   # smooth along the strip
        for i in range(101):
            c, wd = Bs[i].mean(), max(Bs[i, 1] - Bs[i, 0], 0.12)
            Bs[i] = [max(c - wd / 2, 0.0), min(c + wd / 2, 1.0)]
        s["bands"] = [[round(float(x), 4) for x in q] for q in Bs]
    return st


if __name__ == "__main__":
    for base in (sys.argv[1:] or PART):
        st = coverage(base, strips(base))
        os.makedirs(os.path.join(WORK, "strips"), exist_ok=True)
        json.dump(st, open(os.path.join(WORK, "strips", f"strips_{base}.json"), "w"), indent=0)
        Ls = np.array([s["length"] for s in st]); Ws = np.array([s["width"] for s in st])
        good = sum(1 for x in st if x["coverage"] > 0.6 and x["uvlen"] > 0.2)
        print(f"{base}: {len(st)} strand cards ({good} with a well-filled strip), length {np.median(Ls)*100:.1f} cm (max {Ls.max()*100:.1f}), width {np.median(Ws)*100:.1f} cm")
