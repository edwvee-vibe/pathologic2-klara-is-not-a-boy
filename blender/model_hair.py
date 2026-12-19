# Klara's haircut under the cap, modelled from scratch: a chin-length bob like in Pathologic (2005) (after
# screenshots of that game), built from new hair cards placed around her head. Only the hair itself comes from
# another character: its texture (recoloured dark auburn, work/textures/<base>_hair_MainTex_auburn.png, make_auburn.py)
# and the texture strips its own cards use (work/strips/strips_<base>.json, found by strips.py), so each card shows
# one real strand clump of that character.
#   blender -b --python model_hair.py -- <base> [--no-render]   (build-blend.ps1 runs it; base: capella or nata)
# Output: work/hair/<OUT_NAME>/klara_hair_<base>.blend (object KlaraHair) and renders <base>_front/34/side.png.
# The face is work/face/v11_v10_soft_outer_brows/ (klara_variant.py).
#
# The haircut (same for every base, after the screenshots of Pathologic 2005):
#   - no hair in front (|azimuth| < 48 deg): the cap covers the forehead;
#   - roots 5 deg above the cap rim, all around the sides and the back, raised further until the top of the card is
#     under the cap (by the temples the rim lies on the skin); the top of each card narrows and lies on the skin;
#     front locks are laid along the skin, not square to the head axis, so they do not cut into the temple;
#   - texture strips are kept inside the texture (past its edge it repeats, and bits of root hair showed under tips);
#   - over the skull the cards follow the head, below its widest point they fall straight down (the distance from the
#     head axis never shrinks), over the ears too: the ears are covered;
#   - tips: front locks (by the cheeks) at 148.5 cm, sides at the jaw line (149.5 cm), back 150 cm (nape), with a
#     choppy spread; the last quarter curls in by up to 5 mm;
#   - four layers 2 / 5 / 8 / 11 mm off the skin (thinner near the rim so they stay under the cap), the outer ones
#     sparser and choppier. Each card is curved across (centre 2 mm out), 0.75-1.3 times the layer width, tilted
#     (+-18 deg) and twisting (+-15 deg) along its length, tapers at the tip. Texture strips that are mostly gaps
#     are not used.
import bpy, bmesh, os, sys, math, json, random
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("KLARA_WORK", os.path.join(HERE, "work"))   # build-blend.ps1 output (git-ignored)
VAR_ROOT = os.path.join(WORK, "face")
FACE = "v11_v10_soft_outer_brows"
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
BASE = argv[0]
NO_RENDER = "--no-render" in argv
SAMPLES = int(os.environ.get("SAMPLES", "128"))
SEED = int(os.environ.get("SEED", "7"))
# haircut: "" the chin-length bob (default), or a short cut from PRESETS (HAIR_STYLE=...)
STYLE = os.environ.get("HAIR_STYLE", "")
PRESETS = {   # tips: height (m) of the tips by |azimuth| 48 / 70 / 100 / 150 / 180 deg; spread: choppiness factor;
              # wisps: share of short outer wisps; curl: how far the tips turn in (m); ear_gap: |azimuth| range with no
              # cards (ears left open, hair in front of and behind them); fwd: widening of the front locks under the cap
    "":          dict(tips=[1.485, 1.490, 1.495, 1.500, 1.500], spread=1.0, wisps=0.35, curl=0.005, ear_gap=None, fwd=1.0),
    "pixie":     dict(tips=[1.570, 1.560, 1.555, 1.520, 1.510], spread=1.5, wisps=0.35, curl=0.003, ear_gap=(80, 108),
                      fwd=0.4, width=0.7, density=0.65, taper=0.75, scalp=True, note="pixie: ears open, short at the temples and the nape"),
    # (the nape / shaggy / ear-length cuts tried on 2026-12-19 were dropped)
}
# fringe: cards from under the cap onto the forehead. kind: wisps (sparse thin strands), side (swept to one side from
# a parting at +28 deg), curtain (middle parting, both halves swept toward the temples). orig: no modelled cards, the
# transferred Nata hair (work/hair/nata_orig, klara_hair_variant.py) with the fringe added.
PRESETS["pixie_wisps"] = dict(PRESETS["pixie"], fringe="wisps", note="pixie + sparse wisps onto the forehead")
PRESETS["pixie_side"] = dict(PRESETS["pixie"], fringe="side", note="pixie + a fringe swept to one side")
PRESETS["pixie_curtain"] = dict(PRESETS["pixie"], fringe="curtain", note="pixie + a middle-parted fringe toward the temples")
PRESETS["orig_wisps"] = dict(PRESETS["pixie"], fringe="wisps", orig=True, scalp=False,
                             note="the transferred Nata hair + sparse wisps onto the forehead")
