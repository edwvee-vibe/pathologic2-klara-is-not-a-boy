# Blender pipeline: rebuilds, from your own copy of the game, the Blender scenes the mod's data comes from (Klara's
# face variant and every haircut), exports them and checks the result against data\ of the mod.
# Not part of the mod build (build.ps1 never runs it) and nothing it makes is shipped: all output is in work\.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File build-blend.ps1 [-GameDir <game>] [-Blender <blender.exe>]
#       [-Render] [-UpdateModData]
#
#   -Render         also render each scene (Cycles, several minutes per scene); without it only the .blend files
#   -UpdateModData  copy the exported data into ..\data\ (after you changed a script and want the mod to use it)
#
# Output (work\):
#   game\<character>\     meshes (OBJ), textures (PNG), manifest.json; klara_rig.npz for Klara   (extract_game.py)
#   textures\, strips\    recoloured hair textures, texture strips of the hair cards   (make_auburn.py, strips.py)
#   face\<variant>\       klara_<variant>.blend: Klara with one shape key per face edit   (klara_variant.py)
#   hair\<style>\         klara_hair_<base>.blend: the face scene plus the haircut, object KlaraHair
#                         (klara_hair_variant.py, model_hair.py)
#   export\               v11_deltas.npz and hair_<style>.npz as in ..\data\, plus hair_<style>.full.npz
#                         (with the game hair mesh still in it)
param(
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\Pathologic",
    [string]$Blender = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
    [switch]$Render,
    [switch]$UpdateModData
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$work = Join-Path $here 'work'
$env:KLARA_WORK = $work
$env:PYTHONIOENCODING = 'utf-8'
if (-not (Test-Path "$GameDir\Pathologic_Data\resources.assets")) { throw "Game not found: $GameDir" }
if (-not (Test-Path $Blender)) { throw "Blender not found: $Blender (give -Blender <path to blender.exe>, 4.2 or later)" }
$face = 'v11_v10_soft_outer_brows'
$norender = if ($Render) { @() } else { @('--no-render') }

function Invoke-Step([string]$what, [scriptblock]$cmd) {
    "== $what"
    & $cmd
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" }
}
function Invoke-Blender([string]$blend, [string]$script, [string[]]$scriptArgs) {
    # --python-exit-code: a Python error in the script fails the step. Blender prints a lot: keep our scripts' lines
    # and errors. Stderr is merged into the output, so here a native stderr line must not stop the script.
    $ErrorActionPreference = 'Continue'
    $a = @('-b') + $(if ($blend) { @($blend) } else { @() }) + @('--python-exit-code', '1', '--python', $script, '--') + $scriptArgs
    & $Blender @a 2>&1 | ForEach-Object { "$_" } |
        Where-Object { $_ -match 'Error|Traceback|SAVED|WROTE|shell transfer|pieces|cards|moved' }
}

# 1) from the game
Invoke-Step 'Export from the game' { & python "$here\extract_game.py" $GameDir "$work\game" | Select-String 'wrote' }
Invoke-Step 'Hair textures' { & python "$here\make_auburn.py" capella nata martha }
Invoke-Step 'Hair card strips' { & python "$here\strips.py" capella nata | Out-Null }

# 2) face
Invoke-Step "Face $face" { Invoke-Blender '' "$here\klara_variant.py" (@($face) + $norender) }

# 3) haircuts: name (as in ..\data\hair_<name>.npz) -> how it is made. nata_orig comes before nata_orig_wisps.
$styles = [ordered]@{
    'nata_orig'       = @{ script = 'klara_hair_variant.py'; base = 'nata'; style = '' }
    'martha'          = @{ script = 'klara_hair_variant.py'; base = 'martha'; style = '' }
    'capella'         = @{ script = 'model_hair.py'; base = 'capella'; style = '' }
    'nata_orig_wisps' = @{ script = 'model_hair.py'; base = 'nata'; style = 'orig_wisps' }
    'pixie'           = @{ script = 'model_hair.py'; base = 'nata'; style = 'pixie' }
    'pixie_wisps'     = @{ script = 'model_hair.py'; base = 'nata'; style = 'pixie_wisps' }
    'pixie_side'      = @{ script = 'model_hair.py'; base = 'nata'; style = 'pixie_side' }
}
New-Item -ItemType Directory -Force "$work\export" | Out-Null
foreach ($name in $styles.Keys) {
    $s = $styles[$name]
    $env:OUT_NAME = $name
    $env:HAIR_STYLE = $s.style
    Invoke-Step "Hair $name" { Invoke-Blender '' "$here\$($s.script)" (@($s.base) + $norender) }
}
Remove-Item Env:OUT_NAME, Env:HAIR_STYLE

# 4) export for the mod
Invoke-Step 'Export face edits' {
    Invoke-Blender "$work\face\$face\klara_$face.blend" "$here\export-deltas.py" @("$work\export\v11_deltas.npz")
}
foreach ($name in $styles.Keys) {
    $s = $styles[$name]
    $full = "$work\export\hair_$name.full.npz"
    Invoke-Step "Export hair $name" {
        Invoke-Blender "$work\hair\$name\klara_hair_$($s.base).blend" "$here\export_hair.py" @($full)
    }
    $gameBase = if ($s.script -eq 'klara_hair_variant.py' -or $s.style -eq 'orig_wisps') { $s.base } else { '-' }
    Invoke-Step "Strip game data from $name" { & python "$here\strip-game-data.py" $GameDir $full $gameBase "$work\export\hair_$name.npz" }
}

# 5) compare with the mod's data
Invoke-Step 'Compare with ..\data' { & python "$here\compare_data.py" "$work\export" "$here\..\data" }
if ($UpdateModData) {
    Copy-Item "$work\export\v11_deltas.npz" "$here\..\data\" -Force
    foreach ($name in $styles.Keys) { Copy-Item "$work\export\hair_$name.npz" "$here\..\data\" -Force }
    "Copied into ..\data\: rebuild the mod with ..\build.ps1"
}
"Done. Scenes: $work\face, $work\hair"
