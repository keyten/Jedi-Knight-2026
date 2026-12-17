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
snapshot. The [local adapter](rend2-lightscene-local.md) and the sky
adapters below are independent opt-ins. Without these adapters the existing
local, dome and directional lighting paths retain ownership.

To revert to the default (latched, no archive):

```cfg
set r_lightScene 0
vid_restart
```

## Direct sky on verified unbaked worlds

The two independent SP/MP switches default to 0 and use CVAR_LATCH without
archive. Modes 0 and 1 ignore both switches. Example isolated diagnostic cfg
for a masked map (the renderer never sets these dependencies for you)

```cfg
set r_lightScene 2
set r_lightSceneDome 1
set r_lightSceneDirectional 1
set r_hdr 1
set r_toneMap 1
set r_linearLighting 1
set r_pbrPhysical 1
set r_skyDiffuse 0
set r_sunlightMode 0
set r_forceSun 0
set r_atmosphere 0
set r_entityLightGrid 0
set r_characterLighting 0
set r_emitterLightProbes 0
set r_lightReconUse 0
set r_ltcAutoAreaLights 0
set r_diffuseIBL 0
set r_ssgi 0
vid_restart
```

Map scripts can override live switches after world initialization. Check
r_lightSceneInfo again after devmap. In particular, a mapcfg enabling
r_forceSun disables both terms. The disposable capture reasserts
r_forceSun 0 and r_atmosphere 0 after map scripts finish. The renderer
never changes either value.

Use either value of r_pbrPhysical. For the physical auto camera tests we also
set r_cameraMode 2 and r_gameplayAutoExposure 1 in the disposable profile.
For rollback set r_lightScene, r_lightSceneDome and r_lightSceneDirectional
to 0, run vid_restart and return to the original profile and BSP.

The packaging tool checks the original SHA-256, masks only RGB energy in
lightmaps, grid and vertex styles with capture_sky_diffuse.masked_bsp, prints
both hashes and binds a test copy of the JSON to the resulting BSP bytes.
The runtime independently verifies the actual loaded hash and zero energy.
External lighting is refused. A stock full bake keeps all owners and reports
`full bake: independent disk/dome require separated layers or verified unbaked BSP`.
No subtraction or recovery of lamps occurs. An invalid initial scene or
missing sky geometry requires a map reload after repair. Successful JSON
reloads reuse validated geometry and replace both lighting terms together.

For opaque lightall receivers (world and objects), direct dome and disk
use the existing static SURF_SKY visibility BVH. Local and indirect owners
remain legacy, normally black on these fixtures. No new lighting for
transparent draws, view weapons, sky portals or MD3 instancing. The disk
does not replace the visible skybox. No occlusion by moving objects.
r_skyDiffuseSamples still controls dome quadrature (12 by default).
r_skyDiffuseMode and r_skyDiffuseSun are exclusive to the old diagnostic.

DHI is diffuse horizontal lux. Dome radiance above the horizon in cd/m² is
DHI × colorY1 × f(z) / π. The sunny and overcast profiles are respectively
1.4 − 0.6z and 3(1 + 2z)/7. The four disk rays point toward the emitter.
For full angular diameter d the average axial projection is cos²(d/4).
Dividing by this factor preserves normal illuminance DNI. On an open
horizontal receiver the ideal total is DHI + DNI × toEmitter.z. Finite
sampling approximates oblique projections and partial occlusion. Linear
Rec.709 Y=1 colors carry no intensity. The shader's diffuse reflectance
already represents albedo with material transmission, so E/π is scaled
once by r_pbrPhysicalToScene. Background luminance and exposure are separate.
Period never enters the calculation.

### Reproduction on Windows

Use a workbench with authored relighting data, survey/index.json for each
map and the SP support DLLs. Set $root to that checkout, $base to the stock
base directory. Run the exporter there, then from the renderer checkout

