# Rend2 diffuse sky preview

`r_skyDiffuse 0` is the default in SP and MP. Enable the diagnostic with
`r_skyDiffuse 1` before starting the renderer or restarting video. A verified
unbaked map and relative linear HDR are required.

The preview is complete for frame-by-frame skylight checks on prepared
maps. Use modes 0 and 1 for the before/after and modes 2 and 3 to inspect
visibility and the dome's contribution on opaque receivers. The rendering
guide shows the controlled SP train-roof pair at fixed exposure and with
direct sun disabled. The published pair uses the native 1779 × 1001
hidden drawable at FOV 80, camera `8232 -80 696 0 12`, weather cleared,
outdoor camera shake disabled and shader time held at 12000 ms.
[Before/after screenshots](rendering-features/sky.md#diffuse-skylight-preview)

## Existing lighting path

BSP lightmaps and baked vertex colours reach opaque world shaders through
`lightall`. Legacy entity lighting uses the BSP light grid and a separate
light-vector permutation. The shader adds baked diffuse, local lights,
sunlight and reflections in the scene buffer before exposure and tone mapping.
`r_sunlightMode 0` disables the primary surface sun, mode 1 modulates baked
lighting using the shadow mask, and mode 2 can add primary direct sun.
The shader parser also accepts plain `sun` declarations. It does not interpret
`_noshadersun` as an override of that runtime parser.

`tr_sky.cpp` draws the background, including the sky portal when present.
`r_atmosphere` composites the background and long-range aerial perspective and
normally requires a parsed sun. `tr_volumetric.cpp` handles the local media
and has separate estimation and shading of their sun term. Those paths supply
no occluded diffuse dome term for opaque receivers.

ASR07 and the relighting workbench already evaluate relative sky hypotheses
offline. The traced shadow renderer has a stackless triangle BVH format and
separate screen-space sun and local-light masks. Its opaque caster tree lacks
the sky triangles needed to certify a receiver-to-sky hit. The preview reuses
the triangle extractor, builder and packing format and carries the first-hit
class in the triangle payload.

## Profile and energy ownership

The game reads only `maps/<map>.skydiffuse.json` via VFS. The capture tool
verifies the workbench `bspHash` against the stock archive member, zeros the
three embedded lighting channels in memory and writes a diagnostic PK3 in
an isolated home path. The extracted profile carries `map`, `bspHash`,
`loadedBspHash`, `unbakedPreview: true` and the original `sky` object. The game
compares the actual BSP SHA-256 to `loadedBspHash` and rejects embedded
lightmap, vertex or grid energy. Use this adapter with an isolated stock-based
profile. The original hash records importer provenance. Maps with `absent`
or `unknown` state allocate no BVH and report their status.

The supported diagnostic configuration is `r_hdr 1`, relative scene-linear
lighting, `r_pbrPhysical 0`, `r_diffuseIBL 0`, `r_lightReconUse 0`,
`r_sunlightMode 0`, `r_forceSun 0` and `r_ssgi 0`. Set `r_linearLighting 1` for the
diagnostic stock BSPs. The game rejects external lightmaps and HDR vertex
or grid sidecars. A future bake owns its diffuse sky energy, and the diagnostic
sidecar belongs to the verified unbaked copy. Specular IBL is independent.

The dome RGB describes the completely open horizontal white Lambertian
receiver in relative linear `E/π` units. World +Z is up. The overcast profile
uses `3(1+2z)/7` and the sunny profile uses `1.4−0.6z`, with the disc excluded.
The integral divides solid angle by π and projects it onto the shading
normal. The shader multiplies the result by the material diffuse reflectance
once and adds it to HDR. No grid scaling, overbright, AO, or primary-sun
visibility multiplies this term.

- `r_skyDiffuseMode 0` bypasses the dome immediately. With the master off at
  startup there is also no shader variant code or BVH storage. Mode 0 under
  an enabled master keeps the map BVH for resuming the preview.
- Mode 1 is the full render. Mode 2 substitutes upper-hemisphere visibility
  on eligible receivers. Mode 3 substitutes their linear dome contribution
  before display and fog processing.
- `r_skyDiffuseSun 1` adds the profile's explicit direct diffuse sun through
  four visibility rays across its disc. It works with mode 0 or 1. The
  default is 0, and a null sun stays dark. This diagnostic disc lights
  eligible surfaces independently of the background and fog.
- `r_skyDiffuseInfo` reports the state, provenance, coefficients and support.
  `r_skyDiffuseProbe x y z nx ny nz` prints the runtime quadrature on the CPU
  and the 65,536-direction static reference for a unit-white receiver.

## Geometry and cost

The GPU samples the upper hemisphere. Outside the sphere enclosing every
BSP sky triangle, it uses the subtended spherical cap and its exact solid
angle to concentrate samples near a small portal. A receiver ray starts
0.35 world units above the geometric face. The closest allowed intersection
has to be a `SURF_SKY` triangle. A miss or an exhausted traversal yields no
sky. Maps with up to 32 sky triangles intersect that small set first, then
can terminate on any blocker at or before the sky distance. The fixed
sequence has no history and uses world coordinates, so a
camera cut or a map transition has no accumulated lighting to invalidate.
Drawn surveyed surfaces share no cached illumination across walls.

The occluder set is the static BSP world model including tessellated BSP
patches. It skips nodraw, conservatively treats alpha-tested geometry as
opaque, and treats other blended surfaces by BSP solidity. The background
portal scene does not supply occluders. Moving brush doors, entity models,
transmission, bounce light, sky specular and participating media are outside
this preview. Opaque conventional lightall models can receive the term using
their own world position and normal. Instanced MD3 draws, view models, and
materials outside the eligible opaque lightall paths are excluded. Fine
openings and shadow edges can alias at the default sample count.

## Reproduction

Build the SP and MP Rend2 targets. Run the capture tool from an environment
with the game archives, an SP executable and game module, and the local
relighting workbench and route outputs. It launches SP with sound
initialization disabled, a hidden window, and an isolated home profile.

```powershell
cmake --build <build> --config Release --target rdsp-rend2_x86_64 rd-rend2_x86_64
python tools/rend2/capture_sky_diffuse.py --bin <build>/Release --support-bin <sp-build>/Release --workbench <checkout-with-relighting-data> --base <GameData>/base --output <fresh-run-directory> --timing --sun
python tools/rend2/test_sky_diffuse_gl.py --gxx g++
```

Use `--disabled` for a separate master-off run, and `--probes` for a JSON
object mapping BSP names to arrays of `[x,y,z,nx,ny,nz]` receiver points.
The GPU test uses the production shader functions, production BVH layout
and independent CPU triangle intersections. It checks open and rotated
receivers, a closed room, a small aperture, missing sky, misses, switching
the derivative-free contribution off and on, and independent direct sun.

## Controlled SP results

SP was captured at 640×360 with horizontal FOV 80, fixed relative linear
HDR exposure, a shared list of LTC lights for each pair, and scheduled FX
paused for the capture. The train's exterior weather can still move between
frames. Frame differences therefore include some scene motion. The main-view
GPU timer below is the median on an RTX 2060 after dropping the first three
timer entries per interval. Renderer CPU counters are integer milliseconds
and include submission and synchronization effects.

| BSP / view | Mode 0 GPU ms | Mode 1 GPU ms | Repeat GPU ms | CPU renderer off / on ms |
| --- | ---: | ---: | ---: | ---: |
| t1_rail 017 | 1.51 | 6.52 | 7.13 | 9 / 6.5 |
| t1_rail 032 | 1.50 | 10.68 | 7.89 | 5 / 7 |
| t1_rail 100 | 2.77 | 17.33 | 17.46 | 5 / 5 |
| t3_rift 133 | 1.90 | 7.91 | 7.95 | 1.5 / 2 |
| t3_rift 119 | 3.27 | 6.07 | 6.12 | 2 / 2 |
| t3_rift 149 | 7.66 | 11.10 | 11.03 | 4 / 3 |
| hoth3 017 | 2.07 | 2.02 | 2.08 | 3 / 3 |

The final BVH held 60,830 triangles (16 sky) on the train and 34,476
triangles (4 sky) in the rift. Retained memory was 4.22 MB CPU and 4.22 MB
GPU for the train, and 2.39 MB each in the rift. The build and upload took
about 90 ms for the train and 60 ms for the rift. No sky BVH was allocated in
`hoth3` or in the master-off run. The small-sky prefilter cut the main-view
cost on rift 133/119/149 from roughly 16.4/16.8/22.3 ms to 7.9/6.1/11.1 ms
across the two runs. These times include the rest of the view.

The two train-roof probes reached white-receiver blue 0.439563 against
0.439991–0.439998 for the 65,536-direction reference. The sampled cargo
wall and floor both reached zero in both calculations. In the closed
carriage, the floor probe measured zero with 12 directions and 0.000039
blue in the reference. The narrow visible sliver was missed by the runtime
sequence. The rift entrance probes measured 0.000025 and 0.000021 blue
against 0.000022 and 0.000013 respectively. The rift 119 and 149 probes
measured zero in both calculations. The entrance error is sensitive to
where a handful of directions land around the small opening. The existing
394 rift LTC sources were retained. The entrance and deep-ruin frames
showed no additional diffuse fill strong enough to conflict with the panels.

The roof and interior separation is usable for checking individual shots
in the isolated preview. The worst train view still adds about 15 ms at
640×360, and moving door occlusion and dynamic character lighting have
limited coverage. Treat this as a targeted look-development diagnostic
pending faster visibility and scene coverage. LDR captures document the
visual result. The linear shader tests and probes supply the numerical checks.
