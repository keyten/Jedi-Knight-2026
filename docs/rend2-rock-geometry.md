# Natural rock geometry in Rend2

`r_rockGeometry 1` refines the static BSP surfaces listed in the optional
`render/rock_geometry.txt` file. Use one lower-case shader name per line. Empty
lines and lines starting with `//` are accepted. Restart the renderer after
changing the setting or installing a package containing the list.

The renderer matches position-welded edges across eligible opaque surfaces.
It subdivides convex creases and bends both sides with the same edge curve.
Closed corners are pulled inward. Open and non-manifold edges keep their line,
and corners touching unselected surfaces keep their position. Base UVs,
lightmap UVs, vertex colours and baked light direction are interpolated for the
new vertices. The usual world VBO path rebuilds tangents and uses the mesh for
depth, lighting and world-mesh shadows at every distance. Bounds are expanded
before leaf merging. Gameplay uses the original BSP collision. Brush movers,
patches and standalone models are outside the geometry pass.

Pack height in the alpha of a Rend2 `_nh` companion or supply a `heightMap`.
The renderer can run geometry with either `r_reliefMapping 2` (SSDM) or
`r_reliefMapping 4` (SPOM). SSDM also accepts single-stage vertex-lit static
BSP in this implementation. SPOM needs planar groups and retains the ordinary
POM fallback where the refined pieces cannot form a valid shell. Layered rock
shaders can still use the geometric contour through the regular material path.

The local asset pack is built against the stock Jedi Academy maps and the PBR
packages installed in the test environment. Its manifest lists generated and
existing maps individually. Install the pack in `GameData/base` and use
`exec stock-rock-ssdm` or `exec stock-rock-spom` to enable the corresponding
settings. The SPOM preset sets its shell range to 1800 world units.
