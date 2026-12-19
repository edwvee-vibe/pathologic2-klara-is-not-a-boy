# Build the mod: dotnet build -c Release -> dist\Pathologic2KlaraIsNotABoy.dll
# and a release archive dist\Pathologic2KlaraIsNotABoy-<version>.zip that is extracted into the game folder
# (it contains BepInEx\plugins\pathologic2-klara-is-not-a-boy\...).
# Example: powershell -NoProfile -ExecutionPolicy Bypass -File build.ps1 [-GameDir "D:\Games\Pathologic"]
param(
    [string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\Pathologic"
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$dist = Join-Path $root 'dist'
$name = 'Pathologic2KlaraIsNotABoy'

if (-not (Test-Path "$GameDir\Pathologic_Data\Managed\Assembly-CSharp.dll")) { throw "Game not found: $GameDir" }
if (-not (Test-Path "$GameDir\BepInEx\core\BepInEx.dll")) { throw "BepInEx not found in the game folder: $GameDir\BepInEx\core" }

# Edited vertices of Klara's meshes (game mesh + data\<variant>_deltas.npz), embedded into the DLL. The first one is the
# main variant.
& python "$root\tools\build-face-data.py" $GameDir "$root\src\KlaraFaceData.bin.gz" "v11=$root\data\v11_deltas.npz"
if ($LASTEXITCODE -ne 0) { throw "build-face-data.py failed (needs Python with numpy and UnityPy)" }

# Klara's haircuts under the cap, embedded in the DLL: the meshes (data\hair_<style>.npz: modelled for Klara, or for
# NataOriginal / Martha offsets from the game's hair meshes of Nata and Martha) and the hair textures of the character
# whose strands they show, both completed from this copy of the game by tools\build-hair-data.py. After the comma: the
# character whose hair textures the style uses. Textures equal to the previous style's are stored once.
$hair = @(
    "Capella=$root\data\hair_capella.npz,capella",
    "Martha=$root\data\hair_martha.npz,martha",
    "NataOriginal=$root\data\hair_nata_orig.npz,nata",
    "NataOriginalWisps=$root\data\hair_nata_orig_wisps.npz,nata",
    "Pixie=$root\data\hair_pixie.npz,nata",
    "PixieWisps=$root\data\hair_pixie_wisps.npz,nata",
    "PixieSideFringe=$root\data\hair_pixie_side.npz,nata"
)
& python "$root\tools\build-hair-data.py" $GameDir "$root\src\KlaraHairData.bin.gz" @hair
if ($LASTEXITCODE -ne 0) { throw "build-hair-data.py failed (needs Python with numpy, UnityPy, Pillow and etcpak)" }

& dotnet build "$root\$name.csproj" -c Release -nologo "-p:GameDir=$GameDir" "-p:OutDir=$root\bin\Release\"
if ($LASTEXITCODE -ne 0) { throw "Build failed (exit code $LASTEXITCODE)" }

New-Item -ItemType Directory -Force $dist | Out-Null
Copy-Item "$root\bin\Release\$name.dll" $dist -Force
$f = Get-Item "$dist\$name.dll"
"Done: $($f.FullName) ($($f.Length) bytes)"

# Release archive
$version = $f.VersionInfo.ProductVersion -replace '\+.*$', ''
$zip = Join-Path $dist "$name-$version.zip"
if (Test-Path $zip) { Remove-Item $zip -Force -Confirm:$false }
# ZipArchive instead of Compress-Archive: PS 5.1 writes entry names with backslashes, which some unpackers mishandle.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$prefix = 'BepInEx/plugins/pathologic2-klara-is-not-a-boy/'
$archive = [IO.Compression.ZipFile]::Open($zip, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($file in @($f.FullName, "$root\README.md", "$root\LICENSE")) {
        $entry = $prefix + [IO.Path]::GetFileName($file)
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $file, $entry) | Out-Null
    }
} finally {
    $archive.Dispose()
}
"Release archive: $zip"
