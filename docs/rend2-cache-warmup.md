# Warming up the caches

A new renderer build, a new driver or a new profile starts with empty caches, and the first load of a level then
takes minutes. `tools/rend2/warm_caches.py` fills them in advance:

```
python tools/rend2/warm_caches.py            # every SP map of the installed release
python tools/rend2/warm_caches.py --maps yavin1 yavin1b
python tools/rend2/warm_caches.py --list     # show the plan only
```

It needs Python 3.8 on Windows, no packages. Close the game first: the script refuses to run next to a game that
writes to the same profile.

## Why it runs the game

There is no way around the game's own code. The cache keys are hashes of what the renderer builds from the shader
sources, the materials of the map and the config, and program binaries come only from the graphics driver. The
script starts the installed exe with a hidden window, no sound and no mouse, at a low priority. The profile is
temporary: a copy of the player's config, and junctions to the real cache folders. So the caches land where the
game looks for them, while saves and settings stay as they are.

## What is filled

| Cache | Content | Valid until |
|---|---|---|
| `glslcache/rend2_sp.bin` | linked GLSL programs ([shader cache](rend2-shader-cache.md)) | shader sources, latched cvars or the driver change |
| `glslcache/rend2_sp_used.txt` | permutations built at startup | grows only |
| `cache/bevel/*.bnc` | bevel normal atlas of a map ([bevel normals](rend2-bevel-normals.md)) | map, `r_bevelRadius` or `r_bevelAtlasScale` change |
| `cache/r2m`, `cache/r2prepared` | converted materials ([material cache](rend2-material-ddc.md)), when enabled in the config | source images change |
| `shadowcache/` | sun shadow pages, only with `r_sunShadowCache 3`, for the places drawn | map or sun change |
| driver cache | draw states, `DRIVER WARMUP` on the loading screen | the driver decides |

Baked data that ships in pk3 files (light field, cubemaps, light scenes) is not a cache and is not touched.

## Notes

- Run it again after installing a renderer build with changed shaders. Unchanged programs are kept.
- After a driver update use `--rebuild`. Without it the script stops as soon as the game reports another GPU or
  driver, and puts the old program cache back.
- It can be stopped with Ctrl+C and started again. Maps that are ready load in seconds.
- `--verify` loads every map a second time and lists the programs that were still compiled.
- A map that crashes is tried twice, then skipped and reported with its log.
- A warning at the end tells when the programs come close to `r_shaderProgramCacheMaxMB`: over that limit the game
  drops the oldest ones.
- Programs of effects that appear only later on a map can still be compiled during the game.