for _k in ("pixie", "pixie_wisps", "pixie_side", "pixie_curtain", "orig_wisps"):
    PRESETS[_k].setdefault("min_len", 0.022)   # behind the ears the rim is low: tips above it made 7 mm stubs
    PRESETS[_k].setdefault("off_scale", 0.6)   # outer layers closer to the head: on short cards an 11 mm offset flared out
    PRESETS[_k].setdefault("ragged", 1.0)      # front locks: uneven tips, to a point (aligned tips read as a flat block)
    # smooth: the card's centre line and its across direction are smoothed along the length. On these short cards
    # the top rows switched between "under the cap" (cap - 2 mm) and "off the skin", 3-5 mm back and forth, and the
    # across direction turned 50-90 deg from row to row: by the temple, seen edge-on from the front, the lock was a
    # zigzag (game screenshot 2026-12-19).
    PRESETS[_k].setdefault("smooth", True)
    # tip_off_front: tips of the front locks (|azimuth| < 70) this far off the skin, not 6 mm (meant for the neck):
    # by the temple the lock jumped 3 mm out from the face at 3/4 of its length, and the gap showed from the front
    PRESETS[_k].setdefault("tip_off_front", 0.002)
    # segs: segments along a card. 8, not 16 (2026-12-19): 14.5k triangles instead of 25.5k for the pixie, hardly
    # different on the renders
    PRESETS[_k].setdefault("segs", 8)
PRE = dict(dict(width=1.0, density=1.0, taper=0.0), **PRESETS[STYLE])
for _kv in filter(None, os.environ.get("PRE_OVERRIDE", "").split(",")):   # debugging: e.g. scalp=0
    _k, _v = _kv.split("="); PRE[_k] = float(_v)   # width/density: card width and spacing
# factors (short cuts: narrower, more cards); taper: how much the cards narrow toward the tip on top of the strand band
OUT = os.path.join(WORK, "hair", os.environ.get("OUT_NAME", BASE + ("_" + STYLE if STYLE else "")))
os.makedirs(OUT, exist_ok=True)
rng = random.Random(SEED)

STRIPS = [x for x in json.load(open(os.path.join(WORK, "strips", f"strips_{BASE}.json")))
          if x.get("coverage", 1) > 0.6 and x.get("uvlen", 1) > 0.2]   # strips that are mostly hair, not gaps


def fit_strip(st, lo=0.015, hi=0.985):
    """Keep a strip inside the texture: past its edge the texture repeats, and the top of the next tile (dense root
    hair) showed as loose horizontal bits under the tips. Shortens the strip from the tip end and narrows it across."""
    r, t, a = np.array(st["root"]), np.array(st["tip"]), np.array(st["across"])
    t = r + (t - r) * st.get("tip_cut", 1.0)   # end at the strand's end, not in the next clump of the atlas
    al = np.linalg.norm(a); n = a / al; a0 = st["across0"]
    lo_, hi_ = st.get("across_lo", 0.0), st.get("across_hi", 1.0)   # and across, the opaque band in the middle
    a0, al = a0 + al * lo_, al * max(hi_ - lo_, 0.2)
    def inside(f, a0_, al_):
        tt = r + (t - r) * f
        c = np.array([p + n * x for p in (r, tt) for x in (a0_, a0_ + al_)])
        return bool(((c >= lo) & (c <= hi)).all())
    for _ in range(40):                       # narrow across first, keeping the strip centred
        if inside(0.0, a0, al) or al < 0.02: break
        a0 += al * 0.025; al *= 0.95
    f = 1.0
    while f > 0.3 and not inside(f, a0, al):
        f -= 0.01
    st = dict(st)
    r0, t0 = np.array(st["root"]), np.array(st["tip"]); a_o = np.array(st["across"])
    st["_k"] = float(np.linalg.norm((t - r) * f) / max(np.linalg.norm(t0 - r0), 1e-9))   # row t -> original strip k
    st["_a0o"], st["_alo"] = float(st["across0"]), float(np.linalg.norm(a_o))
    st["tip"] = list(r + (t - r) * f); st["across"] = list(n * al); st["across0"] = a0
    return st


