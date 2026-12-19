# Dark auburn recolour of a character's hair texture for the Blender scenes (the mod itself recolours the same way in
# tools/build-hair-data.py; both use auburn() from tools/game_assets.py).
#   python make_auburn.py <base> [<base> ...]   ->  work/textures/<base>_hair_MainTex_auburn.png
# Input: the hair part's _MainTex in work/game/<base>/ (extract_game.py).
import json, os, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("KLARA_WORK", os.path.join(HERE, "work"))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
from game_assets import auburn

HAIR = {"capella": "Hair_Fade1", "martha": "Woman_Martha_Hair_Fade", "nata": "GirlA_Hair_Fade"}
os.makedirs(os.path.join(WORK, "textures"), exist_ok=True)
for base in sys.argv[1:]:
    bd = os.path.join(WORK, "game", base)
    man = json.load(open(os.path.join(bd, "manifest.json"), encoding="utf-8"))
    hp = next(p for p in man["parts"] if p["name"] == HAIR[base])
    tex = man["materials"][hp["mats"][0]]["tex"]["_MainTex"]
    out = os.path.join(WORK, "textures", f"{base}_hair_MainTex_auburn.png")
    Image.fromarray(auburn(Image.open(os.path.join(bd, tex)).convert("RGBA")), "RGBA").save(out)
    print("wrote", out)
