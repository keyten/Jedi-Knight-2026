# Prepare an Improv single-player installation

Run from the repository root with Python 3.8+ on Windows. No third-party Python packages are needed. Use a matching build of OpenJK SP with rdsp-rend2_x86_64.dll, rend2_glslc.exe and the runtime DLLs next to the executable. Keep the build and output outside the game installation. Close other SP processes before benchmarking. The graphics driver must support this Rend2 preset.

```powershell
python tools/rend2/prepare_sp.py --exe C:/build/bin/openjk_sp.x86_64.exe --basepath C:/games/OpenJK --config C:/presets/openjk_sp.cfg --output C:/prepared/Improv
```

Use a trusted SP graphics preset with generated normals and bevel enabled, without automatic map or launch commands. The basepath contains the original base directory, PK3s and optional improv directory. The output must be new. There is no input cache argument. To measure a cold engine cache, also check that base and improv do not supply prepared caches as loose files or in PK3s. The installer never purges the global GPU driver cache.

For the tested full preset, allow around 9 GiB of output plus headroom for temporary files, the Windows page file and driver caches. On low-space machines, choose a different volume with ample free space. A low-space abort leaves a checkpoint. Peak temporary disk use depends on memory pressure.

## What happens

1. The installer copies the preset into an isolated home and starts hidden SP. The renderer builds generated diffuse/normal pairs and roughness maps in mode 2, creates enabled bevel atlases and caches linked programs. It runs the normal pre-game draw warmup and opening frames of every map. Authored textures remain in the game assets. Static cubemap export is outside this procedure.
2. SP exits to flush its caches. A fresh hidden process uses the same home with prepared materials in read mode 1. Every level must complete and submit warmup draws. The verifier checks the program cache, material reads, integrity errors, regeneration and early frame timings. Some material probes lack generated outputs, so a nonzero miss count alone is expected.
3. The script prints the command for playing with that home. To use the caches from a separate personal profile, copy only home/improv/cache and home/improv/glslcache to the corresponding empty locations, keep the same graphics preset and pass +set r_preparedMaterials 1. Keep the installer home dedicated to preparation because the tests can create autosaves and logs.

The hidden runs disable sound, mouse, fullscreen and frame caps, use a fixed simulation step and force draw warmup. The source preset is copied back after each process exits. Driver entries are managed by the installed driver. Rebuild for new hardware, changed drivers, shaders or presets.

## Options and recovery

- Use `--maps yavin1b hoth2` for a subset. Omit it for the full 36-map campaign.
- Repeat the identical command with `--resume` after interruption. The installer validates input paths and file metadata, the preset digest and the map order. It repeats the last checkpointed map for safety. On a completed bake it repeats verification. Changed input files, loose assets, driver updates or manual cache edits may require a new output directory.
- Use `--verify-only` with the original arguments to benchmark a completed bake. A failure leaves the log beside the checkpoint. A partial bake cannot pass verification.
- `state.json` records the checkpoint, wall time per SP process and final verification status. Each attempt has a separate log. Completed attempts also write a CSV. Verify timings are the post-install results. Load times start at the map command and include the warmup. They exclude process startup and the measured frames. All timing columns ending in _ms use milliseconds.

Run the tests with `python -B -m unittest discover -s tools/rend2 -p test_prepare_sp.py`.
