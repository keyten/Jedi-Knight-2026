# Light field for the fog lamps

Two independent switches for the cost of fixed lamps in the froxel fog. Both are on by default; 0 turns them off. The light field also needs its files (`lightfield/<map>/`), without them all lamps are live.

| cvar | value | effect |
| --- | --- | --- |
| `r_volumetricFogLampLOD` | 2 | A lamp whose half diagonal is under 5 % of its distance takes one sample of phase and shadow in place of four, between 5 % and 10 % the two blend. Closer lamps are unchanged. |
| `r_volumetricFogLightField` | 1 | Fixed lamps come from a grid on disk. Each lamp is computed live only near its own surface. |

## Light field

`tr_lightfield.cpp` is a system of its own; the fog is its first consumer. A consumer needs
`R_LightFieldUpdate`, `RB_LightFieldBind` and `glsl/lightfield_common.glsl`.

**Files.** `lightfield/<map>/index.rlf` and one file per 4x4x4 bricks, a brick is 8x8x8 nodes, nodes are 48
units apart. `r_lightFieldBake [node distance] [darkest brick peak]` writes them in the SP game (cheats and a
loaded map are enough, the GPU is not used). Many maps in one hidden run:

    python tools/rend2/profile_fog_stats.py --installation ... --config ... --binaries ... --output ... \
        --maps hoth2 kor1 mp/ffa3 --bake 48 --bake-only

A brick skips lamps that the PVS hides from it. Far lamps of one group that face the same way are merged (cells of
64 to 512 units, ten cells away), and small lamps beyond 640 units share a shadow ray between 2x2x2 nodes. Against
the plain bake this changed the light of hoth2 by 0.3 % in sum, single nodes by up to 8 % (p1 to p99).

All 59 maps take 473 MB, mostly t1_rail (181 MB, 30 minutes on a busy PC) and t2_rogue (77 MB, 6 minutes); the
others take seconds. The 16 maps whose `mapcfg/<map>.cfg` leaves the volumetric fog on need 263 MB of that.

**At runtime** only the files around the camera are read, on worker threads: a window of 128x128x64 nodes
(6144x6144x3072 units) follows the view. A new map or a teleport waits for its light once.

**Node.** Colour and six lobes, one per axis direction, each with a share of the light and a mean direction. The
fog evaluates a phase function per lobe, so the forward glow stays and lamps that face each other do not cancel.

**Near a lamp** the grid is too coarse. Up to 2-4 node distances from the surface (4 for lamps with a long
reach) the lamp is computed live and blends into the field.

**Blinking lamps** are layers of their own in the bricks. The brightness of their shader is followed live and
the bricks in the window are uploaded again, at most 24 per frame, so a distant blinker may lag a few frames.

**Lamps that can be switched off** (doors, `func_usable`, breakable models) have a flag. Every frame the system
looks whether the entity is in the scene at its place: gone means dark, moved means dark in the field and live
at its new place. Lamps that always move are never in the field.

**Closed doors.** Doors are not walls of the bake. A lamp belongs to a BSP area, and an area cut off by closed
doors is dark.

`r_lightFieldStats` prints the state. A field made with other lamp settings is refused with a warning and all
lamps are live.

## What looks different

- The glow around a tall bright column is rounder: its panels are one direction in a node (`hoth2_yard_field.jpg`).
- Two bright lamps a few degrees apart become one direction as well, and the fog glows between them, where no
  lamp is (`t2_dpred_grid_field.jpg`, `t1_fatal_door_field.jpg`). This is the most visible error. It grows with
  `r_volumetricFogAnisotropy`; the pictures use 0.9.
- The old fog draws a row of bright spots along a long lamp, one for each of its four samples. The field draws an
  even glow (`t2_dpred_door_field.jpg`).
- A cluster of the old fog keeps 32 lamps and drops the rest. The field drops none, so dense rooms can gain
  light, and it is shadowed by the walls where lamps without a shadow map leaked.
- A character does not throw a shadow into the fog from a lamp further away than its live part.
- Emitters of a material that is also a map area light (`r_ltcAutoAreaLights`) are not added a second time.

Only the SP renderer bakes. The MP renderer reads the same files; that was built, not run.

## Measured (640x360, grid 160x90x48, RTX 2060, fog total in ms)

| view | before | one tap | light field | no lamps |
| --- | --- | --- | --- | --- |
| hoth2 yard | 54 | 44 | 26 | 5 |
| hoth2 yard_back | 49 | 30 | 17 | 6 |
| t1_rail lamps | 92-113 | - | 29 | 11 |
| taspir1 gate | 45-57 | - | 22 | 11 |

The lookup of the field costs about 1.7 ms, the rest is the live part of near lamps.

The ranges are repeated reference runs, the GPU was hot. The one tap times of the last two maps, and all times of
vjun3 and t3_hevil, were disturbed by another game and are left out; vjun3 showed no gain from the field.
