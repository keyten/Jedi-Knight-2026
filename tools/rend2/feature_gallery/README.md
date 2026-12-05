# Feature gallery capture

Use a freshly built SP engine, game DLL and renderer from the same checkout.
Run the game through `capture_feature_gallery.py --interactive`: its private
home keeps installed assets unchanged, the window hidden, sound disabled and
mouse input released. Capture native 1920 x 1080 frames.
Use `--binaries <directory>` when the same-checkout build is outside
`build/msvc/Release`; `--installation` selects the read-only asset installation.
Queue camera validation uses the session's recorded asset root, including its
private stock-only directory.

Plan locations first and group the shots by map. Freeze NPCs after loading.
Teleport or use noclip to scout, then disable noclip and land at a nearby
playable position before capturing. Check `viewpos` and
`r_foliageInteractionList`: the feet must be supported and stationary.
Keep teleport destinations clear of NPC and breakable-model bounds:
`setviewpos` telefrags anything overlapping the player's destination box.
Let physics settle at normal time before slowing the clock. A short wait at
`fixedtime 1` does not allow an airborne player to land.

Use `landed: true` queue specs. The queue enables the SP debug controls,
freezes NPCs and uses `god 1` immediately after each map or save load.
Unlike the legacy `god` toggle, `god 1` is idempotent. The resume launcher
also restores this protection before its first wait.

Start each feature from a known set of comparisons. Keep dependencies enabled:
wetness and rain must remain on when comparing puddles or their rings.
Prefer live comparison controls over latched settings and renderer restarts.
For static pairs, capture a repeated before frame and check that background
motion or a different camera pose does not explain the difference. For moving
features, record real frame sequences with `make_pair_gif.py`.

On maps with scrolling scenery, hold `r_captureShaderTime` at a fixed
millisecond value for static pairs. It changes live; use -1 to restore the
game clock before recording animation. Pausing gameplay alone does not hold
the renderer's shader clock. On weather maps such as t1_rail, also use
`r_we outsideshake 0` to disable the stock outdoor camera shake; the
argument-free command retains its original enable behavior.
Keep the live clock for rain-particle animations and stored-wetness drying.
A jump in capture time resets wetness history; for a static instant-wetness
example, use `r_weatherWetnessPersistenceCompare 2` instead.

Review at native size. Reject pairs where the effect is not readable and find
a better supported viewpoint. Prepare exactly ten reviewed features with
`publish_feature_gallery.py`, build the site, compare the mirrored media,
then commit and push the documentation and site together. Keep unrelated
workspace changes out of the commits.

For comparisons that require separate renderer sessions, `still_runtimes` can select the original runtime independently for `before` and `after`. Keep each native capture in its source session; the publication receipt records both paths and hashes. Do not combine unrelated rendering changes in a comparison.
