param([ValidateSet(512,1024)][int]$Tile=1024,[int]$Samples=512,[int]$Seed=23,[switch]$RebuildScene)
$ErrorActionPreference='Stop'
$workspacePath=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
Push-Location -LiteralPath $workspacePath
try {
    $blenderPath=Join-Path $workspacePath 'build/blender-kor1/blender-4.2.3-windows-x64/blender.exe'
    $pythonPath=Join-Path $workspacePath 'build/blender-kor1/blender-4.2.3-windows-x64/4.2/python/bin/python.exe'
    $outPath=Join-Path $workspacePath 'build/blender-kor1/v4'
    $scenePath=Join-Path $outPath 'kor1_quality.blend'
    $basePath=Join-Path $outPath "bake_${Tile}_${Samples}_seed${Seed}"
    $roiBasePath=Join-Path $outPath "bake_${Tile}_${Samples}_seed${Seed}_roi-base"
    $roiOnPath=Join-Path $outPath "bake_${Tile}_${Samples}_seed${Seed}_roi-on"
    $causticPath=Join-Path $outPath "caustic_delta_${Tile}"
    if($RebuildScene -or !(Test-Path -LiteralPath $scenePath)) {
        & $blenderPath --background build/blender-kor1/v3/kor1_refined.blend --python-exit-code 1 --python tools/rend2/blender_bake/prepare_v4.py
        if($LASTEXITCODE){throw 'Quality scene preparation failed'}
    }
    & $blenderPath --background $scenePath --python-exit-code 1 --python tools/rend2/blender_bake/bake_v4.py -- --tile $Tile --samples $Samples --seed $Seed
    if($LASTEXITCODE){throw 'Main diffuse bake failed'}
    & $pythonPath tools/rend2/blender_bake/denoise_v4.py --input $basePath
    if($LASTEXITCODE){throw 'Main island denoising failed'}
    foreach($mode in @('roi-base','roi-on')) {
        & $blenderPath --background $scenePath --python-exit-code 1 --python tools/rend2/blender_bake/bake_v4.py -- --tile $Tile --samples $Samples --seed $Seed --caustics $mode
        if($LASTEXITCODE){throw "Local transport bake failed: $mode"}
        $roiPath=Join-Path $outPath "bake_${Tile}_${Samples}_seed${Seed}_$mode"
        & $pythonPath tools/rend2/blender_bake/denoise_v4.py --input $roiPath
        if($LASTEXITCODE){throw "Local transport denoising failed: $mode"}
    }
    & $pythonPath tools/rend2/blender_bake/caustic_delta.py --baseline $roiBasePath --refracted $roiOnPath --out $causticPath
    if($LASTEXITCODE){throw 'Caustic contribution extraction failed'}
    & $blenderPath --background $scenePath --python-exit-code 1 --python tools/rend2/blender_bake/export_runtime_sources.py -- --out $outPath
    if($LASTEXITCODE){throw 'Runtime source export failed'}
    & $pythonPath tools/rend2/blender_bake/package_v4.py --input $basePath --caustics $causticPath
    if($LASTEXITCODE){throw 'PK3 packaging failed'}
    & $blenderPath --background --factory-startup --python-exit-code 1 --python tools/rend2/blender_bake/verify_v4.py
    if($LASTEXITCODE){throw 'Package validation failed'}
    & $blenderPath --background $scenePath --python-exit-code 1 --python tools/rend2/blender_bake/baked_preview.py -- --out $outPath
    if($LASTEXITCODE){throw 'Actual HDR preview failed'}
} finally {Pop-Location}