def band_at(st, t):
    """UV range across (fractions of the fitted strip) at row t of the card: from the strand's opaque band near the
    root to its band near the tip (medians over rows, straight in between). Low on a strip the strand narrows, and the
    strip's sides can take in the edge of a neighbouring clump of the atlas, which showed as a loose sliver beside the
    card."""
    B = st.get("bands")
    if not B:
        return 0.0, 1.0
    if "_bt" not in st:
        B = np.array(B); kk = st["_k"]
        st["_bt"] = np.median(B[3:int(30 * kk) + 4], axis=0)
        st["_bb"] = np.median(B[int(55 * kk):int(92 * kk) + 1], axis=0)
    f = min(max((t - 0.2) / 0.6, 0.0), 1.0); f = f * f * (3 - 2 * f)
    lo_o, hi_o = st["_bt"] * (1 - f) + st["_bb"] * f
    al = np.linalg.norm(np.array(st["across"])); a0 = st["across0"]
    lo = (st["_a0o"] + st["_alo"] * lo_o - a0) / al
    hi = (st["_a0o"] + st["_alo"] * hi_o - a0) / al
    lo, hi = max(lo, 0.0), min(hi, 1.0)
    if hi - lo < 0.2:
        c = (lo + hi) / 2; lo, hi = max(c - 0.1, 0.0), min(c + 0.1, 1.0)
    return lo, hi


STRIPS = [fit_strip(s) for s in STRIPS]
med_w = float(np.median([s["width"] for s in STRIPS]))
WSCALE = min(max(med_w / 0.05, 0.75), 1.2)   # narrow-card hair (Gavroche, Charlotte) gets narrower, denser cards

bpy.ops.wm.open_mainfile(filepath=os.path.join(VAR_ROOT, FACE, f"klara_{FACE}.blend"))
scn = bpy.context.scene
R = np.load(os.path.join(WORK, "game", "klara", "klara_rig.npz"))


def bvh_obj(name):
    o = bpy.data.objects[name]
    ev = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = ev.to_mesh()
    b = BVHTree.FromPolygons([o.matrix_world @ v.co for v in m.vertices], [tuple(p.vertices) for p in m.polygons])
    ev.to_mesh_clear()
    return b


skin_bvh, cap_bvh = bvh_obj("Skin"), bvh_obj("Cap")
SV = R["Skin_V"]
k_eye_z = R["Eyes_V"][:, 2].mean()
cr = SV[(SV[:, 2] > k_eye_z) & (np.abs(SV[:, 0]) < 0.15)]
lo, hi = cr.min(0), cr.max(0)
CK = Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2 + 0.01, k_eye_z))


def hit(bvh, c, d, maxd=0.5):
    return bvh.ray_cast(c, d, maxd)[3]


def adir(az, el=0.0):
    a, e = math.radians(az), math.radians(el)
    return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


# cap rim: lowest direction from the head centre that still hits the cap lying on the head
GA = np.arange(-180, 180, 2.5)
rim_el = np.full(len(GA), np.nan)
for j, a_ in enumerate(GA):
    for e_ in np.arange(-45, 70, 0.5):
        d = adir(a_, e_)
        rc, rk = hit(cap_bvh, CK, d), hit(skin_bvh, CK, d)
        if rc is not None and rk is not None and -0.005 < rc - rk < 0.03:
            rim_el[j] = e_
            break
ok = ~np.isnan(rim_el)
rim_el = np.interp(GA, GA[ok], rim_el[ok], period=360)
for _ in range(4):
    rim_el = (np.roll(rim_el, 1) + 2 * rim_el + np.roll(rim_el, -1)) / 4


def rim_at(az):
    return float(np.interp(((az + 180) % 360) - 180, GA, rim_el, period=360))


def rim_z(az):
    d = adir(az, rim_at(az)); r = hit(skin_bvh, CK, d) or 0.08
    return (CK + d * r).z


def radial_h(z, az):
    """Distance from the vertical head axis to the skin and to the cap, horizontally at height z and azimuth az. The cap
    is looked for from 1 cm inside the skin outward: from the axis the ray met parts of the cap near the axis by the
    forehead rim, and cards were pulled into the head there (a zigzag where they came out again)."""
    c = Vector((CK.x, CK.y, z)); d = adir(az)
    rs = hit(skin_bvh, c, d)
    if rs is None:
        return None, hit(cap_bvh, c, d)
    hc = hit(cap_bvh, c + d * (rs - 0.01), d)
    return rs, (rs - 0.01 + hc) if hc is not None else None


def tip_z(az):
    a = abs(((az + 180) % 360) - 180)
    return float(np.interp(a, [48, 70, 100, 150, 180], PRE["tips"]))


LAYERS = [  # offset off the skin, azimuth step, card width, tip spread (m), keep probability
    (0.002, 6.0, 0.016, 0.006, 1.00),
    (0.005, 7.0, 0.018, 0.010, 1.00),
    (0.008, 9.0, 0.019, 0.016, 0.90),
    (0.011, 13.0, 0.016, 0.024, 0.70),
]
NSEG = int(os.environ.get("CARD_SEGS", PRE.get("segs", 16)))   # segments along a card (the short cuts: 8, half the triangles)
SMOOTH_PASSES = max(1, round(4 * NSEG / 16))   # the same smoothing length whatever the row count


