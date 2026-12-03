# Feature gallery capture

Use a freshly built SP engine, game DLL and renderer from the same checkout.
Run the game through `capture_feature_gallery.py --interactive`: its private
home keeps installed assets unchanged, the window hidden, sound disabled and
mouse input released. Capture native 1920 x 1080 frames.

Plan locations first and group the shots by map. Freeze NPCs after loading.
Teleport or use noclip to scout, then disable noclip and land at a nearby
playable position before capturing. Check `viewpos` and
`r_foliageInteractionList`: the feet must be supported and stationary.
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

Review at native size. Reject pairs where the effect is not readable and find
a better supported viewpoint. Prepare exactly ten reviewed features with
`publish_feature_gallery.py`, build the site, compare the mirrored media,
then commit and push the documentation and site together. Keep unrelated
workspace changes out of the commits.
