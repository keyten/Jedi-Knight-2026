# LightScene local lighting in SP and MP

Use the [v1 loader](rend2-lightscene.md) with exported maps in a private profile.
Both new integer flags default to 0, accept 0 or 1, are latched and are
not archived. Both require `r_lightScene 2`. Cookie loading for validation
is part of v1 even with the projection consumer disabled.

```cfg
set r_lightScene 2
set r_lightSceneLocal 1
set r_lightSceneCookies 1
set r_dynamiclight 1
set r_vertexLight 0
set r_specularMapping 1
set r_forwardPlus 1
set r_ltcAreaLights 1
set r_spotLights 1
set r_spotLightCookies 2
vid_restart
```

The settings after the first three lines are explicit user choices for this
test profile. No dependencies are enabled automatically. For froxels also
set `r_volumetricFog 2` and `r_volumetricAreaLights 1` before restart.
Use either PBR mode. Use `r_ltcMaxLights 8` to test a smaller area budget.
The engine default is 64. Point and spot lights use available dlight
capacity after gameplay submissions and are independent of the LTC budget.

To return to the original path, leave the test profile or restore your prior
renderer settings and run

```cfg
set r_lightSceneCookies 0
set r_lightSceneLocal 0
set r_lightScene 0
vid_restart
```

## Ownership and limits

| Receiver | Local direct diffuse | Indirect diffuse | Dome and disk | Local highlights |
| --- | --- | --- | --- | --- |
| BSP | Existing lightmap | Existing lightmap | Separate sky plan | LightScene specular |
| Objects | Existing grid / object pipeline | Existing grid / object pipeline | Separate sky plan | LightScene specular when objects is allowed |

On a normal BSP the table applies even with `r_ltcStaticDiffuse 1`.
The sky switches have their own [direct plan](rend2-lightscene.md).
There is no split-bake input yet. For diagnostic direct lighting the
local adapter reuses the sky check of all three black lighting lumps,
rejects external lightmaps, vertex overrides and HDR grids, and requires
linear HDR with reconstruction, diffuse IBL, SSGI and fullbright off.
Only sources declaring direct get diffuse. Object receivers also need the
objects channel. A missing required cone, cookie or LTC capability denies
the entire local direct plan. Independent highlights and fog can remain.
No lighting cvar or map file is modified by the renderer. The material and probe collectors
exclude static world extraction while this list is active. Gameplay, FX,
moving emitters and visible emissive materials keep their own paths.

The adapter pins one snapshot per publication. Even an empty snapshot owns
the whole local list. On initial failure the renderer uses the map area
file or existing automatic extraction. A failed reload keeps the prior
complete generation. Use `r_lightSceneReload` for the active list.
`r_ltcReloadLights` reports ownership while LightScene is active.
No automatic cookie is assigned to the 41 authored spots.

Rectangles and tubes require LTC and Forward+. The existing tree ranks by
energy and view distance with history. Points and spots also work with the
legacy UBO list. They are ranked by candela and distance to the bounding
sphere centre with ties resolved by source ID. Dynamic lights precede static
ones for cluster overflow. Zero LTC budget still counts eligible sources.
An exact match of all view volumes, culling, fog, direct eligibility and
budget allows reuse of the ranking after its history bonus has converged.
Publication invalidates the cache. The dynamic list is always rebuilt.
`r_lightSceneInfo` reports the last scene after selection. For each type
total = unsupported + culled + eligible and eligible = submitted + dropped.
These counts precede cluster limits. A report at publication has no view yet.

Lighting uses scene-linear RGB before exposure. Preview nits convert at
0.0001 per nit. Candela conversion folds worldUnitsPerMeter squared into
the numerator to evaluate distances in BSP units. Both point profiles
use a hard range and a squared softening radius of at least 64 square BSP
units. Spot profile and local receiver flags travel in the unused negative
range of the projected-shadow field. Local points and spots reserve no
dynamic shadow slots. Rectangles may use LTC shadows. Tubes use the
existing line approximation for fog. Weather, particle and water proxies
that cannot represent this contract skip these local inputs.

Cookies use the existing projection and 16 shared array layers, allocated
from opposite ends for FX and local cookies. Local layers are recycled
after flushing the prior frame. Mask uses linear red transmission and RGB
uses decoded sRGB. Keys include the validated file digest, interpretation,
mode and up vector. Image paths must fit MAX_QPATH and decode exactly.
Missing bytes fail v1 validation. A disabled consumer, incompatible sampler,
decode failure or exhausted array skips the dependent spot. The offline
baker is outside this adapter. Its projection can reuse CookieUV in
`lightscene_local_math.h`.