def card_az(a0, side, t, sweep, turn):
    """Azimuth of a card's centre line at t (0 root .. 1 tip): the top of the front locks sweeps forward under the cap
    (by the temples the rim rises toward the forehead, and skin showed between it and the hair), the bottom of the
    outer front locks turns a little toward the chin."""
    f = 1.0 - min(t / 0.35, 1.0)
    return a0 - side * (sweep * f * f * (3 - 2 * f) + turn * t * t)


def build_card(a0, el_add, side, off, jit, rz, tz, front, width, st, tilt, twist, sweep=0.0, turn=0.0, fwd=0.0,
               drift=0.0, tip_off=0.006, u0=None, taper=None):
    a_r = card_az(a0, side, 0.0, sweep, turn)
    d_r = adir(a_r, rim_at(a_r) + el_add)
    rk = hit(skin_bvh, CK, d_r)
    if rk is None:
        return None
    root = CK + d_r * (rk + 0.0005)
    tz = min(tz, root.z - PRE.get("min_len", 0.0))
    if u0 is None:   # short cards take only the lower part of the strip: whole strips squeezed onto them ended blunt
        # a card takes as much of the strip as its own length (the strips are ~10 cm of hair), counted from the tip:
        # a whole strip squeezed onto a 2-3 cm card turned into a dark wavy ball (its dark roots and strands squeezed)
        u0 = min(max(1.0 - (root.z - tz) / PRE.get("uvlen", 0.10), 0.0), 0.75) if STYLE else 0.0
    if front and PRE.get("tip_off_front") is not None:
        tip_off = min(tip_off, PRE["tip_off_front"])
    pts = []
    r_prev = math.hypot(root.x - CK.x, root.y - CK.y)
    emerged = False
    for k in range(NSEG + 1):
        t = k / NSEG
        z = root.z + (tz - root.z) * t
        a_k = card_az(a0, side, t, sweep, turn) + drift * t ** 1.3
        rs, rc = radial_h(z, a_k)
        depth = rz - z
        o = (off + jit) * min(max(depth / 0.02 + 0.3, 0.3), 1.0)
        r = r_prev
        if rs is not None:
            r = max(r, rs + o)
        capped = False
        # once out from under the rim the card is not pushed back under it (a card drifting toward the temple, where
        # the rim is lower, was pushed in again and zigzagged)
        if rc is not None and z > rz - 0.004 and r > rc - 0.002 and not emerged:
            r = rc - 0.002; capped = True
        elif z < rz - 0.004:
            emerged = True
        if t > 0.75:
            curl = PRE["curl"] * ((t - 0.75) / 0.25) ** 2
            r_in = r - curl
            r = max(r_in, (rs + tip_off) if rs is not None else r_in)   # tips stay 6 mm off the neck
        # (under the cap the radius follows the cap: keeping the larger one made the card step out just below the rim)
        r_prev = r if (capped or t > 0.75) else max(r_prev, r)
        dd = adir(a_k)
        pts.append(Vector((CK.x + dd.x * r, CK.y + dd.y * r, z)))
        if os.environ.get("DEBUG_ROWS") and drift and 36 < abs(a0) < 46:
            print(f"ROW a0={a0:6.1f} t={t:.2f} z={z:.4f} a={a_k:6.1f} rs={rs if rs is None else round(rs,4)} rc={rc if rc is None else round(rc,4)} r={r:.4f} cap={capped} em={emerged}")
    # ribbon: five columns across, curved (centre 2 mm out), tilted and twisting a little along the length
    root_uv, tip_uv = np.array(st["root"]), np.array(st["tip"])
    acr = np.array(st["across"]); al = np.linalg.norm(acr); nvec = acr / max(al, 1e-9)
    s0 = st["across0"]
    if PRE.get("smooth"):
        # centre line: horizontal position smoothed along the length (heights kept), root and tip fixed
        for _ in range(SMOOTH_PASSES):
            pts = [pts[0]] + [Vector(((pts[k - 1].x + 2 * pts[k].x + pts[k + 1].x) / 4,
                                      (pts[k - 1].y + 2 * pts[k].y + pts[k + 1].y) / 4, pts[k].z))
                              for k in range(1, NSEG)] + [pts[NSEG]]
    cv, cu = [], []
    bw0 = max(band_at(st, u0)[1] - band_at(st, u0)[0], 0.2)
    acs = []
    for k, p in enumerate(pts):
        t = k / NSEG
        tang = (pts[min(k + 1, NSEG)] - pts[max(k - 1, 0)]).normalized()
        radial = Vector((p.x - CK.x, p.y - CK.y, 0)).normalized()
        # lay the card along the skin where it is close to it (at the temples the skin turns toward the face, and a
        # card set square to the head axis stuck its front edge into the temple), square to the axis further out
        # (front locks only, and only the horizontal turn: by the ears the skin normal jumps and twisted the cards)
        loc, nrm, _, dist = skin_bvh.find_nearest(p, 0.05) if front else (None, None, None, None)
        if loc is not None:
            nh = Vector((nrm.x, nrm.y, 0.0))
            if nh.length > 0.3:
                wn = min(max(1.0 - (dist - 0.004) / 0.02, 0.0), 1.0)
                radial = (radial * (1.0 - wn) + nh.normalized() * wn).normalized()
        across = tang.cross(radial).normalized()
        # no tilt at the top: a tilted narrow top stood out from under the rim as a folded wedge
        tf = min(t / 0.3, 1.0)
        across = Matrix.Rotation((tilt + twist * t) * tf, 3, tang) @ across
        acs.append((across, radial))
    if PRE.get("smooth"):
        for _ in range(SMOOTH_PASSES):   # across direction smoothed along the length too (it follows the tangent and skin normal)
            sm = [acs[0][0]]
            for k in range(1, NSEG):
                a_ = acs[k - 1][0] + acs[k][0] * 2 + acs[k + 1][0]
                sm.append(a_.normalized() if a_.length > 1e-6 else acs[k][0])
            sm.append(acs[NSEG][0])
            acs = [(sm[k], acs[k][1]) for k in range(NSEG + 1)]
    for k, p in enumerate(pts):
        t = k / NSEG
        blo, bhi = band_at(st, u0 + (1.0 - u0) * t)   # the band where this row reads the strip
        across, radial = acs[k]
        # the top of the card narrows and lies on the skin: by the temples the cap rim lies right on the skin, and a
        # full-width card top stood out over it
        top = min(t / 0.15, 1.0)
        # the card narrows with the strand's band (so the texture keeps its proportions), not less than to 30 %
        tp = (1.0 - PRE["taper"] * t ** 1.5) if taper is None else max(1.0 - taper * t, 0.06)   # fringe: to a point
        w = width * (0.35 + 0.65 * top) * max((bhi - blo) / bw0, 0.3) * tp
        # the front locks widen forward at the top, under the rim: it rises toward the forehead, and skin showed in the
        # wedge between it and a straight front edge (across points forward on the side +1, backward on the side -1)
        fw = fwd * max(1.0 - t / 0.4, 0.0) ** 1.5
        for c_ in (-0.5, -0.25, 0.0, 0.25, 0.5):
            s = c_ + 0.5
            bulge = radial * (0.002 * top * (1.0 - (2 * c_) ** 2))
            ext = fw * max(2 * c_ * side, 0.0)
            v = push_out(p + across * (w * c_ + side * ext) + bulge, 0.0005 + 0.001 * top)
            cv.append(v)
            uv = root_uv + (tip_uv - root_uv) * (u0 + (1.0 - u0) * t) + nvec * (s0 + al * (blo + (bhi - blo) * s))
            cu.append((float(uv[0]), float(uv[1])))
    return cv, cu