```powershell
Push-Location $root
python -m projects.relighting.export_lightscene
Pop-Location
cmake -S . -B build -G "Visual Studio 16 2019" -A x64 -DBuildSPRend2=ON -DBuildMPRend2=ON -DBuildSPRdVanilla=OFF -DBuildMPRdVanilla=OFF
cmake --build build --config Release --target rdsp-rend2_x86_64 rend2_glslc openjk_sp.x86_64 rd-rend2_x86_64 -- /m:3
python tools/rend2/test_sky_diffuse_gl.py
$run = @("tools/rend2/capture_lightscene_sky.py","--root",$root,"--base",$base,"--bin","build/Release")
python @run --out build/review --maps yavin1 hoth2 t3_byss t3_stamp
python @run --out build/nightFix --maps t3_bounty t2_rogue
python @run --out build/studyFix --maps t3_bounty t2_rogue --study
python @run --out build/relative --maps yavin1 --physical 0 --views 1
python @run --out build/invalid --maps yavin1 --bad --views 1
python @run --out build/stock --maps yavin1 --stock --timing --views 1
python @run --out build/stockOff --maps yavin1 --stock --mode 0 --timing --views 1
python @run --out build/checkOne --maps yavin1 --mode 1 --timing --views 1
python @run --out build/checkOff --maps yavin1 --mode 0 --timing --views 1
python @run --out build/checkOn --maps yavin1 --timing --views 1
python @run --out build/check4 --maps yavin1 --timing --views 1 --samples 4
python @run --out build/perfDisk --maps yavin1 --timing --views 1 --parts disk
python @run --out build/perfDome --maps yavin1 --timing --views 1 --parts dome
python tools/rend2/report_lightscene_sky.py build/review build/nightFix build/studyFix build/checkOff build/checkOn build/check4
```

Use fresh output directories. Python needs NumPy and the GL tests need
w64devkit g++ on PATH. For repeatable SP game RNG the test-only engine
used 12345 instead of com_frameTime as the randomSeed argument to ge->Init
in code/server/sv_game.cpp. That change is excluded from production.
The capture uses fixedtime 16. Timing runs freeze shader time and omit
exposure readbacks. The study pack uses only the two authored night targets.
It never edits exported scenes or the installed game.

### Diagnostic measurements, 2026-12-17

The hidden GL test used the production integrator with 64 dome rays and
a 65,536-ray CPU reference. Open white horizontal response was 0.999859
overcast and 0.999683 sunny. The tilted white test gave 0.911832 vs 0.924339,
the narrow window 0.016741 vs 0.018442. The sealed box and untagged sky
gave zero. The oblique beam missed the window as expected.

Hidden SP, 384×216, physical auto, gameplay meter, bounds −6 to 20 EV.
First shot from each route below. Visibility is the CPU reference fraction
above a horizontal probe at the camera. HDR Y samples the central ROI.
Raw is the log meter value reported by the camera. HDR clipping was zero.
LDR clipping is a fraction. An absent dome and disk skip BVH allocation.

| Map | DHI / DNI lx | Visibility | HDR Y | Raw | Target / applied EV | LDR clip |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| yavin1 | 9228 / 22544 | .2544 | .01641 | −8.170 | 10.288 / 10.288 | .1116 |
| hoth2 | 8982 / 0 | .9474 | .26857 | −1.847 | 14.441 / 14.442 | 0 |
| t2_rogue | 5760 / 7994 | .6723 | .01087 | −6.818 | 9.470 / 9.470 | .0122 |
| t2_rogue study | 1.5 / .2 | .6723 | .00000146 | −8.855 | 7.433 / 7.363 | .0238 |
| t3_bounty | 6400 / 10805 | .5094 | .01132 | −7.363 | 8.925 / 8.923 | .0286 |
| t3_bounty study | .06 / .22 | .5094 | .0000161 | −13.519 | 2.769 / 2.751 | .0459 |
| t3_byss | 4290 / 0 | 0 | .000223 | −6.874 | 9.414 / 9.414 | .0299 |
| t3_stamp | 0 / 0 | — | .00000459 | −12.000 | 4.288 / 4.311 | .0129 |

