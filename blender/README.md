# Blender pipeline

Rebuilds the Blender scenes behind the mod's data from your own copy of Pathologic 2: Klara's face with every edit
as a shape key, and each haircut as a separate object over it. Use it to look at the models in Blender, to tune them,
or to make new ones. The mod build (`..\build.ps1`) does not need it, and nothing it makes is shipped: the game's
meshes and textures it starts from, and everything built from them, stay in `work\` (git-ignored).

Needs Pathologic 2 (2.1), Blender 4.2 or later (made with 5.3), and Python 3 with numpy, UnityPy and Pillow.

```
powershell -NoProfile -ExecutionPolicy Bypass -File build-blend.ps1 [-GameDir <game folder>] [-Blender <blender.exe>] [-Render] [-UpdateModData]
```

Takes about ten minutes without `-Render`. With `-Render` every scene is also rendered (Cycles) next to its `.blend`.

## Steps

| Step | Script | Output in `work\` |
|---|---|---|
| Export Klara, Capella, Nata and Martha from the game: skinned parts as OBJ in bind pose, textures, `manifest.json`; Klara's vertices and bone weights in `klara_rig.npz` | `extract_game.py` (Python) | `game\<character>\` |
| Recolour the hair textures dark auburn (same colours as the mod) | `make_auburn.py` (Python) | `textures\` |
| Find the strand cards of the Capella and Nata hair meshes and the texture strip each uses | `strips.py` (Python) | `strips\` |
| Klara's face: the game mesh with one shape key per edit (1 = 1 mm), variant `v11_v10_soft_outer_brows` set | `klara_variant.py` + `variants.json` (Blender) | `face\<variant>\` |
| `NataOriginal`, `Martha`: the game's hair of Nata / Martha fitted to Klara's head under the cap | `klara_hair_variant.py` (Blender) | `hair\nata_orig\`, `hair\martha\` |
| `Capella`, `Pixie`, `PixieWisps`, `PixieSideFringe`, `NataOriginalWisps`: hair cards placed around the head, each showing one strand strip of the texture | `model_hair.py` (Blender) | `hair\<style>\` |
| Export the face edits and every haircut in the mod's format, strip the game's data out | `export-deltas.py`, `export_hair.py` (Blender), `strip-game-data.py` (Python) | `export\` |
| Compare `export\` with `..\data\` | `compare_data.py` | |

Each `hair\<style>\klara_hair_<base>.blend` holds the whole face scene (Klara, lights, cameras `Cam_front`, `Cam_34`,
`Cam_side`) plus the object `KlaraHair`.

## Changing things

- Face: open `work\face\v11_v10_soft_outer_brows\klara_v11_v10_soft_outer_brows.blend`, change the shape key values
  on `Skin` (`Eyes` and `Hair`, the lashes, follow `eyes_forward` by a driver), save, then
  `blender -b <that .blend> --python export-deltas.py -- ..\data\v11_deltas.npz` and run `..\build.ps1`.
  To change an edit itself, change its field in `klara_variant.py`; new variants go to `variants.json`.
- Hair: the haircuts are generated, so change the script (`model_hair.py`: presets at the top; `klara_hair_variant.py`:
  `BASES`) and run `build-blend.ps1 -UpdateModData`, then `..\build.ps1`. Hand edits in a `.blend` are lost on the next
  run; to use one anyway, export it with `export_hair.py` and `strip-game-data.py` as `build-blend.ps1` does.

## Notes

- Coordinates in the scenes: the game's mesh space with x negated (UnityPy's OBJ export), metres, Z up, the face
  looking to -Y. Blender vertex *i* of `Skin`, `Eyes`, `Hair` is game vertex *i*.
- Materials are plain Principled BSDF, not the game's shaders: tones and the hair differ from the game.
- `klara_hair_variant.py` and `model_hair.py` know more characters than the four exported here (they were tried on
  Lara, Klava, Charlotte, Gavroche too); `extract_game.py` exports only what the mod's haircuts use.
