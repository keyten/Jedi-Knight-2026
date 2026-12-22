# Prepare an Improv single-player installation

Run from the repository root with Python 3.8+ on Windows. No third-party Python packages are needed. Use a matching build of OpenJK SP with rdsp-rend2_x86_64.dll, rend2_glslc.exe and the runtime DLLs next to the executable. Keep the build and output outside the game installation. Close other SP processes before benchmarking. The graphics driver must support this Rend2 preset.

```powershell
python tools/rend2/prepare_sp.py --exe C:/build/bin/openjk_sp.x86_64.exe --basepath C:/games/OpenJK --config C:/presets/openjk_sp.cfg --output C:/prepared/Improv
```

Use a trusted SP graphics preset with generated normals and bevel enabled, without automatic map or launch commands. The basepath contains the original base directory, PK3s and optional improv directory. The output must be new. There is no input cache argument. To measure a cold engine cache, also check that base and improv do not supply prepared caches as loose files or in PK3s. The installer never purges the global GPU driver cache.

For the tested full preset, allow around 9 GiB of output plus headroom for temporary files, the Windows page file and driver caches. On low-space machines, choose a different volume with ample free space. A low-space abort leaves a checkpoint. Peak temporary disk use depends on memory pressure.

## What happens

1. Hidden SP reads the shipped Improv campaign manifest. It contains names, image flags and program indices, without binaries or source pixels. The installer starts from the local PK3s and builds programs on the target GPU. It loads collision and renderer BSP data, without starting a server, NPCs, game VM or simulation. Enabled bevel atlases, world registration, model draws and driver warmup still run. Static cubemap export is outside this procedure.
2. On a material miss, the installer queues decoding and computes generated diffuse/normal pairs across images on the load pool. One batch holds up to 32 images or 32 MiB of input pixels. Larger single images use row jobs. The decoder queue has a separate memory budget. File operations and GL calls remain on the main thread. The installer also builds roughness maps through the existing renderer path.
3. SP exits to flush its caches. Use `--verify` for a second hidden process that performs real gameplay loads with materials in read mode 1. The verifier checks shader cache use, material reads, invalid files, regeneration, warmup and early frame timings. It compares the set of GLSL cache keys before and after the process to detect even a single new program. If a run adds a program, use a new bake after updating the manifest. A verification retry on the same profile would start with that program cached. Some material probes lack generated outputs, so a nonzero miss count alone is expected. Verification is optional and timed separately.
4. The script prints the command for playing with that home. To use the caches from a separate personal profile, copy only home/improv/cache and home/improv/glslcache to the corresponding empty locations, keep the same graphics preset and pass +set r_preparedMaterials 1. Keep the installer home dedicated to preparation because the tests can create autosaves and logs.

The hidden runs disable sound, mouse, fullscreen and frame caps, use a fixed simulation step and force draw warmup. The source preset is copied back after each process exits. Driver entries are managed by the installed driver. Rebuild for new hardware, changed drivers, shaders or presets.

## Options and recovery

- Use `--maps yavin1b hoth2` for a subset. Omit it for the full 36-map campaign. Shared materials are listed at first use, so a subset includes material records from preceding maps without loading those worlds.
- Use `--full` for a different mod or substantial asset changes. It runs the original full gameplay bake and verification. The offline list targets the recorded Improv graphics preset. Validate a new preset with `--verify` before distribution.
- Repeat the identical command with `--resume` after interruption. The installer validates input paths and file metadata, the preset digest and the map order. It repeats the last checkpointed map for safety. A completed bake skips preparation. Include `--verify` to check it again. Changed input files, loose assets, driver updates or manual cache edits may require a new output directory.
- Use `--verify-only` with the original arguments to benchmark a completed bake. A failure leaves the log beside the checkpoint. A partial bake cannot pass verification.
- `state.json` records the checkpoint, wall time per SP process and final verification status. Each attempt has a separate log. Completed attempts also write a CSV. Verify timings are the post-install results. Offline times measure prepareWorld. Gameplay load times start at the map command and include the warmup. They exclude process startup and the measured frames. All timing columns ending in _ms use milliseconds.

## Refreshing the developer manifest

Build the SP renderer with `REND2_CAPTURE_SP_ASSETS` defined and perform a fresh `--full` run of all maps. Use `python tools/rend2/collect_sp_assets.py C:/prepared/Improv tools/rend2/sp_assets.txt` to extract first-use materials (M), warmup models (D), representative lightall stages (S) and GLSL usage. The collector includes both observed transient refraction variants even if one does not appear in the capture. Rebuild without the capture flag and run a fresh offline bake with `--verify`. Compare prepared files with the instrumented run. Do not distribute the hardware-specific binaries.

Run the tests with `python -B -m unittest discover -s tools/rend2 -p test_prepare_sp.py`.
