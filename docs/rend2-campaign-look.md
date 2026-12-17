# Campaign rendering profiles for Jedi Academy SP

The profiles use stock RBSP data, the rendering gallery and live 640x360
comparisons on an RTX 2060. They cover the 34 non-MP
levels in assets0.pk3. The builder writes a separate archive without modifying the game installation.

## Installation

Run `python tools/rend2/build_campaign_look.py build/maplook` from the repository
root. Place `zz_campaign_look.pk3` in `base` and use matching SP binaries with PK3
mapcfg support and the updated rdsp-rend2 renderer. The archive contains `mapcfg/*.cfg` and
`demo-cfg/campaign/start.cfg`. Remove copies of these campaign profiles
from an earlier loose-file installation if they are still in your search
path. Duplicate paths follow the game's normal search order.
Keep `z_wind_rain.pk3` available in `base`. The campaign profiles for
Vjun 1 and Rail call its `demo-cfg/wind-rain/` scripts on entry.

Map configs in PK3s also work when hosting a game from the MP client.
When joining a remote server, MP reads map configs from loose files.
The engine continues to read startup and saved user configs from loose files.

Put `exec demo-cfg/campaign/start.cfg` at the end of `base/autoexec_sp.cfg` and
start the game with rdsp-rend2. This provisions the water, wetness, SSR and
fog paths before renderer initialization. The starter also selects HDR, fixed
exposure, tone mapping, HDR bloom, GTAO and sunlight mode 1. The level scripts never issue
`vid_restart`. They cannot allocate missing startup resources. Use a separate
home path for testing. Several rendering cvars are archived, including settings
in the existing rain pack. Removing the PK3 alone does not restore them.
Remove the startup line and restore the original profile to revert.

To check the package, run
`python tools/rend2/validate_campaign_look.py build/maplook/zz_campaign_look.pk3 ../OpenJK/build-rend2/base`.
The validator reads the two input archives without modifying them. It checks
the stock map list, water flags, waterfall shaders and shared controls for all
1,156 ordered pairs of levels. This models cfg execution, not saved games.


## Art direction

See `build/maplook/art.html` for the current per-level rationale, screenshots,
settings and exclusions. The earlier `tuning.html` and `report.html` document
previous experiments. Their decisions predate the current package.

The SP renderer exposes r_forceSun and r_forceSunAmbientScale as runtime
controls so normal map loads can select the same light as developer captures.
They do not persist in the saved config. No profile turns on helpUsObi.
The other sun controls and MP cheat flags are unchanged.

* Keep SSR and GTAO on throughout the campaign. The pack leaves the user's
  relief, material and soft particle quality settings alone.
* Use directional shadows on selected daylight exteriors, with softer
  shadows where a map includes dark interiors. Keep storm skies and night
  panoramas. Bypass the cloud passes through Compare. The atmospheric
  perspective pass is only active in selected exterior profiles.
* Use 17³ display-encoded RGB LUTs from luts/campaign. Every map restores
  the grading, exposure, bloom, tone curve, sun, fog and water controls
  it shares with other profiles. A different map may still inherit archived
  settings if it is outside these 34 levels.
* Hoth 2 retains volumetric self-shadowing. Trip keeps density 0.35 and
  baked contribution 0.75. The direct sun contribution in its fog is 0.14.
  Vjun 3 uses local lighting for pressurized steam. Hoth 3 uses bloom 0.07.
* Water choices apply to the whole level, including other bodies of water.
  A BSP water flag alone does not justify a color or wave adjustment.
  The rain profiles still run from the original external archive.

## Reproducing the review

Run the builder first. The capture helper uses a separate home path and
the adjacent OpenJK/build-rend2 installation for stock assets. Use a clean
output directory per run, so loose trial LUTs cannot shadow packaged LUTs.

```
python tools/rend2/capture_campaign_art.py build/campaign-art
python tools/rend2/capture_campaign_art.py build/art-final t2_trip taspir2 t3_rift t3_hevil t3_bounty vjun2 yavin2 t1_danger --final
python tools/rend2/capture_campaign_art.py build/art-normal t1_danger t2_rogue t1_rail t1_danger --normal
python tools/rend2/report_campaign_art.py
```

The first run uses devmap to place cameras. The final pass only moves the
camera and reads the map profile. The normal pass uses map and logs cvars
without camera commands. Review the actual screenshots for occlusion and
scripted camera changes. The CSV measures mean absolute RGB differences
at 640×360. Motion and loading transitions affect the numbers. They do
not measure artistic merit or predict performance at playing resolution.