def push_out(v, min_off=0.0015):
    """Keep a hair vertex at least min_off off the skin along the skin normal: a card hangs from the head axis, so at
    the temples, where the skin turns toward the face, its front edge went into the skin."""
    loc, nrm, _, dist = skin_bvh.find_nearest(v, 0.05)
    if loc is None:
        return v
    h = (v - loc).dot(nrm)
    return v + nrm * (min_off - h) if h < min_off else v


def top_covered(cv, margin=1.5):
    """True if the top rows of the card (the root and the next) are under the cap: above its rim, and with the cap
    over them (a ray from the head centre through the vertex meets the cap further out; by the temples the cap lies
    right on the skin, and a card a few mm off the skin was outside it). The top 1/16 of the card's length is checked
    whatever NSEG is (with 8 segments the second row lies twice as low, and 82 instead of 10 roots were raised)."""
    f = min(NSEG / 16.0, 1.0)
    pts_ = list(cv[:5]) + [cv[c] + (cv[5 + c] - cv[c]) * f for c in range(5)]
    for v in pts_:
        d = v - CK
        az = math.degrees(math.atan2(d.x, -d.y))
        el = math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
        if el < rim_at(az) + margin:
            return False
        dn = d.normalized()
        if cap_bvh.ray_cast(v + dn * 0.0001, dn, 0.05)[0] is None:
            return False
    return True


