# River foam and waterfall aeration

`r_waterFlux` controls wave-aligned surface foam and waterfall aeration from `0` to `1`. It defaults to `0` and can be changed in game. The southern waterfall on stock `yavin1b` is a reference scene.

Start with modern water and waterfalls enabled. These are existing latched settings. The foam and velocity fields add transport detail when enabled.

```cfg
r_waterSurface 1
r_waterfall 1
r_waterfallImpact 1
r_waterInteraction 1
r_waterFoamField 1
r_waterFlow 1
r_waterFlowField 1
r_waterFlowImpact 1
r_waterSolidBanks 1
r_waterFoamShoreline 1
r_waterFoamResolution 128
vid_restart
r_waterFlux 1
```

The foam film follows water height and slope. A shared shader evaluates raised ridges with opposing slopes in the water interaction field. Those ridges deposit fresh foam into the existing concentration field, which transports it with the current. In the impact plume, transmission depends on concentration, air density and viewing angle. The strongest resolved impact supplies the plume footprint for each pool.

For a river with legacy-derived flow and a resolved waterfall contact strip, the renderer estimates a downstream speed of up to 65% of the sheet speed. It only increases flow, by at most 35%. Impact energy and `r_waterFlux` weight the increase. Multiple sheets use the largest correction. Explicit velocities and still pools keep their original speeds. `r_waterFlowSpeed` remains the global multiplier. With the solid-bank mask disabled, bank bursts arrive more frequently and deposit more foam as the correction increases. This is a visual estimate, since the map supplies no discharge measurement.

On flowing water, thin residual foam decays more slowly than dense froth. The advection pass limits its sharpening correction to the local concentration range. The surface material uses the flow phases to move broken patches of bubbles over those crests.

`r_waterSolidBanks 1` is independent of the live flux slider and requires a map reload after `vid_restart`. It defaults to zero. At load time, solid collision samples and the waterline intersections of opaque static world triangles clip the wave, current and foam grids. The wave stencil mirrors height at dry neighbours and dissipates part of the motion. Shore foam responds to squared vertical velocity. The flow field adds approximate paired eddies in sheltered pockets with wet paths on both sides. These are stationary velocity patterns. Small features remain limited by grid spacing and moving objects do not update this mask.

To isolate a reflected wave on `yavin1b`, disable `r_waterFlow`, `r_waterFlowImpact` and `r_waterfallImpact`, then use `r_waterInteractionDebug 3`, `setviewpos 830 -4115 400 212 65` and `r_waterImpulse 9 74`. Red indicates positive displacement and blue indicates a trough. Compare both settings of `r_waterSolidBanks` with the same camera.

With `r_waterSolidBanks 0` and `r_waterFlowImpact 1`, the first active frame samples the current at the waterline and traces ahead into solid banks and rocks. Each flow field caches up to 32 separated impacts until the field is rebuilt. A burst at a bank pushes a wave back into the channel and deposits a short arc of foam. `r_waterFoamShoreline` scales this direct deposit. The existing solver can also generate foam on the reflected wave. Use `r_waterFoamDebug 1` to inspect concentration, and `r_waterFoamDebug 6` for active crests. On `yavin1b`, try `setviewpos 910 -4070 293 212 45` after letting the current run for several seconds.

For isolated, automatically classified medium and small waterfalls, the renderer samples ten positions along the bottom of the BSP sheet and projects them onto wet pool triangles. A travelling pressure pattern follows the sheet speed. Each pulse depresses the pool at the contact and pushes an outward crest through the existing interaction solver. The same phase controls the froth at the bottom of the sheet. Pressure and entrained air share a source. Foam itself adds no energy to the water. The discharge is an approximation because the map supplies geometry and speed only.

Two wider pressure impulses under the left and right halves of the curtain produce longer waves. The interaction solver propagates those fronts alongside the short impact ripples.

The pool receives a continuous deposit along that contact. The flow field advects it and produces secondary foam under compression and shear. A uniform current only transports existing foam. The strongest isolated impact in a pool also sheds two counter-rotating eddies. These are analytic velocity profiles carried downstream at different speeds. The foam field samples that velocity during advection. The fine material pattern uses the same eddy positions to twist elongated bands into curls smaller than a foam texel. This approximation does not change gameplay currents or simulate a three-dimensional vortex. The grouped heavy spillways on `t3_hevil` retain their own turnover geometry, fan sources and lighting. Explicit emitter positions retain their authored footprint. A fall without a reliable bottom edge uses the previous impact footprint.

Half of the 120 existing slots per resolved curtain carry rolling volumes on the water surface. The remaining slots can launch only during an active pressure pulse on a raised crest at the contact. A transform-feedback pass keeps position, momentum and lifetime across frames. Each airborne volume opens into three irregular pieces that inherit its motion. The local current carries them as they settle and dissolve. Rolling volumes follow the resolved interaction height over the receiving plane. The draw tests each volume against scene depth.

From inside the receiving pool, the same impact releases rising micro-bubbles. Their horizontal transport slows with depth. They fade near the interface and are clipped to the liquid brush.

For an A/B on `yavin1b`, enable `r_waterFlux 1` to warm up the foam below the southern waterfall. Use a low side view and keep the camera fixed while toggling `r_waterFlux`. Watch the foam with time running to see a group split, fall and drift. `r_waterFoamDebug 6` shows the strength of the active crests. `r_waterSurfaceDebug 8` shows transmission through the bubble plume.
