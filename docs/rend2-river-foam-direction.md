# River direction and foam rendering

## Diagnosis

The previous river style stretched its large clump texture along the resolved
**body-wide** material direction. Fine normal detail and persistent foam already
used the local velocity texture, so the shape and transport could disagree.
The old velocity bake only deflected that uniform direction near a wall; it
did not route the middle of a curved channel. Both layers needed correction.

Rotating world UV by a continuously changing per-pixel angle is insufficient:
it folds the lookup at bends, with worse distortion far from world origin.

## Systems reviewed

| System | Relevant approach | Application here |
| --- | --- | --- |
| [Unreal Water Body River](https://dev.epicgames.com/documentation/en-us/unreal-engine/water-body-actors-in-unreal-engine) | Directional speed follows the river spline, with per-point controls. | Flow must follow the whole channel; the material scroll is only a direction hint. |
| [Unity HDRP WaterScenes](https://github.com/Unity-Technologies/WaterScenes/blob/main/README.md) | The river sample uses instanced quads and a current map. | Reuse one cached local velocity map for transport and surface detail. |
| [Crest foam](https://crest.readthedocs.io/en/stable/user/water-appearance.html) | Foam is a persistent scalar field, fed by sources and reduced over time; authored inputs can add foam. | Keep the existing small foam concentration field and separate it from the wave solver. |
| [Valve, GDC 2011](https://steamcdn-a.akamaihd.net/apps/valve/2011/gdc_2011_grimes_nonstandard_textures.pdf) | Flow-driven water and foam lookup, with additional lookup distortion. | Texture transport can supply the visual motion without a runtime fluid solve. |
| [Tiled directional flow explanation](https://catlikecoding.com/unity/tutorials/flow/directional-flow/) | Overlapping fixed-direction cells blend sampled patterns rather than interpolating rotated UVs. | Use four local orientations for the large clump pattern; keep bubbles nearly isotropic. |

These sources establish techniques, not equivalent GPU costs on this renderer.
No third-party implementation or assets were imported. The directional-cell
implementation and geometric guide below are specific to this codebase.

## Chosen implementation

At map load, `R_WaterChannelGuide` builds a harmonic travel coordinate on the
existing exposed-water mask, separately for each connected component. The
resolved flow direction chooses upstream/downstream terminal slabs (the first
and last 8% of projected extent). Dry neighbors reflect the coordinate; solid
banks and islands therefore route the gradient around them. A deterministic
red/black relaxation is bounded at 768 iterations and stops early after
convergence. Its normalized gradient guides the existing lateral speed profile,
wall deflection and smoothing. Incoming direction sampled 48 units upstream
provides contact energy before the stream turns at a rock.

This runs only for `r_waterRiverFoam`, during field construction, and replaces
neither body speed nor the existing flow texture format. A dry cell center uses
the current surface velocity as its fallback; relative cell coordinates keep
that exception local. It adds no GPU memory or per-frame CPU routing.
Micro-normal advection, scalar foam transport, queried world flow
and the visible large clumps consume the same resulting velocity map.

The surface uses overlapping 64-unit cells. Each cell samples the cached
velocity at its fixed center, rotates coordinates relative to that center,
advects the pattern at that velocity and adds a deterministic phase offset.
Four sampled patterns are smoothly blended. Explicit texture gradients prevent
cell-anchor changes from corrupting mip selection. This replaces one pattern
read with four velocity and four pattern reads: **seven additional texture
reads** in the enabled river path. There is no additional draw or simulation
pass. The optical shader cost is measured separately from the small foam-field
update in the linked visual review.

Near the camera, concentration controls the coverage of white clumps and
streaks. Fine detail cuts pores inside those clumps. Only a weak remainder of
the old dilute rim coverage is retained; a net of bubble rims no longer defines
the entire shape. The existing distance filtering takes over in the far field.

## Limits

This is geometric routing, not a pressure, depth/discharge or turbulent-fluid
simulation. Terminal inference assumes that the material direction identifies
the ends reasonably. Closed circulation, ambiguous material scroll, tightly
folded rivers and complex junctions need authored flow guidance for reliable
flow topology, as spline-based systems provide. Solid raster resolution can
also close a channel narrower than a few cells. It cannot generate a true
rotating eddy behind every rock. No such capability is claimed by this change.

The original feature limitations still apply: no transfer of scalar foam across
separate body fields and no static contacts from non-solid decorative meshes.
Player wake injection remains bounded and independent of this static bake.

## Verification

`tools/rend2/test_water_channel.cpp` compiles against the production bake and
checks an L-shaped river, island split/rejoin, unequal world cell sizes, dry
cells and disconnected tiny fragments. Compile with a C++11 compiler, e.g.
`g++ -std=c++11 -O2 tools/rend2/test_water_channel.cpp -o test_water_channel`.
The GL regression also executes the production directional-pattern helper:
rotating the local velocity by 90 degrees rotates its visible anisotropy,
while zero-velocity samples remain finite. Existing foam source/transport/decay
checks and surface shader permutations remain covered.

`r_waterFlowDebug 8` draws local velocity arrows, unlike the body-wide direction
diagnostic. `capture_river_foam.py --flow-arrows` records them alongside the
normal views. Debug arrows are diagnostic images, not the final foam material.

Visual review and measured GPU timings are recorded in
[rend2-river-foam-visual-review.md](rend2-river-foam-visual-review.md).
