param(
    [string]$Base = 'C:\Program Files (x86)\Steam\steamapps\common\Jedi Academy\GameData\base',
    [string]$Source = 'build/relight-probe/map-sources/base/maps/kor1_sample.map',
    [ValidateSet(128,256,512)][int]$Tile = 256,
    [int]$Samples = 128
)
$ErrorActionPreference = 'Stop'
$rootPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
Push-Location -LiteralPath $rootPath
try {
    python tools/rend2/blender_bake/setup.py
    if ($LASTEXITCODE) { throw 'Toolchain setup failed' }
    python tools/rend2/blender_bake/inventory.py --base $Base --source $Source
    if ($LASTEXITCODE) { throw 'Input inventory failed' }
    $blenderPath = Join-Path $rootPath 'build/blender-kor1/blender-4.2.3-windows-x64/blender.exe'
    & $blenderPath --background --factory-startup --python-exit-code 1 --python tools/rend2/blender_bake/build_scene.py -- --samples $Samples
    if ($LASTEXITCODE) { throw 'Scene import failed' }
    & $blenderPath --background build/blender-kor1/kor1_cycles.blend --python-exit-code 1 --python tools/rend2/blender_bake/run_cycles.py -- --stage all --samples $Samples --tile $Tile --size 1200
    if ($LASTEXITCODE) { throw 'Cycles render/bake failed' }
    & $blenderPath --background build/blender-kor1/kor1_cycles.blend --python-exit-code 1 --python tools/rend2/blender_bake/stock_preview.py
    if ($LASTEXITCODE) { throw 'Stock comparison render failed' }
    python tools/rend2/blender_bake/verify.py
    if ($LASTEXITCODE) { throw 'Output verification failed' }
    & $blenderPath --background build/blender-kor1/kor1_cycles_baked.blend --python-exit-code 1 --python tools/rend2/blender_bake/baked_preview.py
    if ($LASTEXITCODE) { throw 'Exported HDR readback failed' }
    python tools/rend2/blender_bake/comparison.py
    if ($LASTEXITCODE) { throw 'Comparison image generation failed (requires Pillow)' }
} finally {
    Pop-Location
}