## Reproduction

Run from a full authoring checkout with installed stock maps and NumPy.
Use a new output directory per invocation. The validation executable for
the captures used seed 12345 as described in the loader documentation.

```powershell
python -m projects.relighting.export_lightscene
python -m unittest projects.relighting.test_lightscene
cmake -S . -B build -G "Visual Studio 16 2019" -A x64 -DBuildSPRend2=ON -DBuildMPRend2=ON -DBuildLightReconTests=ON
cmake --build build --config Release --target rdsp-rend2_x86_64 rd-rend2_x86_64 lightscene_test --parallel 3
& build/Release/lightscene_test.exe
python tools/lightrecon_test/lightscene_campaign.py build/Release/lightscene_test.exe
$sp = @('--bin','build/Release','--engine','build/fixed.exe','--game','build/Release/jagamex86_64.dll')
python tools/lightrecon_test/lightscene_local_runtime.py build/local-off @sp --mode 0
python tools/lightrecon_test/lightscene_local_runtime.py build/local-on @sp
python tools/lightrecon_test/lightscene_local_runtime.py build/local-cookie @sp --physical 1 --fog 2 --maps-list t2_rogue
python tools/lightrecon_test/lightscene_local_runtime.py build/local-ubo @sp --forward 0 --maps-list t2_rogue
foreach ($case in 'empty','missing','diffuse','cookie-off','unbaked') {
    python tools/lightrecon_test/lightscene_local_runtime.py "build/local-$case" @sp --case $case
}
```

The test uses the same camera and fixed game and shader time for each pair,
with auto exposure off. It exercises hoth3, taspir1 and vjun3 in sequence
and sweeps 8, 2, 0 and 64 LTC sources. Use the final 64 capture for
comparisons because hoth3 may still have a transient foreground on entry.
The t2_rogue fixture creates an asymmetric 2 by 2 RGB pattern and one point
in a new profile. The unbaked case masks a temporary BSP and reissues its scene digest.
No user assets are overwritten.

## Local verification on 2026-12-17

Release x64 SP and MP renderers built with Visual Studio 2019.
The C++ tests and the Python campaign cross-check passed for 34 maps,
9,110 rects, 769 tubes and 41 linear spots. The cone tests cover both
penumbra samples, the axis, boundary and back hemisphere. The tests
also cover rolled UVs, a coloured white-receiver reference and the
independent preview scale. Removing local variant blocks reproduces
the four original shader sources byte for byte against 15f88b234.

Hidden SP ran the stock sweep at 640 by 360 on an RTX 2060. The table
reports GPU Main View 0 median / p95 in ms over 90 timer samples per
cell in sequential mode 0 and 2 runs. The same LTC limits were set on
both sides, including the original automatic extraction in mode 0.
MAE is the absolute 8-bit channel difference averaged over the final
64-light image pair. The vjun3 camera is an overflow stress pose close
to geometry.

| Map | Off 64 | Local 64 | Off 8 | Local 8 | MAE 64 |
| --- | --- | --- | --- | --- | --- |
| hoth3 | 0.689 / 0.696 | 1.088 / 1.489 | 0.713 / 0.722 | 0.696 / 0.702 | 0.0482 |
| taspir1 | 0.593 / 1.816 | 1.657 / 1.721 | 0.425 / 1.706 | 0.736 / 0.770 | 0.0103 |
| vjun3 | 1.603 / 1.763 | 1.503 / 2.643 | 0.417 / 0.429 | 0.527 / 0.545 | 0.0936 |

The 64-light sweep reached 126 eligible rectangles, 4 tubes and 11 spots
in hoth3. In vjun3, 902 of 1,130 rectangles passed culling and 838 lost
the budget. Repeated static views took about 0.015 to 0.018 ms for CPU
selection there with reuse. GPU timings varied considerably across runs.
Early receiver-plane rejection saves LTC work. Reducing the explicit
budget further saves shading work and drops more highlights. There is
no measured guarantee of zero GPU cost.

The empty and missing-texture scenarios both placed a legacy area file
next to the scene. Only the rollback and unavailable cases loaded it.
The nonclustered and physical Forward+ cookie captures passed the
asymmetry checks. Physical mode used froxel fog 2. In the masked fixture
the mean bridge channel value was 16.55 with direct enabled and 1.21
after a required spot was disabled. The renderer retained independent
point highlights. The unmasked fixture with specular disabled and fog off
submitted neither source. No live MP session, offline bake, independent
fog pixel comparison or calibrated physical map was tested.
