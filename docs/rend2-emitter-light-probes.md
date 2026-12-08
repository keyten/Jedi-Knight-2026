# Live material and area lights on model probes

`r_emitterLightProbes 1` adds direct diffuse light from shader emission and
scene area lights to models and characters. `r_emitterShadows 1` adds selected
geometry visibility. Both default to **0**, are archived and latched: set them
before starting the renderer, or use `vid_restart` after changing them. Neither requires a BSP/lightgrid
recompile, SSGI, IBL, glowing-smoke relighting or a prepared C04 cache.

```text
set r_emitterLightProbes 1
set r_emitterShadows 1
vid_restart
```

## Sources and receivers

The independent collector includes glow/emissive stages, wave/texture-frame
animation, moving texture coordinates, supported geometric deforms, vertex
and entity tint, extra stages, compiler surfacelight/color hints, unmarked
intrinsic additive stages, MD3/Ghoul2 models, inline brush movers and BSP
patches. Fog source switches do not need to be enabled. Environment-reflection
stages and lighting-driven additive diffuse/specular highlights are not inferred as new self-emitting sources. Video textures and unsupported camera-facing/text deforms retain the
existing extraction limitations. Scene rectangle and line/tube area lights
are included when their existing source path submits them; the new receiver
switch does not enable the LTC source API itself.

Source geometry, shader time, tint, MD3 frame interpolation, entity transforms
and selected source budgets are rebuilt for each scene. Current Ghoul2 bones
are prepared before extraction and shadow gathering, and the same uploaded
bone slots are reused by the draw. Moving/rotating doors therefore update both
their emitted light and their role as occluders. There is no stale visibility
cache across moving scenes.

Each selected model receives three world-space L1 probes, placed vertically
around its transformed bounds centre (or explicit lighting origin). Fragments
interpolate between the lower/middle/upper coefficients and evaluate them
with their world-space normal. MD3 receiver anchors follow interpolated current/old-frame bounds, rather than frame zero. Ordinary MD3, skeletal models and lightmapped
moving brush receivers are supported in fast and per-pixel lightall; instanced
MD3 draws carry each instance's own coefficients. Generic/unlit/fullbright
materials retain their shader behavior. Large models use their transformed
vertical extent, capped at 512 units per half-span; three probes remain a
coarse spatial approximation, especially across a wall or an articulated body.

Each rectangle is integrated over a configurable square subdivision. Every
subdivision has an analytic solid-angle weight; it is not a collection of
unbounded point lights. Each channel stores C1.xyz and C0. This first-order
cosine-kernel approximation is intentionally low frequency: directional
response is approximate, negative evaluations are clamped, and it does not
supply sharp specular highlights or per-pixel character self-shadowing.

The result is a separate additive direct-light term. It does not overwrite
BSP lightgrid data, the `r_entityLightProbes` L1 conversion or C04's immutable
reflected-light field. Grid modes 0/1/2 and C04/fallback retain their existing
baseline. Selected submitted area lights have their direct diffuse handled by
receiver SH once; their LTC specular remains active. Receivers omitted by the
budget retain their original direct area-light path.

Historical light already baked into BSP lightmaps/grid cannot be uniquely
subtracted from these sources. Shader-source relighting is an opt-in relative
addition, not a claim of energy-equivalent rebaking. Compiler hints use their
own explicit conversion scale. Static automatic area proxies replaced by the
shader collector are not added to the receiver SH a second time.

## Controls and budgets

| Cvar | Default | Meaning |
| --- | ---: | --- |
| `r_emitterLightProbes` | 0 | Additional model/brush L1 direct irradiance; restart renderer. |
| `r_emitterShadows` | 0 | Selected emitter geometry visibility; restart renderer for shadow resources. |
| `r_emitterProbeMaxLights` | 64 | Selected sources per scene, 1–256. |
| `r_emitterProbeMaxEntities` | 128 | Receivers per scene, nearest first; 1–1024. |
| `r_emitterProbeDistance` | 2048 | Source/receiver selection distance and material-source influence cap, 64–8192 map units. |
| `r_emitterProbeScale` | 1 | Additional model diffuse gain, 0–16; does not scale baked light or fog. |
| `r_emitterProbeSamples` | 16 | 4–64 samples, rounded down to a square subdivision. |
| `r_emitterProbeMaxTriangles` | 32768 | Source triangle-stage budget, 256–262144. |
| `r_emitterProbeCompilerScale` | 0.001 | Compiler brightness to relative scene radiance, 0–1. |
| `r_emitterShadowMaxLights` | 4 | Selected shadow sources, 0–4. |
| `r_emitterShadowMinArea` | 256 | Minimum fitted emitter area in squared map units. |
| `r_emitterShadowMinIntensity` | 0.05 | Minimum luminance of emitted scene radiance. |
| `r_emitterShadowMinPower` | 64 | Minimum fitted area × luminance. |
| `r_emitterShadowMaxRays` | 32768 | Model-probe visibility-ray budget per scene, 0–262144. |
| `r_emitterShadowMaxCasters` | 128 | Moving model casters for probe visibility, 0–1024. |
| `r_emitterShadowMaxTriangles` | 65536 | Moving caster triangle budget, 0–1048576. |

