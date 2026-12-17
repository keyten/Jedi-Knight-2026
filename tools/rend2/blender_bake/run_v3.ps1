param([int]$Samples=128,[ValidateSet(128,256,512)][int]$Tile=256)
$ErrorActionPreference='Stop'
$workspacePath=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
Push-Location -LiteralPath $workspacePath
try {
    $blenderPath=Join-Path $workspacePath 'build/blender-kor1/blender-4.2.3-windows-x64/blender.exe'
    $pythonPath=Join-Path $workspacePath 'build/blender-kor1/blender-4.2.3-windows-x64/4.2/python/bin/python.exe'
    New-Item -ItemType Directory -Path build/blender-kor1/v3 -Force > $null
    & $blenderPath --background build/blender-kor1/lookdev/kor1_source_lighting.blend --python-exit-code 1 --python tools/rend2/blender_bake/refine_v3.py
    if ($LASTEXITCODE) { throw 'Material refinement failed' }
    & $blenderPath --background build/blender-kor1/v3/kor1_refined.blend --python-exit-code 1 --python tools/rend2/blender_bake/export_runtime_sources.py
    if ($LASTEXITCODE) { throw 'Source export failed' }
    & $blenderPath --background build/blender-kor1/v3/kor1_refined.blend --python-exit-code 1 --python tools/rend2/blender_bake/run_cycles.py -- --out build/blender-kor1/v3 --stage all --camera 0 --samples $Samples --tile $Tile --size 1200 --split-indirect
    if ($LASTEXITCODE) { throw 'Split diffuse bake failed' }
    & $pythonPath tools/rend2/blender_bake/package_v3.py
    if ($LASTEXITCODE) { throw 'PK3 packaging failed' }
    & $blenderPath --background --factory-startup --python-exit-code 1 --python tools/rend2/blender_bake/verify_v3.py
    if ($LASTEXITCODE) { throw 'Package verification failed' }
    & $blenderPath --background build/blender-kor1/v3/kor1_cycles_baked.blend --python-exit-code 1 --python tools/rend2/blender_bake/baked_preview.py -- --out build/blender-kor1/v3
    if ($LASTEXITCODE) { throw 'HDR readback preview failed' }
} finally { Pop-Location }
