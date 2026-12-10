# PBR and emissive decals in Rend2

Install `zz_stock_pbr_decals.pk3` in the active game directory, for example `GameData/base`. In the console, run `seta r_pbrDecals 1`, then `vid_restart`. Rend2 defaults to `r_pbrDecals 0`. Set it back to `0` and restart the renderer to restore the original materials. Enable `r_normalMapping` and `r_specularMapping` to see the authored normals and GGX response.

The PBR path reuses the original stage's alpha, blend, texture coordinates, lightmap and animation. Runtime polygon marks supply a normal and tangent frame to the lighting shaders. Double-multiply marks such as scratches, grime and faction emblems retain the original filter color and contribute a coverage-weighted specular response. Translucent materials that rely on per-stage fog use the stock fog shading for those draws. Emissive stages feed both scene color and the glow buffer.

## Material files

Rend2 reads `shaders/*.decal` during renderer initialization. Entries match a shader name and a diffuse image name, ignoring case and file extensions. Each operation takes one line. A double slash begins a comment.

```text
textures/example/label textures/example/label pbr 0.68 0.00 0.04 - 0.0
textures/example/label textures/example/label emission textures/example/label_mask 0.35
textures/example/label textures/example/label_blink source 1.25
```

- `pbr` takes perceptual roughness, metalness, dielectric F0, a normal map or `-`, and normal strength. A dash retains the stage's existing normal input.
- `emission` adds a separate color mask with a linear intensity to an opaque or alpha-blended stage.
- `source` sets the linear gain of an existing additive pass, preserving its texture, animation, color generators and blend function.

## Stock Jedi Academy pack

The catalog covers 57 BSPs and the shader scripts, projected FX and mark assets resolved from the Steam `assets0.pk3` through `assets3.pk3`. The reviewed material table assigns PBR or emission to 97 names, including 70 referenced by stock maps. The remaining 55 candidates are 14 supporting texture layers, 13 special-purpose shaders or blend cases, and 28 definitions whose source artwork is absent from the stock archives.

The profile table retains stock stages and uses two generated micro-normal textures. Emission uses stock masks or the existing additive layers. Shadows, water effects, and reflection overlays keep their original behavior. The PK3 contains only the profile table and generated normal maps. It relies on the game installation for all stock artwork.

See `tools/rend2/stock_decals/catalog.tsv` for the disposition of every candidate. Run `python tools/rend2/stock_decals/build_pk3.py` to rebuild the PK3 from the checked-in profiles.