raised = 0
SPANS = []
verts, faces, uvs = [], [], []
cards = 0
for li, (off, step, width, spread, keep) in enumerate([] if PRE.get("orig") else LAYERS):
    step *= WSCALE * PRE["density"]; width *= WSCALE * PRE["width"]; off *= PRE.get("off_scale", 1.0)
    az = (50.0 if li < 2 else 45.0) + rng.uniform(0, step)   # inner layers start further back: no inner lock ahead of the outer ones
    while az < 360.0 - (50.0 if li < 2 else 45.0):
        a0 = az + rng.uniform(-0.3, 0.3) * step
        az += step
        if rng.random() > keep:
            continue
        side = 1 if (((a0 + 180) % 360) - 180) > 0 else -1
        wf = rng.uniform(0.75, 1.3)                  # card width factor
        jit = rng.uniform(-0.001, 0.001)             # radial jitter
        rz = rim_z(a0)
        tz = tip_z(a0) + rng.uniform(-0.4, 1.0) * spread * PRE["spread"]
        if li == 3 and rng.random() < PRE["wisps"]:
            tz += rng.uniform(0.01, 0.03)          # some short wisps on the outside
        front = abs(((a0 + 180) % 360) - 180) < 70
        rag = PRE.get("ragged", 0.0)   # all around: the locks by the ears ended in blocks too
        if rag:
            tz += rng.uniform(-0.006, 0.014) * rag
        st = rng.choice(STRIPS)
        tilt = math.radians(rng.uniform(-18, 18)); twist = math.radians(rng.uniform(-15, 15))
        # the root starts 5 deg above the cap rim; if a corner of the card's top still shows under the rim (at the
        # temples the rim rises toward the forehead, so the front corner of a card hung below it), start higher
        a_abs = abs(((a0 + 180) % 360) - 180)
        sweep = 0.0   # (sweeping the top of the front locks forward folded it out from under the cap: not used)
        turn = 2.0 if (front and li >= 2 and not STYLE) else 0.0
        fwd = 0.010 * PRE["fwd"] * min(max((56.0 - a_abs) / 8.0, 0.0), 1.0)   # 1 cm at 48 deg and ahead, none from 56 deg
        if PRE.get("scalp", False):
            fwd = 0.0      # the scalp layer fills the wedge by the temple; the widened top folded out from under the rim
        if PRE["ear_gap"] and PRE["ear_gap"][0] < a_abs < PRE["ear_gap"][1]:
            continue                                   # ears left open
        for el_add in np.arange(5.0, 25.1, 1.5):
            card = build_card(a0, el_add, side, off, jit, rz, tz, front, width * wf, st, tilt, twist, sweep, turn, fwd,
                              taper=0.9 if rag else None)
            if card is None or top_covered(card[0]):
                break
        if card is None:
            continue
        cv, cu = card
        SPANS.append((len(verts), len(cv), f"main strip={STRIPS.index(st)} az={((a0+180)%360)-180:.1f} li={li} el_add={el_add:.1f} wf={wf:.2f} tz={tz:.3f}"))
        if os.environ.get("DEBUG_CARDS"):
            rr = [math.hypot(v.x - CK.x, v.y - CK.y) for v in cv[2::5]]
            print(f"CARD az={((a0+180)%360)-180:7.1f} li={li} len={(cv[2]-cv[-3]).length*100:5.2f}cm rgrow={(max(rr)-rr[0])*100:5.2f}cm z0={cv[2].z:.3f}")
        base_i = len(verts)
        verts.extend(cv); uvs.extend(cu)
        for k in range(NSEG):
            for c_ in range(4):
                i0 = base_i + k * 5 + c_
                faces.append((i0, i0 + 1, i0 + 6, i0 + 5))
        cards += 1
        if el_add > 5.0:
            raised += 1
print(f"{BASE}: {cards} cards, card width scale {WSCALE:.2f}, {raised} roots raised to hide under the cap")

