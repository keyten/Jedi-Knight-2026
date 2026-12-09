# Jedi Academy 2026 — website

Static page for the project, served by GitHub Pages from the root of this `gh-pages` branch.

Last synchronized with the rendering reference through `e66ac2634` (2026-12-08). The existing layout, modal behavior and FX media are retained. Particle comparisons are controlled stock-texture fixtures from the smoke validation report. The material-fog card includes seven controlled stock-source before/after pairs, with capture settings and provenance in the rendering reference.

The live material-light receiver card documents `r_emitterLightProbes`, independent selective shadows, all source/receiver/visibility budgets, moving-door and posed-model updates, baked-light overlap and SH limitations. Its three images reuse the existing controlled t1_danger validation captures; no new screenshots were taken for this publication.

## Feature cards

The graphics and Force power cards and their modal windows are generated. The graphics part follows
the project's `docs/rendering-features/*.md`: one card per `##` section, and the modal shows the
section as written in the docs. Cards are grouped by player-facing `SECTIONS` (lighting, materials,
characters, effects, fog and sky, weather, water, vegetation, image, under the hood), each split into
subgroups; a subgroup takes its cards from one doc page.

- `tools/cards.py` — the sections, subgroups and cards with a one-line summary and the cvar for each,
  the `REND2` (original Rend2 feature) and `MOD` (for mod authors) badges, sections left out,
  screenshots and videos (`MEDIA`), and the Force power cards.
- `tools/build.py` — reads the docs from the project checkout, writes `assets/features.js` and fills
  the cards into `index.html` between the `<!-- cards:... -->` markers. Links between features open
  the matching modal; other doc links go to GitHub.

After the docs change, rebuild:

```bash
python tools/build.py ../OpenJK-rend2/docs
```

It stops if a section listed in `cards.py` no longer exists, and lists doc sections that have no card yet.

Screenshots and videos go to `assets/media/` and are listed in `MEDIA` by card id
(see the top of `tools/cards.py`). Cards without media show empty slots. A still image named
`<name>-before.jpg` directly followed by `<name>-after.jpg` is shown as one before/after picture with a
draggable divider; GIFs and videos are shown as they are. The modal pages through the cards with the
arrow buttons, the left/right keys and a swipe.

A card can be linked directly: `index.html#f/reflections/screen-space-reflections-ssr`.

## Local preview

```bash
python -m http.server 8000
```

The foliage SSS card documents `r_foliageSSS` (default off) and includes three
corrected sunlit yavin1b before/after sliders: grass, fern leaves and tree
leaves. `r_forceSun 1` and +2.5 EV are identical in both controls. Every off/repeat
pair is pixel exact. Diagnostic subject masks confirm changes on grass and
ferns themselves; the old fern pair mostly changed its background. Settings,
hashes and masks are in the project capture receipt under
`tools/rend2/feature_gallery/sessions/foliage-sss/validation.json`.
