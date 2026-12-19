# Pathologic 2 Klara Is Not a Boy

A BepInEx 5 plugin for Pathologic 2 (2.1, Unity 2022.3) for Klara (the Changeling).

In the original game Klara's face reads as too androgynous, and with no hair under her cap she looks as if she were
going through cancer treatment. The mod tones down the masculine features of her face a little and gives her a choice
of haircuts coming out from under the cap: some are ported from other Pathologic 2 characters, some were modelled by
Claude (Anthropic's AI).

The author does not mean to offend anyone and passes no judgement on any real person. This is only his view of the
character, guided mostly by the original Pathologic (2005).

Press **8** in game to cycle: edited face with each haircut in turn, edited face without hair, the original face.

## Face

She stays the same girl; only the features that read as masculine are toned down (variant **v11**, the default):

- brow ridge and lower forehead 3 mm flatter (2 mm at the outer ends of the brows), 0.5 mm more between the brows,
  starting gently at the nose root so the forehead meets the nose without a crease, and fading out slowly under the
  cap so the forehead keeps sloping back;
- brows 1.5 mm higher in the middle and at the tail, a little arched;
- eyes, lids and lashes 1.5 mm forward, the area under the eyes 0.7 mm forward;
- jaw 1.5 mm narrower at each side.

## Hair

Seven haircuts (setting `HairStyle`), all recoloured dark auburn:

- `Capella`: a chin-length bob modelled for Klara in Blender after screenshots of Pathologic (2005): new hair cards
  around her head, starting under the cap, with the hair texture of Capella (a Pathologic 2 character) and the texture
  strips Capella's own hair cards use, each cut to its strand (so no neighbouring clump of the atlas hangs off a
  card);
- `Martha`: the messy layered bob of Martha (a Pathologic 2 townswoman) fitted to Klara's head and shortened to the
  chin;
- `NataOriginal`: Nata's own short hair fitted to Klara's head the same way (pigtails and Nata's own eyelashes
  removed); `NataOriginalWisps` adds wisps on the forehead;
- `Pixie`: a short cut modelled like `Capella` with the hair texture of Nata; `PixieWisps` and `PixieSideFringe` add
  wisps on the forehead or a side-swept fringe.

The hair is skinned to the head bone `Head_M` and, at the nape, a little to `NeckPart1_M`. For each of Klara's `Skin`
renderers the mod adds a sibling `SkinnedMeshRenderer` named `KlaraFaceHair` on those bones with the `Skin` mesh's
bind poses, and a copy of her eyelash material (`Pathologic/Universal Dithered`, the shader of the NPC hair) with the
hair textures. Every frame the hair follows the `Skin` renderer's visibility; it is hidden with the original face.

To avoid a hitch the first time Klara is seen, the work is done when the game starts: the chosen haircut's mesh and
textures (stored in the DLL already compressed to DXT5 with mipmaps, so loading them takes about a millisecond and
they use a quarter of the video memory of uncompressed textures) and, as soon as the game has loaded her meshes (boot
scene or main menu), the edited copies of her face. Another haircut is prepared the first time it is chosen.

## How it works

Every Changeling prefab (the NPC, the bloody-hands and messenger versions, the cutscene copies with Aglaya and with
Daniil at the water) uses the same meshes `Skin`, `Eyes` and `Hair` (eyelashes) from `sharedassets0.assets`.
They are readable, so the mod makes an edited copy of each one the first time it is needed and gives it to Klara's
renderers. Bones, weights, the face rig and the materials stay the game's: animation, lip sync and blinking work as
before. Game files are not modified.

The edit is embedded in the DLL as the changed vertices only (positions, normals, tangents). Before using it the mod
checks that the original positions in the game's mesh match; if the game's mesh ever changes, the original face is
drawn and the log says so.

Klara models are caught when the game instantiates a prefab through `UnityFactory.Instantiate` (NPC models and
blueprints, cutscenes included) and in `DynamicModelComponent.SetGameObject`. The toggle key also scans the scene for
anything that was not caught.

