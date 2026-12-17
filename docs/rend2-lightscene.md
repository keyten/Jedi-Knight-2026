# LightScene v1 validation in Rend2

SP and MP use the same decoder. Place an exported file at
`maps/<base>.lightscene.json` in an isolated game profile or a permitted
package. The VFS applies the normal pure policy. No installation is automatic.

```cfg
set r_lightScene 1
vid_restart
```

Load the map with cheats enabled for the diagnostic commands. Use
`r_lightSceneInfo`, `r_lightSceneList` and `r_lightSceneReload`. Commands
check helpUsObi in SP and sv_cheats in MP. Reload runs on the next non-right-eye
frame after pending commands have completed. Check info again after a frame.

```cfg
set r_lightScene 2
vid_restart
```

Mode 1 validates only. Mode 2 also allows the renderer front end to acquire a
snapshot. There are no lighting adapters yet. Legacy owns all world and object
direct and indirect contributions from local lights, dome and disk, with either
PBR setting. Neither LightRecon nor LTC reads this input. The existing
`.arealights.json` and `r_ltcReloadLights` are independent.

To revert to the default (latched, no archive):

```cfg
set r_lightScene 0
vid_restart
```

## Publication and diagnostics

`R_LightSceneSnapshot()` returns an immutable shared view in mode 2. Pin it
once per frame and pass it to workers. Key all future lists, histories,
shadows and bake compatibility decisions by world, BSP hash, JSON hash,
generation and relevant cookie hashes. Never persist a vector index as a
source ID. A successful load replaces the whole view, including its ID index.
A failure retains only a view of the current world. Map change and shutdown
detach it. No existing GPU cache depends on the view. Values remain in
nits, candela, lux and BSP units. Conversion belongs to future consumers.

Example output from t2_rogue:

```text
LightScene mode=2 map=t2_rogue status=ready reason=- active=yes ownership=legacy (no adapters)
sources=405 rect=405 tube=0 spot=0 point=0 direct=405 indirect=405 objects=405 specular=405 fog=33 shadows=33
LightScene mode=2 map=t2_rogue status=error reason=expected string active=yes ownership=legacy (no adapters)
LightScene mode=2 map=hoth3 status=missing reason=no scene file active=no ownership=legacy (no adapters)
```

Status describes the latest attempt. Other values include inactive, empty
(valid environment with zero locals) and unavailable (required cookie).
A cookie must be readable and is hashed as opaque bytes. No image decode
or GPU upload takes place. SP cached BSP handoff has no byte count.
The renderer reopens that BSP through VFS, matches the cached header and
hashes the complete reread. This assumes the VFS content stays stable
during loading.

The closed grammar bounds nesting without a generic JSON tree. Limits are
16 MiB of JSON, 16,384 locals, 64 bytes per numeric token, 1,048,576 origin
indices, 512 MiB BSP, 256 distinct cookies and 64 MiB total cookie input.
Identifiers are lowercase ASCII. The metadata path subset accepts ASCII
letters, digits, slash, underscore, hyphen and dot. Resource paths must
also fit MAX_QPATH. No path or ID truncation.

## Reproduce on Windows

Run from the source root with CMake and CTest on PATH. Disable the unrelated
dedicated server target for this build.

```powershell
cmake -S . -B build/ls -G "Visual Studio 16 2019" -A x64 -DBuildMPDed=OFF -DBuildLightReconTests=ON -DBuildLtcCullTests=ON -DBuildCharacterCullTests=ON -DBuildWorldSurfaceListTests=ON -DBuildSPRend2=ON -DBuildMPRend2=ON
cmake --build build/ls --config Release --parallel 4
ctest --test-dir build/ls -C Release -j 3 --output-on-failure
```

The optional campaign checks need the authoring checkout with
`projects/relighting`, the probe tools, NumPy and installed stock maps.
Run these commands there. Adjust the executable path for a separate build.

```powershell
python -m projects.relighting.export_lightscene
python tools/lightrecon_test/lightscene_campaign.py build/ls/Release/lightscene_test.exe
python tools/lightrecon_test/lightscene_runtime.py --bin build/ls/Release --maps build/relighting/lightscene/maps --install "C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData" --output build/lightscene-check
```

The last command creates fresh hidden, silent SP profiles with a fixed
camera and shader time. It pauses the scene for reload comparisons.
Use `--engine` to supply a test-only executable with a fixed game seed
(the verification run used 12345 in place of com_frameTime in the SP
ge->Init call). The stock engine seeds gameplay from the clock.
Cross-process mean absolute error is reported in 8-bit channel units.
