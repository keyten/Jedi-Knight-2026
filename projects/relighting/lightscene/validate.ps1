param([string]$Folder = "build/relighting/lightscene")
$ErrorActionPreference="Stop"
$schema=Get-Content -LiteralPath (Join-Path $PSScriptRoot "lightscene.schema.json") -Raw
$manifest=Get-Content -LiteralPath (Join-Path $Folder 'manifest.json') -Raw | ConvertFrom-Json -AsHashtable
$files=Get-ChildItem -LiteralPath (Join-Path $Folder 'maps') -File -Filter '*.lightscene.json'
if (!$files -or $files.Count -ne $manifest.Count) {throw 'Incomplete file set'}
# Test-Json alone may validate only the last occurrence of a property.
$options = [System.Text.Json.JsonDocumentOptions]::new()
if ($options.PSObject.Properties['AllowDuplicateProperties']) {
    $options.AllowDuplicateProperties = $false
}
foreach ($file in $files) {
    $document = [System.Text.Json.JsonDocument]::Parse([string](Get-Content -LiteralPath $file.FullName -Raw), $options)
    try {
        if (!$options.PSObject.Properties['AllowDuplicateProperties']) {
            foreach ($source in $document.RootElement.GetProperty('sources').EnumerateArray()) {
                $names = [System.Collections.Generic.HashSet[string]]::new()
                foreach ($field in $source.EnumerateObject()) {
                    if (!$names.Add($field.Name)) {throw "Duplicate source field $($field.Name) in $file"}
                }
            }
        }
    } finally {
        $document.Dispose()
    }
    if (!(Test-Json -LiteralPath $file.FullName -Schema $schema)) {throw $file}
    $name=$file.Name.Substring(0,$file.Name.Length-'.lightscene.json'.Length)
    if ((Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash -ne $manifest[$name].sha256) {throw $file}
}
Write-Output "Validated $($files.Count) scenes"
