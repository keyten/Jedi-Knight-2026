param([string]$Folder = "build/relighting/lightscene")
$ErrorActionPreference="Stop"
$schema=Get-Content -LiteralPath (Join-Path $PSScriptRoot "lightscene.schema.json") -Raw
$manifest=Get-Content -LiteralPath (Join-Path $Folder 'manifest.json') -Raw | ConvertFrom-Json -AsHashtable
$files=Get-ChildItem -LiteralPath (Join-Path $Folder 'maps') -File -Filter '*.lightscene.json'
if (!$files -or $files.Count -ne $manifest.Count) {throw 'Incomplete file set'}
foreach ($file in $files) {
    if (!(Test-Json -LiteralPath $file.FullName -Schema $schema)) {throw $file}
    $name=$file.Name.Substring(0,$file.Name.Length-'.lightscene.json'.Length)
    if ((Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ne $manifest[$name].sha256) {throw $file}
}
Write-Output "Validated $($files.Count) scenes"
