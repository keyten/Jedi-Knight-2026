# Prime the local OpenGL driver cache for SP

On Windows, run this offline after preparing the Improv materials and program
cache. Use a matching SP build, driver, GPU and graphics preset. Close other SP
instances first. A concurrent process may get a different driver cache.
The tool leaves the normal pre-game warmup in place.

```powershell
python tools/rend2/prime_sp_driver.py --exe C:/build/bin/openjk_sp.x86_64.exe --basepath C:/games/OpenJK --profile C:/prepared/P0-SP --config C:/profiles/improv/openjk_sp.cfg --output C:/bench/run01 --maps yavin1b hoth2 taspir1 --verify
```

Omit `--maps` for the 36-map campaign. Use a new output path every time.
Keep the build, including its DLLs, outside the game installation. The source
profile supplies `improv/glslcache`, `improv/cache/r2prepared` and any
`improv/cache/bevel` files. Use a trusted config without startup commands.
Each pass gets a private fs_homepath, copies the config and selected bevel
files, and reads the remaining caches via fs_cdpath. Allow about 1.5 GiB
per campaign pass for bevel files plus space for logs, saves and cache writes.

The hidden SP process loads each level and renders its opening frames with
a fixed simulation step, sound and mouse input disabled. Exit is required
so the driver can persist its own data. The driver controls retention.
Its cache is local, separate from the OpenJK binary cache and may need to
be primed again after changing the driver, shaders or settings. This run
covers the states used at load and in opening views, not every scene.

With `--verify` a second process repeats the sequence from the same inputs.
Inspect `prime/timings.csv` and `verify/timings.csv`. Both passes must finish
with matching view and surface counts. Timing differences are reported for
inspection, with no fixed pass threshold. The first pass can already be warm.
The tool never clears driver data.

- `warm_ms` measures the pre-game driver draws, included in `load_ms`.
- `load_ms` measures local map registration, excluding process startup.
- `first_ms`, `second_ms` and `worst_ms` cover frames after registration.
  The timing record containing registration itself is excluded.
- `samples` counts measured frames. The engine can process more than one
  wait command step per frame.

For a meaningful comparison use the same map order. To measure a particular
map as a first load, supply just that map. Check qconsole.log for program
cache hits and the actual GPU and driver in use.