# ---- fringe onto the forehead
FR = PRE.get("fringe")
fc = 0
if FR:
    FLAYERS = [(0.0015, 4.0, 0.012, 1.0), (0.0035, 5.0, 0.013, 0.85), (0.0060, 7.0, 0.011, 0.6)]
    if FR == "wisps":
        FLAYERS = [(0.0015, 4.0, 0.007, 0.7), (0.0035, 6.0, 0.006, 0.5)]
    for li, (off, step, width, keep) in enumerate(FLAYERS):
        step *= WSCALE; width *= WSCALE
        az = -47.0 + rng.uniform(0, step)
        while az < 47.0:
            a0 = az + rng.uniform(-0.3, 0.3) * step
            az += step
            if rng.random() > keep:
                continue
            a_abs = abs(a0); side = 1 if a0 > 0 else -1
            if FR == "wisps":
                L = float(np.interp(a_abs, [0, 25, 47], [0.012, 0.020, 0.030])) * rng.uniform(0.7, 1.3)
                drift = side * rng.uniform(0.0, 6.0)
            elif FR == "side":
                P = 28.0
                if a0 > P:
                    continue          # behind the parting: the side hair only (short cards there stood apart)
                else:
                    L = float(np.interp(a0, [-47, 0, P], [0.034, 0.030, 0.016])) * rng.uniform(0.85, 1.15)
                    drift = -rng.uniform(10.0, 16.0)
            else:   # curtain
                L = float(np.interp(a_abs, [0, 20, 47], [0.012, 0.025, 0.032])) * rng.uniform(0.85, 1.15)
                drift = side * rng.uniform(9.0, 14.0)
            st = rng.choice(STRIPS)
            rz = rim_z(a0)
            wf = rng.uniform(0.8, 1.25); jit = rng.uniform(-0.0005, 0.0005)
            tilt = math.radians(rng.uniform(-4, 4)); twist = 0.0
            for el_add in np.arange(4.0, 25.1, 1.5):
                card = build_card(a0, el_add, side, off, jit, rz, rz - L, True, width * wf, st, tilt, twist,
                                  drift=drift, tip_off=0.0015, u0=0.5 if FR == "wisps" else 0.3,
                                  taper=1.0 if FR == "wisps" else 0.8)
                if card is None or top_covered(card[0]):
                    break
            if card is None:
                continue
            cv, cu = card
            base_i = len(verts)
            verts.extend(cv); uvs.extend(cu)
            for k in range(NSEG):
                for c_ in range(4):
                    i0 = base_i + k * 5 + c_
                    faces.append((i0, i0 + 1, i0 + 6, i0 + 5))
            fc += 1
    print(f"{BASE}: {fc} fringe cards ({FR})")

# ---- the transferred hair as the base (orig presets): its own mesh and UVs, same texture
SRC = {}   # vertex -> vertex index in the game's hair mesh (only for the transferred hair)
if PRE.get("orig"):
    src = os.path.join(WORK, "hair", f"{BASE}_orig", f"klara_hair_{BASE}.blend")
    with bpy.data.libraries.load(src, link=False) as (df, dt):
        dt.objects = ["KlaraHair"]
    oh = dt.objects[0]
    om = oh.data; mw = oh.matrix_world
    ouv = om.uv_layers.active.data
    osrc = om.attributes.get("src")   # the game hair mesh's vertex index (klara_hair_variant.py)
    for poly in om.polygons:
        ids = []
        for li_ in poly.loop_indices:
            ids.append(len(verts))
            if osrc is not None:
                SRC[len(verts)] = osrc.data[om.loops[li_].vertex_index].value
            verts.append(mw @ om.vertices[om.loops[li_].vertex_index].co)
            uvs.append(tuple(ouv[li_].uv))
        faces.append(tuple(ids))
    print(f"{BASE}: transferred hair added, {len(om.polygons)} faces, modifiers {[x.type for x in oh.modifiers]}")
    bpy.data.objects.remove(oh)

# scalp layer: short, flat, overlapping cards right on the skin under the cap rim, from 6 deg above it to SCALP_DROP
# below, all around the sides and the back. Between the narrow card tops skin showed in wedges under the rim; now hair
# shows there. Only the dense root part of a strip is used.
SCALP_DROP = PRE.get("scalp_drop", 0.020) if PRE.get("scalp", False) else -1.0
dense = [x for x in STRIPS if x["coverage"] > 0.6] or STRIPS
sc = 0
az = 48.0
while SCALP_DROP > 0 and az <= 312.0:
    a0 = az + rng.uniform(-0.4, 0.4)
    az += 2.5
    a_abs = abs(((a0 + 180) % 360) - 180)
    drop = SCALP_DROP
    if PRE["ear_gap"] and PRE["ear_gap"][0] - 6 < a_abs < PRE["ear_gap"][1] + 6:
        drop = min(drop, 0.008)                        # over the ear: no lower than the ear top
    z0 = (CK + adir(a0, rim_at(a0) + 6.0) * (hit(skin_bvh, CK, adir(a0, rim_at(a0) + 6.0)) or 0.08)).z
    z1 = rim_z(a0) - drop * rng.uniform(0.6, 1.0)
    st = rng.choice(dense)
    root_uv, tip_uv = np.array(st["root"]), np.array(st["tip"])
    acr = np.array(st["across"]); al = np.linalg.norm(acr); nvec = acr / max(al, 1e-9)
    blo, bhi = band_at(st, 0.5)
    rows = []
    for k in range(5):
        t = k / 4
        z = z0 + (z1 - z0) * t
        rs, rc = radial_h(z, a0)
        if rs is None:
            rows = None; break
        r = rs + 0.0008
        if rc is not None:
            r = min(r, rc - 0.0008)
        dd = adir(a0); p = Vector((CK.x + dd.x * r, CK.y + dd.y * r, z))
        rows.append((p, t, math.radians(2.5) * r * 1.8))
    if not rows:
        continue
    base_i = len(verts)
    SPANS.append((base_i, 25, f"scalp az={a0:.1f}"))
    for k, (p, t, w) in enumerate(rows):
        tang = (rows[min(k + 1, 4)][0] - rows[max(k - 1, 0)][0]).normalized()
        radial = Vector((p.x - CK.x, p.y - CK.y, 0)).normalized()
        across = tang.cross(radial).normalized()
        for c_ in (-0.5, -0.25, 0.0, 0.25, 0.5):
            verts.append(push_out(p + across * (w * c_), 0.0008))
            # whole strand: ragged tips at the bottom. (A comment pasted into the middle of this line once cut it to
            # "+ nvec": the scalp cards read 1 UV unit off the texture, invisible in Blender (CLIP) but in the game
            # (Clamp) they showed the stretched dark edge texels as black blocks under the cap rim and on the neck.)
            uv = root_uv + (tip_uv - root_uv) * (0.02 + 0.9 * t) + nvec * (st["across0"] + al * (blo + (bhi - blo) * (c_ + 0.5)))
            uv = np.clip(uv, 0.015, 0.985)   # some strips start a little past the top edge of the texture
            uvs.append((float(uv[0]), float(uv[1])))
    for k in range(4):
        for c_ in range(4):
            i0 = base_i + k * 5 + c_
            faces.append((i0, i0 + 1, i0 + 6, i0 + 5))
    sc += 1
