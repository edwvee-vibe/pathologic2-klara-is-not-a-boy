# Compares the data exported by build-blend.ps1 (work/export/) with the mod's data/ and prints, per file, whether it
# is the same, or what differs. Bit-exact results are not to be expected on another computer or Blender version: the
# face scene comes out a few 1e-7 m different, and the hair is built by ray casts against it, so a vertex can move by a
# fraction of a millimetre, rarely a hair card comes out a little different. Per file: "same" (within 1e-5),
# otherwise the largest difference per array.
#   python compare_data.py <work/export> <data>
import glob, os, sys
import numpy as np

new_dir, mod_dir = sys.argv[1:3]
same = True
for mod in sorted(glob.glob(os.path.join(mod_dir, "*.npz"))):
    name = os.path.basename(mod)
    new = os.path.join(new_dir, name)
    if not os.path.exists(new):
        print(f"{name}: not built")
        same = False
        continue
    A, B = np.load(mod), np.load(new)
    notes = []
    for k in sorted(set(A.files) | set(B.files)):
        if k not in A.files or k not in B.files:
            notes.append(f"{k} only in {'mod' if k in A.files else 'new'}"); continue
        a, b = A[k], B[k]
        if a.shape != b.shape:
            notes.append(f"{k} shape {a.shape} vs {b.shape}"); continue
        if a.dtype.kind in "fc":
            d = float(np.abs(a.astype(float) - b.astype(float)).max()) if a.size else 0.0
            if d > 1e-5:
                notes.append(f"{k} differs by up to {d:.6f}")
        elif not np.array_equal(a, b):
            notes.append(f"{k} differs")
    print(f"{name}: " + ("same" if not notes else "; ".join(notes)))
    same &= not notes
print("All the same as the mod's data." if same else "Differences found (see above).")
