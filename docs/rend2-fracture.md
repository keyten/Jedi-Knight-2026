# rend2: physical fracture (`r_fracture`)

Opt-in replacement for the stock "spawn N random chunk models" destruction of
`func_breakable`, `misc_model_breakable` and `func_glass`. With `r_fracture 0`
(default) nothing changes: the renderer refuses every fracture event and the
cgame spawns the stock chunks exactly as before.

## What it does

When a breakable dies, cgame hands the renderer the entity (model, transform,
material, impact point/direction/speed, blast radius). The renderer:

1. **Gathers the source mesh** – brush model surfaces (faces, triangle soups,
   patches) or MD3 frame 0 of a misc_model, up to 2048 triangles.
2. **Splits it into connected pieces** (union-find with a vertex weld) and builds
   a convex hull per piece from triangle planes that have the whole piece behind
   them, plus the AABB and the 26-DOP diagonal planes (support planes over the
  piece's vertices), so a non-convex model does not keep empty box corners that
  would become solid slabs of interior cap.
3. **Voronoi-fractures** each hull by clipping it with bisector planes of seed
   points. Seeds come from the material:
   - stone / concrete / plaster: volume seeds biased toward the impact
     (finer near the hit, coarse far away);
   - wood: same, but in an anisotropic squeezed space along the longest axis
     (grain factor 0.28), so cells become splinters;
   - glass: radial + concentric pattern around the impact point;
   - metal / plastic: fewer cells plus a dent pushed into the skin around the hit.
4. **Skins the cells** – the original triangles are clipped into each cell
   (UVs, normals, tangents, shader kept); the cut faces get interior caps that
   reuse the piece's shader with planar UVs.
5. **Simulates rigid fragments** – mass, centroid and full inertia tensor from
   the polyhedron; initial velocity from impact + blast; gravity from
   `g_gravity`; world contacts via traces of up to 10 farthest-point hull
   samples; restitution and Coulomb friction per material; fragment-fragment
   contacts as inscribed spheres (`r_fractureSelfCollision`); sleeping; blasts
   wake and push existing debris; fragments sink and vanish after their lifetime
   (tiny crumbs live 6 s).
6. **Draws** one runtime MD3 model per break (`*fractureN`, pooled), each
   fragment being an entity that draws only its own index ranges, so all normal
   rend2 lighting/shadow paths apply. Shaders that would need a lightmap fall
   back to an implicit diffuse shader instead of rendering full-bright.

Impacts (fragment hitting the ground hard enough) are reported back to cgame via
`GetFractureImpacts`, which plays the material's debris sounds.

## Materials

Resolved from the breakable's `material` key (stock `MAT_*` mapping) and, with
`r_fractureMaterial 1`, from the shader's semantic surface material.

| material | pattern | density / restitution / friction notes |
|---|---|---|
| stone, concrete, plaster | impact-biased volume | heavy, low bounce |
| wood | grain-squeezed splinters | light, more bounce |
| metal | few cells + dent | heavy, high friction |
| glass | radial + rings | thin shards, bounces |
| plastic | few cells + dent | light |

## Cvars and commands

| cvar | default | |
|---|---|---|
| `r_fracture` | 0 | master switch (archive) |
| `r_fractureDetail` | 1 | cell count multiplier 0.25–4 |
| `r_fractureMaxPieces` | 160 | global live fragment budget |
| `r_fractureLifetime` | 25 | seconds before fragments sink |
| `r_fractureMaterial` | 1 | use shader surface material |
| `r_fractureSelfCollision` | 1 | fragment-fragment contacts |
| `r_fractureDebug` | 0 | cheat: hulls / contacts |
| `r_fractureCompare` | 0 | standard compare cvar |

Commands:
- `r_fractureInfo` – live breaks/fragments, last break cost; with `r_fractureDebug 1`
  also every fragment (position, speed, spin, mass, age, asleep).
- `r_fractureClear` – drop all fragments.
- `r_fractureTest [material] [*N] [here]` – fracture a brush model of the last
  scene (the nearest breakable one in front of the camera, or `*N`) using its
  entity origin/axis. `here` moves the copy in front of the camera so its pieces
  fall on the floor in view. `r_fractureTest list` prints the scene's breakable
  brush models (center, size, distance). The game still draws the brush itself.
- `r_fractureProp <model or *N> [material] [distance]` – place a model on the
  floor in front of the camera (drawn by the renderer, no game entity);
  `r_fractureProp pane [shader] [width] [height]` places a 2-unit glass pane
  (default `textures/common/glass` 64x80) facing the camera;
  `r_fractureProp break` breaks it with a blow from the camera,
  `r_fractureProp clear` removes it. Used for the documentation captures.

## Engine / game API and compatibility

- Renderer export `GetRefFractureAPI` (`refFractureExport_t`:
  `AddFractureEvent`, `GetFractureImpacts`). Optional: older renderers do not
  have it.
- SP: client loads it and sets ROM cvar `cl_rendererFracture`; cgame syscalls
  `CG_R_ADDFRACTUREEVENT` / `CG_R_GETFRACTUREIMPACTS` (appended to the enum).
- MP: `trap->ext.R_AddFractureEvent/R_GetFractureImpacts`, only called when
  `cl_rendererFracture` is set (older engines end the import table earlier).
- Fracture happens only on death, never on pain: SP passes `breakOwner` to
  `CG_Chunks`; MP sends it in `EV_DEBRIS` `generic1` (older cgames ignore it).
  `misc_model_breakable` fractures only when it vanishes (no damage model).
- Every failure path returns false and the stock chunks run.
- Only an entity the client was drawing fractures: a hidden (`EF_NODRAW`,
  `SVF_NOCLIENT`) scripted breakable keeps the stock path, otherwise its
  invisible model would shower visible pieces.

## Collisions

The simulation is the renderer's own; the engine only answers traces. SP
traces the server world (`CONTENTS_SOLID`: world and solid entities such as
doors and movers), MP traces the world only (`CM_BoxTrace`). Players and NPCs
(`CONTENTS_BODY`) are not hit: pieces fall through them, and pieces never hurt
or push anything (they are client-only).

## Files

- `shared/rd-rend2/tr_fracture_geom.h` – convex clipping, Voronoi cells, mass
  properties, skin clipping (header-only, tested on CPU).
- `shared/rd-rend2/tr_fracture.cpp` – gathering, fracturing, simulation, draw.
- `tools/rend2/fracture_geom/test_fracture_geom.cpp` – CPU test (volumes tile,
  skin area kept, box inertia, splinter anisotropy, contacts on hull).

## Status

- CPU geometry test passes 24/24.
- Builds (MSVC, SP + MP renderer, games, cgames, engines).
- Hidden SP run on vjun2 (2026-12-05, NVIDIA), `r_fractureTest <mat> *116 here`:
  stone block 27 fragments / 1037 triangles in 5–7 ms (one-time CPU), wood 16
  splinters in 3 ms, glass 56 shards in 12 ms; pieces textured and lit, fall,
  tumble and pile up on the floor; 26 of 27 asleep about 2 s after landing.
  Pieces that fall below the world bounds are removed at once.
- Not yet tried: the real cgame path (shooting a `func_breakable` / glass in a
  level), MP, impact sounds, explosions waking debris.

## Tuning notes

- Resting contacts are point impulses; a slow body in contact gets an extra
  damping (|v| < 20, |w| < 2) and small jitter only pauses the sleep timer
  instead of resetting it. Without that, piles trembled for tens of seconds.
- Fragment-fragment sphere contacts push apart softly (0.5 unit slop, 20 % per
  step); a full push every step fought the ground contacts.