print(f"{BASE}: {sc} scalp cards")

_uv = np.array(uvs)
_out = int(((_uv < -0.001) | (_uv > 1.001)).any(1).sum())
if _out and os.environ.get("DEBUG_UV"):
    for s0_, n_, desc in SPANS:
        u_ = _uv[s0_:s0_ + n_]; b_ = ((u_ < -0.001) | (u_ > 1.001)).any(1)
        if b_.any():
            print("UV OUT", desc, int(b_.sum()), u_[b_].min(0).round(3), u_[b_].max(0).round(3))
if _out:   # past the texture's edge the game clamps to the edge texels (dark blocks); Blender shows nothing there
    raise SystemExit(f"{BASE}: {_out} hair vertices have UVs outside the texture")
me = bpy.data.meshes.new("KlaraHair")
me.from_pydata([tuple(v) for v in verts], [], faces)
uvl = me.uv_layers.new(name="UVMap")
if SRC:   # carried to export_hair.py: the mod stores offsets from the game mesh for these vertices
    _src = me.attributes.new("src", "INT", "POINT")
    _src.data.foreach_set("value", [SRC.get(i, -1) for i in range(len(verts))])
for poly in me.polygons:
    for li_ in poly.loop_indices:
        uvl.data[li_].uv = uvs[me.loops[li_].vertex_index]
    poly.use_smooth = True
hair = bpy.data.objects.new("KlaraHair", me)
scn.collection.objects.link(hair)

tex = os.path.join(WORK, "textures", f"{BASE}_hair_MainTex_auburn.png")
m = bpy.data.materials.new("KlaraHair")
m.use_nodes = True
nt = m.node_tree
b = nt.nodes["Principled BSDF"]
t_ = nt.nodes.new("ShaderNodeTexImage"); t_.image = bpy.data.images.load(tex); t_.extension = "CLIP"
nt.links.new(t_.outputs["Color"], b.inputs["Base Color"]); nt.links.new(t_.outputs["Alpha"], b.inputs["Alpha"])
b.inputs["Roughness"].default_value = 0.55
b.inputs["Specular IOR Level"].default_value = 0.35
me.materials.append(m)

center = bpy.data.objects["Cam_front"].location + Vector((0, 0.42, 0))
cams = {"front": bpy.data.objects["Cam_front"], "34": bpy.data.objects["Cam_34"]}
VIEWS = [("side", -85), ("back34", -140)] + ([("34r", 50), ("sider", 85), ("back34r", 140), ("low_l", -115), ("low_r", 115)]
                                              if os.environ.get("BOTH_SIDES") else [])
for vn, yaw in VIEWS:
    cd = bpy.data.cameras.new("Cam_" + vn); cd.sensor_fit = "VERTICAL"; cd.angle_y = math.radians(42)
    cam = bpy.data.objects.new("Cam_" + vn, cd); scn.collection.objects.link(cam)
    a_ = math.radians(yaw)
    cam.location = center + Vector((math.sin(a_) * 0.42, -math.cos(a_) * 0.42, -0.08 if vn.startswith("low") else 0.0))
    cam.rotation_euler = (center + Vector((0, 0, 0.004 - (0.03 if vn.startswith("low") else 0.0))) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cams[vn] = cam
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