Limits/gains are archived and live. The source importance estimate is
`area * luminance / max(distance², 1)`. All three shadow floors must pass:
a tiny brilliant source cannot compensate for its area, and a huge dim source
cannot compensate for its intensity. An eligible source still needs a slot.
Intensity thresholds use canonical scene radiance before the receiver gain;
stock compiler units are not nits. The area is the fitted emitting proxy, not
an exact count of original bright texels.

`r_emitterLightProbesCompare 2` removes the additional receiver term;
`r_emitterShadowsCompare 2` removes the new visibility policy. Zero is normal.
Both are live, scene-wide comparisons with no split screen, because source,
receiver and shadow budgets belong to the whole scene.

## Shadows

Model probes trace to source samples through opaque world triangles and
current moving brush, interpolated MD3 and posed Ghoul2 geometry. The receiver
itself is excluded so an anchor inside its own mesh cannot extinguish its
whole light field. Visibility is applied before accumulating SH. It therefore
shades the receiver's diffuse light, with softness approximated by the area
samples and the three spatial probes. It is not a sharp screen-space contact
shadow or a substitute for the existing character self-shadow path.

Moving-caster and ray budgets are independent of light admission. Exhausted
rays explicitly fall back to unshadowed samples; casters beyond their budgets
are omitted. Alpha-tested/translucent/deforming geometry follows the existing
opaque-tracer admission rules. `r_emitterProbeInfo` reports selected sources,
receivers, shadow sources, moving caster/triangle counts, rays and fallbacks.

For selected rectangle sources, a dedicated array pool renders four current
source cubemaps including world and model casters. Existing froxel injection
uses these maps when the corresponding fog source is enabled; fog family
switches keep their original meaning. Submitted rectangles selected by this
pool also share it with existing LTC surface shading. While the new policy is
active it owns rectangle-shadow selection instead of the legacy static LTC
cache, so rejected/tiny/dim/unselected rectangles do not build those old maps.
The pool costs up to 24 face views per selected rectangle per scene. Tube
receiver shadows use the sampled CPU visibility; their existing fog/saber
proxy and reference-shadow controls remain separate.

The new SH term does not light static world surfaces, so it does not by itself
create a new character shadow on a previously unlit floor. Existing direct
LTC world lighting remains separate. Geometry visibility in fog blocks the
light reaching air; receiver visibility blocks the light reaching a model.

## Validation

Production-math/BVH checks, initialized-renderer receiver/collector fixtures,
real-driver model shader permutations and hidden stock-map controls are used.
The recorded results are in [emitter-probes validation](../tools/rend2/emitter-probes-validation.json).
Reproduce the standalone checks with:

```text
g++ -O2 -std=c++11 -I shared/rd-rend2 tools/rend2/test_emitter_probes.cpp shared/rd-rend2/tr_rtbvh.cpp -o test_emitter_probes
python tools/rend2/test_emitter_probes_gl.py
```

In an initialized renderer, `r_emitterProbeTest` runs the actual SH packer,
world/moving visibility, budgets, compare, tube integration, inline-source
movement, waveform state and source-admission fixtures. It restores its test
state. `r_volumetricEmitterTest` retains the existing fog-source regression.

2026-12-08: SP and MP Release builds passed. The initialized fixture passed 29
checks and the existing extractor retained 29 passing checks. Production math
and BVH passed 16 checks; the Intel UHD driver compiled/linked 19 model variants
(including instance layouts and C04/L1 coexistence), passed six numeric SH
checks and four private fog-shadow cases. The stock Ghoul2 receiver A/A control
was pixel exact. Its mean RGB changes were approximately 0.330/0.123/0.032 for
added lighting and 0.216/0.079/0.021 for geometry visibility, over the full HD
frame. Those values are controlled image evidence, not performance results.
The separate stock fog/occluder comparison is subtle and is retained as a
smoke test, not a strong gallery illustration. All recorded game launches were
hidden, exited cleanly and exposed no visible windows.
