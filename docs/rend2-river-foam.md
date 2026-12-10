# River foam

`r_waterRiverFoam 1` adds localized, moving surface foam to modern rivers.
It is archived, latched and off by default, in both SP and MP. Enable
`r_waterSurface 1` and `r_waterFlow 1`, then `vid_restart`.
`demo-cfg/99-river-foam.cfg` also enables modern waterfalls.
The switch allocates and renders persistent foam and builds the flow field
without requiring `r_waterFoamField`, `r_waterFlowField`, `r_waterFlowImpact`
or the wave/interaction solver to be enabled separately.

## Visual design

The reference is a fast, rocky stream. Its useful cues are localized white
boils near impacts, broken downstream streaks and clear water between them.
A permanent white outline at every shore would suggest surf or detergent.

* Waterfalls reuse the existing bounded, drop-dependent entrainment footprint.
  Foam remains dense near the falling column and breaks up downstream.
* Rocks and banks generate foam where the stream meets the solid boundary.
  Straight, parallel, undisturbed banks stay clear.
* Sharp near-bank changes in flow direction add a weaker turning source.
  This approximates turbulent bends, rather than treating every curve as rapids.
* Submerged stems contribute faint patches. A dry leaf overhanging the water
  does not. Only generated foliage anchors crossing the actual water plane
  qualify; completely underwater vegetation does not continuously aerate it.
* A moving player or other crossing body leaves a brief, weak wake. A stationary,
  airborne or fully submerged character produces no continuous wake. Existing
  splash events remain independent and can briefly foam on entry.

Close to the camera, large advected clumps and small bubbles use separate
scales. Clump coverage follows the **local** cached velocity, using four
blended fixed-direction cells. Concentration controls porous white clumps;
fine nearly isotropic detail adds small pores and sparse remnants. World
scale stays fixed when the camera moves. The directional lookup adds seven
surface texture reads when enabled. Research, implementation and limits are
recorded in [river direction analysis](rend2-river-foam-direction.md).

River contact emission is modulated by smooth, slowly moving 96-unit source
patches on the small field. This breaks a constant white bank strip into local
surges. Thin remnants decay more slowly than dense foam and survive as sparse
downstream flecks. Energetic contacts also feed the existing aeration channel
at half optical strength, without enabling profile-wide whitewater. Weak stems
and quiet contacts do not generate that aeration.

The falling-column footprint reaches back to its landing point. Its broad
river injection is weaker than the original generic impact source, preserving
clear gaps outside the dense boil. Distant coverage stays filtered.

Existing procedural bubble coverage, water lighting, advection, diffusion and
nonlinear decay draw the result. Foam is not emissive. No new asset is needed.

## Work and limits

At map load, world-only point contents carve the exposed water mask out of
buried brush faces. Opaque solid world triangles are also sliced at the
water plane for the flow cache, so curved BSP patches and terrain contribute
their real contact lines. The visible foam mask keeps the wet footprint,
rather than clearing an entire coarse cell around that line. This prevents
an artificial dry gap at the shore. This accounts for banks and rocks without baking a
player or another dynamic entity into the river. A bounded geometric routing bake guides the whole channel around these
boundaries, followed by the existing bank speed profile and local deflection.
It runs once when constructing the cache, using the original material direction
to infer upstream/downstream terminals. The mask and distance field are
cached for this map load; no disk cache or offline fluid simulation is used.

While foliage anchors are available during BSP generation, submerged stems
stamp a small R8 source map. Overlapping plants use a maximum, so dense tufts
do not amplify the source without limit. Each affected body adds at most one
byte per foam cell on the GPU and one byte per cell in its cached CPU mask.
The source is sampled only when present and is gated by current flow speed.

During rendering, source evaluation runs in the existing small foam-field
pass (default longest side 128), not once per screen pixel. Bends add two
flow samples and vegetation adds one sample only for bodies containing it.
The existing flow field is at most 256 x 256 RGBA16F per eligible body.
There is no additional draw of foam geometry, particle population, geometry
trace, plant traversal or depth readback per frame.

Wakes reuse distance sampling, overlap normalization and a 24-stamp cap per
source per frame. The foam-only path does not allocate the wave solver.
`r_waterWakes` and `r_waterFoamImpact` retain their existing controls.

This is an artistic approximation, not a pressure or incompressible-flow
solution. Body fields do not transfer foam between separate water bodies;
waterfall landing sources bridge the visible transition. Non-solid decorative
rock meshes do not enter the cached solid mask. Animated prop contacts can
optionally use the separate intersection-foam feature, which has its own cost.
The load-time vegetation cache follows generated stems, not animated leaves.

## Validation

`tools/rend2/test_river_foam_gl.py` runs the production fragment shader in a
hidden GL 3.2 context. It checks disabled sources, straight quiet banks, still
water, solid-contact and bend sources, submerged vegetation, dry-cell rejection,
downstream transport and decay. Existing whitewater, flow and intersection
contract checks cover the shared paths.

`tools/rend2/capture_river_foam.py` captures selected yavin1b views, GPU timers
and logs in a private runtime. It requires matching Release binaries and an
installed GameData directory. It enforces hidden windows and disabled sound,
keeps strict GL error checking, and does not modify the game installation.
Run sequentially with `--variant off`, `--variant on`, and `--variant legacy`.

## Recorded yavin1b check

SP and MP Release renderers build successfully. The GPU regression passed on
Intel UHD Graphics / GL 3.2. Silent hidden SP runs on NVIDIA RTX 2060 / GL 4.3
completed all three views with strict GL error checking, both with the feature
on and off, and with original water. The on run also exercised wading without
allocating the interaction solver. The runner verifies no game window became
visible. Settings are private and keep foliage, GTAO, SSR and volumetric fog.

At 1280 x 720, after discarding 10 warm-up timer records, the median foam-field
pass was 0.049 / 0.049 / 0.0475 ms (river / rock / downstream; 30 samples each).
The off pass was 0.001 ms in each view. Water surface medians were 1.852 /
1.6465 / 1.639 ms on and 1.883 / 1.650 / 1.651 ms off. These are separate
scene runs, not a controlled whole-frame performance guarantee: GPU clocks,
shadow visibility and fog vary. The reliably isolated cost is the small
foam-field pass. These historical measurements predate the directional
cell refinement; its additional surface cost is measured in the visual review.

The original river's whitewater is authored scrolling texture detail. The
new version deliberately leaves clear gaps, keeps the strongest boil near
the waterfall, and adds weak local sources near obstacles rather than copying
the stock texture over the entire river.

The expanded visual review, seven views and paired later frames are in
[river foam visual review](rend2-river-foam-visual-review.md).