Note: in the game Klara's face bones rest in a slightly different pose from the mesh's bind pose (brows lower, lower
lids raised, mouth corners down). The edit is made in the bind pose; the game's pose and animation still apply on top.

## Installation

1. Install [BepInEx 5](https://github.com/BepInEx/BepInEx/releases) (x64) into the game folder.
2. Extract the release archive into the game folder (it contains `BepInEx\plugins\pathologic2-klara-is-not-a-boy\`).

## Configuration

`BepInEx\config\pathologic2.klaraisnotaboy.cfg`:

| Setting | Default | Meaning |
|---|---|---|
| `Face` | `v11` | `v11` (softened) or `Original` (the game's face, no hair). |
| `ToggleKey` | `Alpha8` | Cycles: edited face with hair, without hair, the original face; scans the scene for Klara models. |
| `HairStyle` | `Capella` | Haircut under the cap with the edited face: `Capella`, `Martha`, `NataOriginal`, `NataOriginalWisps`, `Pixie`, `PixieWisps`, `PixieSideFringe` or `None`. |
| `ShowMessages` | `true` | On-screen message when toggling. |
| `VerboseLog` | `false` | Log every renderer that gets the edited mesh. |

## Building

Needs your copy of Pathologic 2 (2.1) with BepInEx 5, the .NET SDK, and Python 3 with numpy, UnityPy, Pillow and
etcpak (`pip install numpy UnityPy Pillow etcpak`). Nothing from the game is in this repository: the build reads what
it needs from the game folder (read only).

```
powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 [-GameDir "D:\Games\Pathologic"]
powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 [-GameDir ...] [-Uninstall]
```

What the repository holds and what the build adds from the game:

- the face: `data/v11_deltas.npz` holds only the indices of the vertices that move and their offsets.
  `tools/build-face-data.py` reads Klara's meshes from the game (`sharedassets0.assets`), applies the offsets and
  writes `src/KlaraFaceData.bin.gz`. The game's normals and tangents are kept and turned by the local rotation of the
  surface, so UV seams stay closed;
- the hair: `data/hair_<style>.npz`. The modelled cuts (`Capella`, `Pixie*`, the wisps of `NataOriginalWisps`) are
  made for Klara and stored whole. `NataOriginal` and `Martha` are the game's hair meshes of Nata and Martha fitted to
  Klara's head: for them the file holds only the game vertex index of each vertex and its offset (in the mod's axes),
  no positions or UVs. `tools/build-hair-data.py` adds the game meshes back, takes the hair textures of Capella, Nata
  and Martha from the game (`tools/game_assets.py` lists where), recolours the colour texture dark auburn, compresses
  all to DXT5 with mipmaps and writes `src/KlaraHairData.bin.gz`;
- both `.bin.gz` files are embedded into the DLL, so they contain game data and are not in git.

### Blender scenes (optional)

`blender/` rebuilds, from your copy of the game, the Blender scenes the data above comes from: Klara's face with one
shape key per edit and every haircut, generated by scripts (no `.blend` files and nothing from the game are in the
repository). It is not part of the mod build and nothing it makes is shipped. Needs Blender 4.2 or later in addition.

```
powershell -NoProfile -ExecutionPolicy Bypass -File blender\build-blend.ps1 [-GameDir ...] [-Blender <blender.exe>] [-Render] [-UpdateModData]
```

The scenes end up in `blender/work/`; the script also exports them again and checks that the result equals `data/`.
See [blender/README.md](blender/README.md).

## License and game assets

The source code and the data in this repository are under the MIT license (see `LICENSE`). They contain no game
assets: the build reads what it needs from your own copy of the game.

The built DLL (and the release archive) is different: it embeds data the build takes from Pathologic 2 (the hair
textures of Capella, Nata and Martha, the hair meshes of Nata and Martha, and parts of Klara's face meshes). These are
the property of Ice-Pick Lodge and are not covered by the MIT license. The release is meant only to be used as a mod
with your own legitimately obtained copy of Pathologic 2; do not extract these assets or use them for anything else.

Pathologic 2 is developed by Ice-Pick Lodge and published by tinyBuild. This mod is a fan project, not affiliated with
or endorsed by either of them.
