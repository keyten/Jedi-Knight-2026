# Run from the sh17 checkout. Uses existing SP engine/game and freshly built renderer.
param(
    [Parameter(Mandatory)][string]$Main,
    [Parameter(Mandatory)][string]$GameBase,
    [string]$Python = "python",
    [string]$Output = "build/verified17",
    [string[]]$Maps = @("t3_stamp","t2_dpred","t1_inter","hoth3","kor1","kor2","academy1","t2_wedge","t1_fatal","t3_rift","t2_rancor","t3_hevil","taspir1","vjun2","hoth2"),
    [switch]$Review
)
$ErrorActionPreference = 'Stop'
$source = Join-Path $Main 'build/relighting/rooms15/after'
$engine = Join-Path $Main 'build/msvc/Release'
function Invoke-Sh17Python {
    & $Python -m @args
    if ($LASTEXITCODE -ne 0) { throw "SH17 failed ($LASTEXITCODE)" }
}
Invoke-Sh17Python projects.relighting.sh17 $source $Output --game-base $GameBase --alpha point --pilots --spot-pair --package --maps @Maps
if ($Review) {
    if ($Output -ne "build/verified17") { throw "The recorded review uses build/verified17 and the default list of maps" }
    Invoke-Sh17Python projects.relighting.test_sh17 "$Output/local"
    Invoke-Sh17Python projects.relighting.sh17 $source build/sh17 --game-base $GameBase --measure --maps vjun2 t2_rancor t2_dpred t3_hevil taspir1 hoth2
    function Invoke-Sh17Replay {
        Invoke-Sh17Python tools.rend2.sh17_sp "$Output/local" build/sh17/measure $engine $GameBase @args
    }
    Invoke-Sh17Replay build/sp17check --maps t2_dpred --cases both support
    Invoke-Sh17Replay build/sp17blocks --maps academy1 t2_wedge --cases field legacy
    Invoke-Sh17Replay build/sp17more --maps t3_rift t1_inter hoth3 kor1 kor2 t1_fatal --cases enabled nood
    Invoke-Sh17Replay build/sp17zero --maps t1_inter hoth3 kor1 kor2 t1_fatal t3_rift t2_dpred --cases legacy
    Invoke-Sh17Replay build/sp17fault --maps t2_dpred t1_inter hoth3 kor1 kor2 t1_fatal t3_rift --cases fault
    Invoke-Sh17Replay build/sp17pair --maps t1_inter hoth3 --cases pairfault
    Invoke-Sh17Replay build/sp17rx --maps t3_rift --cases missingrx
    Invoke-Sh17Replay build/sp17stamp --maps t3_stamp --cases pair
    Invoke-Sh17Python tools.rend2.sh17_report build
}