The two night routes cut outside → inside → outside. Both inside probes
gave zero sky visibility. The interior t3_bounty shot still differed by
0.306 EV after 817 ms of samples (0.275 EV study). Exterior return reached
8.922 vs 8.917 target and 9.470 vs 9.469 on t2_rogue. Cuts can reset the
meter. Zero reported settling time means within 0.25 EV on the first
tracked frame. The study targets leave dark surfaces against bright
legacy emission. The test deliberately removes all static RGB including
indoor lamps. These frames do not establish campaign calibration.

GPU investigation on RTX 2060, yavin1 view 1, 32 timing records per case.
Depth costs varied considerably with other workloads. Median per-frame
Main View minus its depth prepass in ms was 0.699 off, 7.569 with both,
3.580 with four dome samples instead of twelve. The earlier isolated
component runs gave 2.122 disk and 6.746 dome. These are indicative GPU
intervals, not frame times or a zero-overhead claim. Modes 0 and 1 produced
identical TGA bytes. On stock BSP the mean absolute channel difference
between rejection and off was 0.00019 on the 8-bit scale.

Keep 12 samples for review. Four cost less but undersample small openings.
The existing shader skips disabled emitters. Latched conflicts reject the
extra permutation before compilation. For production cost comparable to
legacy, precompute separate visibility or irradiance layers for static
receivers. Runtime per-fragment BVH traversal remains diagnostic.

## Visible stock sky calibration

Both controls are live and default to 0. Set `r_lightSceneBackground 1` to
enable the adapter and set `r_lightSceneBackgroundEV` to the desired EV
between −16 and +8. For example, −4 applies a linear RGB gain of 1/16.
The adapter requires mode 2, an active validated scene, and the physical
linear HDR path. It can also run on a stock baked BSP.

Rend2 applies the gain to skybox radiance and supported stock sky cloud
stages before exposure. Alpha and RGB transmission stages keep their
original blending behavior. The main view and the sky portal apply the
gain only while drawing their own stock sky. Portal geometry, legacy
fog and the procedural atmosphere remain on their own paths. When
`r_atmosphere` is enabled or a sky material uses unsupported cloud
shading, that path retains its previous rendering.
`r_lightSceneInfo` reports the gate or the recent main and sky portal
draw status. An interior can report no stock sky submitted.

Set `r_lightSceneBackground 0` or `r_lightSceneBackgroundEV 0` to
restore the original background immediately. Neither setting is
archived. Reload and map changes use the existing LightScene
publication lifecycle. The gain is independent of the direct dome and
disk, local lights, baked data, probes, and exposure settings.

## Publication and diagnostics

`R_LightSceneSnapshot()` returns an immutable shared view in mode 2. Pin it
once per frame and pass it to workers. Key all future lists, histories,
shadows and bake compatibility decisions by world, BSP hash, JSON hash,
generation and relevant cookie hashes. Never persist a vector index as a
source ID. A successful load replaces the whole view, including its ID index.
A failure retains only a view of the current world. Map change and shutdown
detach it. No existing GPU cache depends on the view. Values remain in
nits, candela, lux and BSP units. Conversion occurs at the shading boundary.

Example output from t2_rogue:

```text
LightScene mode=2 map=t2_rogue status=ready reason=- active=yes ownership=legacy (no adapters)
sources=405 rect=405 tube=0 spot=0 point=0 direct=405 indirect=405 objects=405 specular=405 fog=33 shadows=33
LightScene mode=2 map=t2_rogue status=error reason=JSON: unexpected end of data at byte 1 active=yes ownership=legacy (no adapters)
LightScene mode=2 map=hoth3 status=missing reason=no scene file active=no ownership=legacy (no adapters)
```

Status describes the latest attempt. Other values include inactive, empty
(valid environment with zero locals) and unavailable (required cookie).
A cookie must be readable and is hashed as opaque bytes. No image decode
or GPU upload takes place.

