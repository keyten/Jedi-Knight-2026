# LTC saber range

Run `exec saber-range.cfg` from a game search path, then `vid_restart`.
The preset enables Forward+, LTC, a line source and hybrid saber shadows.
It also sets the compatibility radiance scale to 4. Physical PBR continues
to use `r_ltcSaberLuminance` in cd/m².

The archived, latched `r_ltcSaberRange` is shared by SP and MP. Set it to
0 together with `r_ltcSaberGrid 0` and run `vid_restart` for the original range, shader selection and history
rules. Restore `r_ltcSaberIntensityScale 1` separately if using the preset
with otherwise default settings. Other preset switches keep their values.

Positive values use the renderer's existing range limits (minimum 16,
maximum 2048 world units for this cvar). The distance is measured from
the closest point on the LTC ribbon. The existing solid-angle integral
sets brightness and the smooth window `max(0, 1 - (d/r)^4)^2` reaches
zero with zero slope. Blade geometry still changes as the blade extends.
The point-light fallback keeps its original range.

With LTC enabled this mode keeps lit lightall shaders per pixel, including
when both normal and specular maps are disabled. Unlit and additive passes
remain unchanged. Hybrid shadows (`r_ltcSaberShadows 2`, `r_dlightMode 2`,
depth prepass and enough texture units) use the larger endpoint motion to
reduce history and blend toward the filtered shadow cube. Fast motion and
receivers beyond the bounding sphere can skip the screen ray.

## Character fill

`r_ltcSaberGrid` is independently latched and archived. It defaults to
0 and accepts fractional strengths up to 4. The preset uses 1. This
adds a soft ambient approximation to Ghoul2 light-grid samples. It uses
the same blade radiance as the line source and interpolates between three
heights before ambient occlusion. The baked BSP grid stays unchanged.
Direct highlights and directional shadows still come from LTC.

Each nearby blade can require three collision traces per model. Each
sample tests the closest point on the blade against solid collision
geometry. MP uses the static collision world. Thin objects without solid
collision, partial occlusion and changes in visibility between sample
heights may produce leaks or abrupt changes. This is an artistic fill,
not a simulation of bounced light. Reconstructed SH, grid debug views,
fullbright and light amplification goggles bypass the overlay.

## Checking the scene

In SP load `devmap t1_danger`, enable cheats, set `fixedtime 16` and
`d_npcfreeze 1`, then use god, notarget, noclip and a blue saber.
Spawn a stormtrooper at the first camera position with
`setviewpos -352 -1490 860 270 0` and `npc spawn stormtrooper`.
Move to `setviewpos -315 -1475 860 270 0`, use third person with
`cg_thirdPersonRange 100` and `cg_thirdPersonAngle 10`.

Compare 0, 180, 240 and 350 after separate restarts. Check the left wall,
the back of the armor and the floor while the blade spins. Use
`r_ltcShadowStats` to verify a proxy cube and a screen channel. For a
stationary control, freeze gameplay and FX before changing the intensity
scale between 0 and 4. Measure frame intervals with
`r_sunShadowBenchmark 360` after warmup, outside screenshot capture.