SP pins the matching collision image while loading the main world. The
optional SetRefCachedBspSizeV1 hook lets the engine verify its identity
and return the exact allocation size. This avoids reopening the BSP and
keeps the existing renderer import and export tables compatible. With
LightScene enabled, older SP engines, cache misses and MP use one checked
VFS buffer for hashing and rendering. The renderer checks the size before
allocation and rejects short reads. SP applies the same checks when filling
the main collision cache. Use `--expect-bsp collision` for a cached SP run
or `--expect-bsp VFS` to verify an older engine.
The hash covers the complete file before any header conversion. Entity
indices refer to structural blocks in the original BSP entity text.
Braces inside quoted keys and values or comments do not add entities.

A candidate stays local to RE_LoadWorldMap until all initialization,
including cubemap rendering and LightRecon, has completed. Aborting the
load drops the candidate and its diagnostics without advancing the
publication generation. World changes also clear queued reload commands.
Reload also prepares the complete replacement before publishing it.

The bundled [yyjson 0.13.0](https://github.com/ibireme/yyjson/tree/0.13.0)
reader validates UTF-8 and JSON syntax. It preserves duplicate keys for the
schema validator to reject after unescaping. Nesting is limited to 16 and
the temporary parser pool to 96 MiB. The decoder checks geometry at input
precision and after conversion to float. Version and index fields must be
exact integers in decimal, including when written in exponent notation. Other limits are 16 MiB of JSON,
16,384 locals, 64 bytes per numeric token, 1,048,576 origin indices, 512 MiB
BSP, 256 distinct cookies and 64 MiB total cookie input. IDs remain lowercase
ASCII. Metadata names accept UTF-8 and spaces up to 255 Unicode characters.
Resource paths are limited to 255 bytes plus the terminating NUL by the
VFS (MAX_ZPATH). Existing BSP names must still fit the engine's MAX_QPATH.

## Reproduce on Windows

Run from the source root with CMake and CTest on PATH. Disable the unrelated
dedicated server target for this build.

```powershell
cmake -S . -B build/ls -G "Visual Studio 16 2019" -A x64 -DBuildMPDed=OFF -DBuildLightReconTests=ON -DBuildLtcCullTests=ON -DBuildCharacterCullTests=ON -DBuildWorldSurfaceListTests=ON -DBuildSPRend2=ON -DBuildMPRend2=ON
cmake --build build/ls --config Release --parallel 4
ctest --test-dir build/ls -C Release -j 3 --output-on-failure
python -B -m unittest discover -s tools/lightrecon_test -p test_lightscene_runtime.py
```

The optional campaign checks need the authoring checkout with
`projects/relighting`, the probe tools, NumPy and installed stock maps.
Run these commands there. Adjust the executable path for a separate build.

```powershell
python -m projects.relighting.export_lightscene
python tools/lightrecon_test/lightscene_campaign.py build/ls/Release/lightscene_test.exe
python tools/lightrecon_test/lightscene_runtime.py --bin build/ls/Release --maps build/relighting/lightscene/maps --install "C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData" --output build/lightscene-check
```

The last command creates fresh hidden, silent SP profiles with two camera
angles and fixed shader time. It pauses the scene for reload comparisons.
Use `--engine` to supply a test-only executable with a fixed game seed
(the verification run used 12345 in place of com_frameTime in the SP
ge->Init call). The stock engine seeds gameplay from the clock.
For each PBR setting the test captures two independent mode-0 controls,
checks a 0 -> 2 -> 0 restart cycle in one process, then compares modes 1 and 2.
The log must confirm the requested PBR contract. Across processes, capture
static geometry with `r_drawentities 0` to exclude variable character poses.
Each limit is twice the measured control difference clamped to the range
below. A control above its upper bound fails the test.

| Metric | Lower bound | Upper bound |
| --- | ---: | ---: |
| Mean absolute 8-bit channel error | 0.05 | 0.25 |
| Worst mean pixel error in a 16 x 16 block | 3 | 20 |
| Fraction of pixels with error above 8 | 0.0005 | 0.005 |
| 99.9th percentile pixel error | 4 | 32 |

Pixel error is the largest absolute channel difference at that pixel.
Entities are restored before pausing. Full frames must match byte for byte
across successful and failed reloads within the same paused session.
The test also checks a missing cookie through VFS, malformed JSON and
a transition to a map with no LightScene file.
