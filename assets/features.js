window.FEATURES = {
 "lighting/ambient-occlusion-gtao": {
  "group": "Lighting, shadows and reflections · Shading and bounced light",
  "title": "Ambient occlusion (GTAO)",
  "cvar": "r_aoMode",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Ambient occlusion (GTAO)",
    "html": "<p>Darkens corners, wall joints, the ground under feet and crates, and small recesses, so objects look grounded instead of evenly lit. The map's baked lighting already has some of this, but it can't follow moving characters or props. GTAO is a more accurate replacement for Rend2's original SSAO, with fewer halos.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium.</p>\n<ul><li><code>r_aoMode -1</code> — <strong>-1</strong> follow the original <code>r_ssao</code> setting (off unless <code>r_ssao 1</code>). <strong>0</strong> off. <strong>1</strong> original SSAO. <strong>2</strong> GTAO. Turning it on from off needs <code>vid_restart</code>.</li><li><code>r_gtaoQuality 2</code> — 0 low, 1 medium, 2 high, 3 ultra.</li><li><code>r_gtaoRadius 32</code> — how far an object reaches to darken its surroundings, in world units (a player is about 64 tall).</li><li><code>r_gtaoPower 1.5</code> — strength; higher is darker.</li></ul>\n<p><strong>Compare:</strong> <code>r_aoCompare</code> — 1 split screen (left the original AO: Rend2's SSAO with <code>r_ssao 1</code>, none with <code>r_ssao 0</code>), 2 the original AO.</p>\n<div class=\"how\"><h3>How it works</h3><p>For each pixel the shader looks around in the depth image to estimate how much of the surrounding sky of light is blocked by nearby geometry. It only knows what is on screen, so occlusion from objects just outside the view is missing. GTAO darkens only indirect light (ambient light, the indirect share of baked light and reflections), not direct sun or lamps, as in reality.</p></div>\n<ul><li><code>r_gtaoHalfRes 1</code> <em>(restart)</em> — compute at half resolution; 0 full resolution, sharper and slower.</li><li><code>r_gtaoFalloff 0.6</code> — how quickly occlusion fades toward the radius.</li><li><code>r_gtaoThickness 0.2</code> — treat objects as thin, so things in front of a wall don't darken it as much (fewer dark halos around characters).</li><li><code>r_gtaoDenoise 2</code> — smoothing passes, 0–3.</li><li><code>r_gtaoBentNormals 1</code> — also tilt ambient light toward the open direction; 0 off, up to 1 full.</li><li><code>r_aoApply -1</code> — <strong>-1</strong> automatic. <strong>0</strong> original: darken ambient light and reflections. <strong>1</strong> physically based: darken only indirect light.</li><li><code>r_aoMultiBounce 1</code> — bright surfaces keep more light in creases, as light bounces inside them.</li><li><code>r_aoLightmapFraction 0.5</code> — share of baked lighting treated as indirect and therefore darkened by AO.</li><li><code>r_aoSpecOcclusion -1</code> — how AO darkens reflections: <strong>-1</strong> automatic, <strong>0</strong> plain AO, <strong>1</strong> from AO, roughness and view angle, <strong>2</strong> from the bent-normal cone.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_aoDebug 1..12</code> — original SSAO, raw / denoised GTAO, normals, depth, contact shadows, cascade shadows, sun visibility, ambient visibility, final AO, bent normals, reflection occlusion.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-ambient-occlusion.md\" target=\"_blank\" rel=\"noopener\">rend2-ambient-occlusion.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/ambient-occlusion-gtao-before.jpg",
    "caption": "Before: Ambient occlusion disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/ambient-occlusion-gtao-after.jpg",
    "caption": "After: GTAO enabled (yavin1b)"
   }
  ]
 },
 "lighting/bounced-light-ssgi": {
  "group": "Lighting, shadows and reflections · Shading and bounced light",
  "title": "Bounced light (SSGI)",
  "cvar": "r_ssgi",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Bounced light (SSGI)",
    "html": "<p>A saber or explosion near a wall lights the wall — and with this, the wall also throws a weaker, colored glow onto the floor and characters next to it. Glowing materials can light their surroundings the same way. The map's own baked lighting already contains bounced light, so by default only dynamic lights and glowing surfaces bounce. Works best with <code>r_hdr 1</code>; without it bright sources are clipped.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium to heavy.</p>\n<ul><li><code>r_ssgi 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_ssgiIntensity 1</code> — strength of the bounce.</li><li><code>r_ssgiQuality 1</code> — 0 low, 1 medium, 2 high, 3 ultra.</li><li><code>r_ssgiSource 0</code> — what bounces: <strong>0</strong> dynamic lights and glowing materials, <strong>1</strong> glowing materials only, <strong>2</strong> everything, including baked lighting (experimental: baked bounce is counted twice).</li></ul>\n<p><strong>Compare:</strong> <code>r_ssgiCompare</code> — 1 split screen (no bounce left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>For each pixel the shader traces a few short rays through the on-screen depth image and picks up the light of the surfaces they hit. It only sees what is on screen, and the noisy result is averaged over several frames and smoothed.</p></div>\n<ul><li><code>r_ssgiMaxDistance 256</code> — how far light bounces, in world units.</li><li><code>r_ssgiEmissiveScale 1</code> — strength of materials with their own glow maps as sources.</li><li><code>r_ssgiGlowScale 0</code> — strength of stock glow layers (and <a href=\"#f/lighting/glowing-surfaces\">auto-emissive</a>) as sources; 0 ignores them.</li><li><code>r_ssgiRays 0</code>, <code>r_ssgiSteps 0</code> — rays per pixel and steps per ray; 0 takes them from the quality.</li><li><code>r_ssgiThickness 12</code> — assumed thickness of surfaces on screen.</li><li><code>r_ssgiTemporal 1</code>, <code>r_ssgiHistoryWeight 0.9</code> — averaging over frames and how much history to keep.</li><li><code>r_ssgiDenoise -1</code> — smoothing passes 0–4; -1 from the quality.</li><li><code>r_ssgiHalfRes -1</code> — trace at half resolution: -1 from the quality, 0 full, 1 half (applied at <code>vid_restart</code>).</li><li><code>r_ssgiHiZ -1</code> — faster hierarchical tracing: -1 from the quality, 0 off, 1 on.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_ssgiDebug 1..10</code> — hit mask, hit distance, raw / averaged / smoothed GI, history weight, dynamic and glow sources, final light, receiver color.</li><li><code>r_ssgiFreezeHistory 1</code> — stop updating the frame history.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-ssgi.md\" target=\"_blank\" rel=\"noopener\">rend2-ssgi.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/bounced-light-ssgi-before.jpg",
    "caption": "Before: Dynamic direct lighting without SSGI (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/bounced-light-ssgi-after.jpg",
    "caption": "After: Screen-space light bounced onto the adjacent floor (t3_stamp) Three test point lights; SSGI source 0, intensity 2, distance 128, thickness 4. The diagnostic below isolates indirect light."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/bounced-light-ssgi-indirect-light.jpg",
    "caption": "Indirect diffuse light only (SSGI debug 6); lamp sprites remain visible."
   }
  ]
 },
 "lighting/many-dynamic-lights-forward": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Many dynamic lights (Forward+)",
  "cvar": "r_forwardPlus",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Many dynamic lights (Forward+)",
    "html": "<p>Rend2 allows at most 32 dynamic lights per frame — sabers, blaster bolts, explosions, muzzle flashes. In big fights the extra lights are simply dropped. Forward+ raises the limit to 256 and makes every pixel check only the lights that actually reach it. <a href=\"#f/lighting/lamp-shaped-lights-ltc\">Lamp-shaped lights</a> and <a href=\"#f/lighting/saber-light-along-the-blade\">blade-shaped saber light</a> need it.</p>\n<p class=\"cost\"><strong>Cost:</strong> light; it can be faster than the original in busy scenes.</p>\n<ul><li><code>r_forwardPlus 0</code> — 1 on.</li><li><code>r_forwardPlusMaxShadowLights 4</code> — with dynamic-light shadows (<code>r_dlightMode 2</code>, see <a href=\"#f/shadows/dynamic-light-shadows\">Shadows</a>), how many of the strongest lights cast them.</li></ul>\n<p><strong>Compare:</strong> <code>r_forwardPlusCompare 2</code> — the original 32-light path. No split screen: one frame uses one light path (and the picture only differs with more than 32 lights).</p>\n<div class=\"how\"><h3>How it works</h3><p>The view is split into screen tiles and depth slices (clusters). Each frame every light is added to the clusters it touches, and each pixel loops only over its cluster's list.</p></div>\n<ul><li><code>r_forwardPlusTileSize 64</code> — tile size in pixels.</li><li><code>r_forwardPlusSlices 16</code> — depth slices.</li><li><code>r_forwardPlusNearSlice 48</code> — depth covered by the first slice.</li><li><code>r_forwardPlusMaxLightsPerCluster 64</code> — lights kept per cluster; the least important ones are dropped.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_forwardPlusDebug 1..9</code> <em>(restart)</em> — tiles, slices, clusters, lights per cluster, overflow, shadowed and unshadowed lights, light spheres, one light (<code>r_forwardPlusDebugLight &lt;index&gt;</code>).</li><li><code>r_forwardPlusStats</code> — print cluster statistics.</li><li><code>r_forwardPlusBenchmark [frames]</code> — time the lighting path.</li><li><code>r_forwardPlusSpawnTestLights &lt;count&gt; [spread]</code> — spawn test lights.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-forward-plus.md\" target=\"_blank\" rel=\"noopener\">rend2-forward-plus.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/many-dynamic-lights-forward-before.jpg",
    "caption": "Before: Legacy path limited to 32 dynamic lights (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/many-dynamic-lights-forward-after.jpg",
    "caption": "After: Forward+ keeps the complete test-light set (t3_stamp) Controlled fixture: 64 stationary colored test lights, spread 512; exposure -1."
   }
  ]
 },
 "lighting/lamp-shaped-lights-ltc": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Lamp-shaped lights (LTC)",
  "cvar": "r_ltcAreaLights",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Lamp-shaped lights (LTC)",
    "html": "<p>A dynamic light in JKA is a point. Real lamps have size and shape: a long ceiling strip should leave a long highlight on a glossy floor, not a round spot. Area lights give lights a rectangle or line shape. On stock maps, glowing lamp surfaces are detected automatically and turned into rectangle lights that add only highlights, since the lightmap already has their light. Needs <code>r_forwardPlus 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium where many shaped lights overlap.</p>\n<ul><li><code>r_ltcAreaLights 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_ltcAutoAreaLights 1</code> — find lamps on maps without a light file: <strong>0</strong> off, <strong>1</strong> clear lamp shapes, <strong>2</strong> also doubtful ones (more lamps, more mistakes). Applied at map load.</li><li><code>r_ltcIntensityScale 1</code> — brightness of map area lights. In <a href=\"#f/fog/lamps-lighting-the-fog\">fog</a>, enable <code>r_volumetricAreaLights 1</code> to let the same lamps light the air.</li><li><code>r_ltcStaticShadows 0</code> — shadows of map area lights: <strong>0</strong> off, <strong>1</strong> world shadows (cached), <strong>2</strong> also characters near up to four lights.</li></ul>\n<p><strong>Compare:</strong> <code>r_ltcAreaLightsCompare</code> — 1 split screen (no map area lights left), 2 off (sabers fall back to their point light).</p>\n<p class=\"mod\"><strong>Mod authors:</strong> a map's own <code>maps/&lt;map&gt;.arealights.json</code> replaces auto-detection. A warm rectangle lamp:</p>\n<pre><code>{&quot;lights&quot;:[{&quot;type&quot;:&quot;rect&quot;,&quot;center&quot;:[0,0,128],&quot;right&quot;:[1,0,0],&quot;up&quot;:[0,1,0],\n&quot;halfWidth&quot;:64,&quot;halfHeight&quot;:8,&quot;color&quot;:[1,0.85,0.7],&quot;intensity&quot;:4,&quot;mode&quot;:&quot;static_specular&quot;}]}</code></pre>\n<p>A line light uses <code>start</code>, <code>end</code> and <code>radius</code>. <code>static_specular</code> adds only highlights over the baked light; <code>static_full</code> and <code>dynamic</code> also light surfaces. <code>r_ltcExtractLights</code> writes the auto-detected lamps to <code>maps/&lt;map&gt;.arealights.generated.json</code> as a starting point.</p>\n<div class=\"how\"><h3>How it works</h3><p>LTC (linearly transformed cosines) computes the light from a whole polygon exactly in one step, instead of summing many point lights, so there is no quality setting.</p></div>\n<ul><li><code>r_ltcMaxLights 64</code> — map lights used per scene, most important first.</li><li><code>r_ltcStaticDiffuse 0</code> — 1: auto-detected and <code>static_specular</code> lamps also light surfaces, although the lightmap usually contains that light already.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_ltcDebug 1..14</code> <em>(restart)</em> — specular/diffuse, light source, cluster counts, bounds, outlines, axes, strongest light, shadow and saber views. <code>r_ltcDebugLight &lt;id&gt;</code> picks the highlighted light; -1 the nearest.</li><li><code>r_ltcList</code>, <code>r_ltcNearest</code> — list loaded lights / print the nearest.</li><li><code>r_ltcReloadLights</code> — reload the light file or rerun detection.</li><li><code>r_ltcShadowStats</code> — shadow selection and cache statistics.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-ltc-area-lights.md\" target=\"_blank\" rel=\"noopener\">rend2-ltc-area-lights.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/lamp-shaped-lights-ltc-before.jpg",
    "caption": "Before: Authored rectangular area light disabled (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/lamp-shaped-lights-ltc-after.jpg",
    "caption": "After: Warm rectangular light illuminates the floor (t3_stamp) Authored two-sided rectangle, half size 80 x 12, intensity 12, static_full; static shadows disabled. Adds diffuse light over the stock lightmap."
   }
  ]
 },
 "lighting/saber-light-along-the-blade": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Saber light along the blade",
  "cvar": "r_ltcSaberAreaLights",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Saber light along the blade",
    "html": "<p>The saber light normally comes from one point at the middle of the blade, so floors and walls get a round spot. With this, the whole blade lights its surroundings: a long, even glow along the floor and long reflections in armor. Works with stock sabers. Needs <code>r_forwardPlus 1</code> and <code>r_ltcAreaLights 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium near lit surfaces.</p>\n<ul><li><code>r_ltcSaberAreaLights 0</code> — <strong>0</strong> point light (original). <strong>1</strong> blade-shaped light on surfaces and in fog. <strong>2</strong> blade-shaped light on surfaces, point light with shadow in fog.</li><li><code>r_ltcSaberShadows -1</code> — saber shadows: <strong>-1</strong> from a point at the blade middle (original), <strong>0</strong> off, <strong>1</strong> stretched along the blade, <strong>2</strong> plus screen-space blade visibility, <strong>3</strong> precise three-point shadows for up to two sabers (slow).</li><li><code>r_ltcSaberIntensityScale 1</code> — brightness.</li><li><code>r_ltcSaberLuminance 40000</code> — blade brightness in nits with <code>r_pbrPhysical 1</code>.</li></ul>\n<p><strong>Compare:</strong> <code>r_ltcSaberCompare 2</code> — the original point light. No split screen: a saber gives the frame either its blade light or its point light.</p>"
   }
  ],
  "media": []
 },
 "lighting/glowing-surfaces": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Glowing surfaces",
  "cvar": "r_autoEmissive",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Glowing surfaces",
    "html": "<p>Stock lamps, screens, lava and control panels are drawn with \"glow\" layers that the newer features don't see as light. This option marks them as light-emitting surfaces, so HDR <a href=\"#f/post-processing/bloom\">bloom</a>, <a href=\"#f/lighting/bounced-light-ssgi\">bounced light</a> and <a href=\"#f/lighting/lamp-shaped-lights-ltc\">area lights</a> can use them.</p>\n<p class=\"cost\"><strong>Cost:</strong> light, on glowing surfaces only.</p>\n<ul><li><code>r_autoEmissive 0</code> — 1 on.</li></ul>\n<p><strong>Compare:</strong> <code>r_autoEmissiveCompare 2</code> — glow layers as plain added color. No split screen: a layer is drawn one way or the other for the whole surface.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> give a stage its own glow map; black parts don't glow.</p>\n<pre><code>emissiveMap textures/example/panel_e\nemissiveColor 1 0.25 0.05\nemissiveScale 4</code></pre>\n<p><code>emissiveMap</code> is the glow image, <code>emissiveColor</code> tints it, <code>emissiveScale</code> sets brightness (or <code>emissiveNits</code> for real units with <code>r_pbrPhysical 1</code>).</p>\n<div class=\"how\"><h3>How it works</h3><p>Shader stages with the legacy <code>glow</code> keyword, and standalone unlit additive stages, are exported as emission instead of plain added color. Emission is a brightness of its own, added after lighting and shadows, and written to the bloom buffer.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_emissiveDebug 1..3</code> — where the emission comes from, its brightness in false color, and classification confidence.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-emissive-materials.md\" target=\"_blank\" rel=\"noopener\">rend2-emissive-materials.md</a>.</p>"
   }
  ],
  "media": []
 },
 "lighting/material-lights-on-characters-and-moving-objects": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Material lights on characters and moving objects",
  "cvar": "r_emitterLightProbes",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Material lights on characters and moving objects",
    "html": "<p>Glow surfaces, animated signs, emitting models and scene area lights can add directional diffuse light to characters and moving objects through three live L1 SH receiver probes. Moving doors and animated emission update every scene. This is separate from the fog source switches and works with the original lightgrid or the prepared reflected-light path.</p>\n<p class=\"cost\"><strong>Cost:</strong> potentially heavy CPU source sampling and visibility; selected rectangle shadow maps also add render views. Both switches default to <strong>0</strong> and require <code>vid_restart</code>.</p>\n<ul><li><code>r_emitterLightProbes 0</code> — additional model and lightmapped-mover SH lighting.</li><li><code>r_emitterShadows 0</code> — geometry visibility for selected sources, including their enabled fog contribution.</li><li><code>r_emitterProbeMaxLights 64</code>, <code>r_emitterProbeMaxEntities 128</code>, <code>r_emitterProbeSamples 16</code> — source, receiver and integration limits.</li><li><code>r_emitterShadowMaxLights 4</code> — shadow-source budget. Area, intensity and area × intensity must each pass their own floor: <code>r_emitterShadowMinArea 256</code>, <code>r_emitterShadowMinIntensity 0.05</code>, <code>r_emitterShadowMinPower 64</code>.</li></ul>\n<p><strong>Compare:</strong> <code>r_emitterLightProbesCompare</code> and <code>r_emitterShadowsCompare</code>: 0 normal, 2 disabled; scene-wide, without split screen. Gains and budgets are live. Sharp per-pixel self-shadowing and new static-world diffuse lighting are outside the receiver-probe path. Historical baked light is retained, so this opt-in addition is not an energy-equivalent rebake.</p>\n<p>Enable both paths with:</p>\n<pre><code>set r_emitterLightProbes 1\nset r_emitterShadows 1\nvid_restart</code></pre>\n<div class=\"how\"><h3>How it works</h3><p>Each selected object has three moving light probes at lower, middle and upper body height. The renderer integrates the emitting area into L1 spherical harmonics (SH), then blends these directional light samples across the model. These are additional live receiver probes, separate from the map's baked lightgrid. No map recompilation is needed. <code>r_entityLightProbes</code> changes how the original grid is evaluated; <code>r_lightReconEntities</code> reads the prepared reflected-light field. Neither must be enabled for this direct shader-light contribution. SSGI, IBL and glowing-smoke relighting are not enabled by it.</p></div>\n<p>Glow/emissive stages, animated frames and UVs, tint, extra stages, compiler surfacelight hints, emitting MD3/Ghoul2 models, moving brush doors, BSP patches and intrinsic additive emission are included. Reflections and lighting-driven highlights are not inferred as emission. Submitted rectangle and line/tube area lights also contribute when their existing source path is enabled. Source transforms, shader time, interpolated MD3 frames and current skeletal poses are updated every scene.</p>\n<h4>Limits and brightness</h4>\n<ul><li><code>r_emitterProbeDistance 2048</code> — source/receiver selection distance and material-light influence cap, in map units.</li><li><code>r_emitterProbeScale 1</code> — extra model diffuse brightness; does not change baked light or fog.</li><li><code>r_emitterProbeMaxTriangles 32768</code> — source triangle-stage budget.</li><li><code>r_emitterProbeCompilerScale 0.001</code> — conversion of legacy compiler brightness to relative scene radiance.</li><li><code>r_emitterShadowMaxRays 32768</code> — visibility-ray budget per scene.</li><li><code>r_emitterShadowMaxCasters 128</code>, <code>r_emitterShadowMaxTriangles 65536</code> — moving-occluder budgets.</li></ul>\n<p>Light priority uses area times luminance divided by distance squared. Shadow admission requires all three thresholds, then a free shadow-source slot. Area means the fitted emitting shape, not an exact bright-texel count; intensity is measured before the model gain. Budgets and gains change live and are saved.</p>\n<h4>Shadow behavior</h4>\n<p>Probe rays test opaque world geometry and moving doors, MD3 models and posed characters before light enters SH. A receiver does not block its own probes. The result is soft diffuse occlusion across three body samples. Exhausted ray budgets fall back to unshadowed samples; excess moving casters are omitted. Alpha/translucent/deforming geometry follows the existing opaque-tracer limitations.</p>\n<p>Selected rectangles also render four source cubemaps with world and model occluders, refreshed each scene, for enabled fog contributions and submitted LTC surface lights. This replaces legacy rectangle-shadow selection while active: a rectangle rejected by the new thresholds does not obtain a legacy shadow map. Up to 24 shadow-face views per selected rectangle can be expensive. Tube receivers use probe-ray visibility; tube/saber fog keeps its existing proxy/reference shadow controls. The SH path adds no new static-floor diffuse light and therefore cannot create a new sharp character shadow on that floor by itself.</p>\n<p>Submitted area-light diffuse is counted once on selected SH receivers, while LTC specular stays active. Historical light baked into the map cannot be uniquely subtracted; extra shader illumination can overlap it. Video textures and unsupported camera-facing/text deforms retain the existing extraction limitations.</p>\n<h4>Debug</h4>\n<ul><li><code>r_emitterProbeInfo</code> — selected lights/receivers, shadow sources, moving geometry, ray counts and fallbacks.</li><li><code>r_emitterProbeTest</code> — initialized-renderer checks for the collector, receiver probes, movement, visibility, budgets and comparisons.</li></ul>\n<p>Configuration, independent limits, shadow behavior and validation: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-emitter-light-probes.md\" target=\"_blank\" rel=\"noopener\">rend2-emitter-light-probes.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/material-probes-character-before.jpg",
    "caption": "Before: original model lighting. Existing controlled t1_danger capture, fixed first-person camera, one stationary stormtrooper; fog, SSGI, IBL, sun and LTC surface lights disabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/material-probes-character-after.jpg",
    "caption": "After: shader light through L1 SH receiver probes with geometry visibility. Same frozen scene; one source/shadow slot, model gain 4, r_emitterLightProbesCompare 2 to 0. Showcase settings, not defaults; before/repeat is pixel exact."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/material-probes-character-no-shadow.jpg",
    "caption": "Diagnostic: the same additional SH light with geometry visibility disabled using r_emitterShadowsCompare 2. Reused validation image; no new capture for this publication."
   }
  ]
 },
 "lighting/spot-lights-mod-authors": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Spot lights",
  "cvar": "r_spotLights",
  "rend2": "",
  "mod": true,
  "sections": [
   {
    "title": "Spot lights",
    "html": "<p>Flashlight-like cones instead of lights that shine in every direction. Stock effects have no cones; a mod adds them in EFX files. Cones can cast shadows (<code>r_dlightMode 2</code>) and show a beam in <a href=\"#topic-fog\">volumetric fog</a>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light; shadows and fog beams medium.</p>\n<ul><li><code>r_spotLights 0</code> — 1 on; 0 draws authored spots as ordinary point lights.</li><li><code>r_spotLightShadows 1</code> — 0 no spot shadows.</li></ul>\n<p><strong>Compare:</strong> <code>r_spotLightsCompare 2</code> — spots as point lights. No split screen: a spot's shadow is a cone or a cube for the whole frame.</p>\n<p>Add a <code>spot</code> block inside an EFX <code>Light</code>; its size and color still set range and color:</p>\n<pre><code>spot\n{\n    innerAngle 16\n    outerAngle 26\n    direction 1 0 0\n    shadows 1\n}</code></pre>\n<h4>Debug</h4>\n<ul><li><code>r_spotLightDebug 1..4</code> — cones, shadow frustums, surfaces lit by spots only, fog lit by spots only.</li><li><code>r_spot add|attach|spin|noshadow|list|clear</code> — place test spots.</li><li><code>fxplay &lt;efx&gt; [distance|muzzle]</code> — play an EFX for testing (developer).</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-spot-lights.md\" target=\"_blank\" rel=\"noopener\">rend2-spot-lights.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/spot-lights-mod-authors-before.jpg",
    "caption": "Before: Test light rendered as a point light (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/spot-lights-mod-authors-after.jpg",
    "caption": "After: The same test light restricted to a cone (t2_rogue) Authored test spotlight, not a stock map light: range 512, outer/inner angles 32/22 degrees, white. Placed at the player camera before moving to this supported viewpoint."
   }
  ]
 },
 "lighting/projected-patterns-mod-authors": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Projected patterns",
  "cvar": "r_spotLightCookies",
  "rend2": "",
  "mod": true,
  "sections": [
   {
    "title": "Projected patterns",
    "html": "<p>A spot light can project an image — a grate, a window frame, colored glass — onto walls and through fog. Needs an authored spot.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_spotLightCookies 0</code> — <strong>0</strong> off, <strong>1</strong> pattern brightness only, <strong>2</strong> in color.</li></ul>\n<p><strong>Compare:</strong> <code>r_spotLightCookiesCompare</code> — 1 split screen (no pattern left, also in fog), 2 off.</p>\n<p>Inside the EFX <code>spot</code> block add <code>cookie textures/imperial/grate02</code>; <code>cookieRoll &lt;degrees&gt;</code> rotates it.</p>\n<h4>Debug</h4>\n<ul><li><code>r_spotLightCookieDebug 1..3</code> — projected coordinates, pattern, pattern × shadow.</li><li><code>r_spot cookie &lt;index&gt; &lt;image|none&gt;</code> — put a pattern on a test spot.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/projected-patterns-mod-authors-before.jpg",
    "caption": "Before: Plain spotlight (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/lighting/projected-patterns-mod-authors-after.jpg",
    "caption": "After: Four-pane window pattern projected onto the floor (t2_rogue) Authored demonstration, not a stock map effect. Range 512, outer/inner angles 30/24 degrees, white light, color cookie mode 2. The simple window mask is included in the capture fixtures."
   }
  ]
 },
 "lighting/physical-light-units": {
  "group": "Lighting, shadows and reflections · Light sources",
  "title": "Physical light units",
  "cvar": "r_pbrPhysical",
  "rend2": "",
  "mod": true,
  "sections": [
   {
    "title": "Physical light units",
    "html": "<p>Mostly for mod authors. Normally every light, the sun and glowing surfaces use the game's own unrelated brightness scales. This mode puts them on one real-world scale (lux, candela, nits), so authored lights and materials can be given real values. Stock content is converted to keep its look, but the image can change a little. Leave it at 0 if you only play stock content.</p>\n<ul><li><code>r_pbrPhysical 0</code> <em>(restart)</em> — 1 physical units.</li></ul>\n<p>No compare cvar: every light is converted when the map loads.</p>\n<div class=\"how\"><h3>How it works</h3><p>Game distances are converted to metres and legacy light values to physical units around a reference brightness, then scaled to the renderer's internal range. These are calibration settings; they don't recover the real brightness of the lamps the original mappers imagined.</p></div>\n<ul><li><code>r_pbrWorldUnitsPerMeter 33.333333</code> <em>(restart)</em> — game units per metre, used for light falloff and emitter size.</li><li><code>r_pbrLegacyReference 1</code> <em>(restart)</em> — reference brightness for converting legacy lights.</li><li><code>r_pbrPhysicalToScene 0.0001</code> <em>(restart)</em> — physical units to internal brightness.</li><li><code>r_pbrSunIlluminance 0</code> — sun brightness in lux; 0 converts the map's own sun.</li><li><code>r_emissiveLegacyNits 1000</code> <em>(restart)</em> — nits labelled for a legacy <code>emissiveScale 1</code> in debug views.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_pbrInfo</code> — print the calibration.</li><li><code>r_pbrLight</code> — inspect or test calibrated lights; run without arguments for syntax.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-physical-pbr.md\" target=\"_blank\" rel=\"noopener\">rend2-physical-pbr.md</a>.</p>"
   }
  ],
  "media": []
 },
 "shadows/sun-shadows": {
  "group": "Lighting, shadows and reflections · Shadows",
  "title": "Sun shadows",
  "cvar": "r_forceSun",
  "rend2": "Rend2's sun shadows; this build adds the stable soft mode and r_forceSun on stock maps.",
  "mod": false,
  "sections": [
   {
    "title": "Sun shadows",
    "html": "<p>Characters, props and the world cast realtime sun shadows that move with them. Shadows are sharp where an object touches the ground and soften with distance, like real sunlight, and they no longer crawl and flicker when the camera moves.</p>\n<p><em>Original Rend2 feature, improved here:</em> <code>r_sunShadowMode 0</code> keeps Rend2's own sun shadows, mode 1 is this build's stable soft shadows.</p>\n<p class=\"req\"><strong>Stock maps don't get realtime sun shadows by default.</strong> Rend2 only draws them on maps whose sky shader has the Rend2 keyword <code>q3gl2_sun</code>, and stock JKA maps don't. <code>r_forceSun 1</code> turns them on with the map's own sun direction. Many other features use the sun too — character sun lighting, sun light in fog, atmosphere, clouds — and need the same.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; wide, high-quality soft shadows can be heavy.</p>\n<ul><li><code>r_forceSun 0</code> — 1 realtime sun on maps without <code>q3gl2_sun</code>. (2 is a test mode: the sun circles the sky.)</li><li><code>r_forceSunAmbientScale 0.5</code> — with <code>r_forceSun</code>: brightness left in shadow; 0 black shadows, 1 no shadows.</li><li><code>r_sunShadowMode 0</code> <em>(restart)</em> — <strong>0</strong> Rend2's original shadows, <strong>1</strong> the improved ones described here. Everything below in this section needs 1.</li><li><code>r_shadowPCSS 1</code> — soft shadows that harden near contact; 0 uniformly soft edges.</li><li><code>r_shadowPCSSQuality 1</code> — 0 low, 1 high, 2 ultra.</li><li><code>r_sunShadowAlphaCasters 1</code> <em>(restart)</em> — leaves, grates, grass and other see-through textures cast shadows with holes, not solid blocks.</li><li><code>r_sunShadowCache 1</code> <em>(restart)</em> — reuse static world shadows instead of redrawing them every frame: <strong>0</strong> off, <strong>1</strong> exact reuse (default), <strong>2</strong> scrolling cache, <strong>3</strong> scrolling cache with saved pages. 2 and 3 are experimental.</li></ul>\n<p><strong>Compare:</strong> <code>r_shadowPCSSCompare</code> — 1 split screen (uniformly soft edges left), 2 uniformly soft edges. The improved shadows themselves have no compare cvar: the two kinds use different shadow maps, so only <code>vid_restart</code> switches <code>r_sunShadowMode</code>.</p>\n<div class=\"how\"><h3>How it works</h3><p>The sun's view is rendered into several shadow maps (cascades), each covering a larger area farther from the camera. Their position is snapped so the shadow texels don't swim, and neighbouring cascades are blended. PCSS (percentage-closer soft shadows) finds how far each shadowed point is from its blocker and widens the blur accordingly.</p></div>\n<ul><li><code>r_shadowSunAngularDiameter 0.53</code> — apparent size of the sun in degrees; larger gives softer shadows.</li><li><code>r_shadowPCSSMaxPenumbra 32</code> — upper limit of the softness, in world units.</li><li><code>r_shadowCascadeBlend 0.10</code> — width of the blend between cascades.</li><li><code>r_forceSunLightScale 1.0</code>, <code>r_forceSunMapLightScale 1.0</code> — with <code>r_forceSun</code>: sun and lightmap brightness.</li></ul>\n<p>Bias settings fix two opposite artifacts: dark speckles on lit surfaces (\"acne\") when too low, and shadows detached from their objects (\"peter-panning\") when too high.</p>\n<ul><li><code>r_shadowDepthBias 0.15</code> — constant offset, in world units.</li><li><code>r_shadowNormalBias 0.75</code> — offset along the surface normal, in shadow-map texels.</li><li><code>r_shadowSlopeBias 1.0</code> — extra offset on surfaces at a steep angle to the sun.</li><li><code>r_shadowReceiverBiasClamp 4.0</code> — limit on that slope correction.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_shadowDebug 1..13</code> — cascades, depth, filtering, blockers, penumbra, PCSS, contact, final, bias, point shadows, character receivers, model sun split, character layers.</li><li><code>r_sunShadowVerify 1</code> — compare cached sun shadows with a full redraw on the next frame; 2 every frame (slow).</li><li><code>r_sunShadowBenchmark &lt;frames&gt;</code> — time that many frames without debug readbacks.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-shadows2.md\" target=\"_blank\" rel=\"noopener\">rend2-shadows2.md</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-sun-shadow-cache-validation.md\" target=\"_blank\" rel=\"noopener\">cache validation</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/sun-shadows-before.jpg",
    "caption": "Before: Stock baked lighting, realtime sun disabled (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/sun-shadows-after.jpg",
    "caption": "After: Realtime sunlight and landing-gear shadows (vjun1)"
   }
  ]
 },
 "shadows/character-sun-shadows": {
  "group": "Lighting, shadows and reflections · Shadows",
  "title": "Character sun shadows",
  "cvar": "r_sunShadowModelLayer",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Character sun shadows",
    "html": "<p>A soft shadow that suits a building makes a character's shadow look blurry and detached, and broad scenery shadows wash out a character's own contact shadow. Characters and other models can be drawn into a separate sharp shadow layer and combined with the softer scenery shadows. Needs <code>r_sunShadowMode 1</code>.</p>\n<ul><li><code>r_sunShadowModelLayer 0</code> <em>(restart)</em> — <strong>0</strong> one shared shadow. <strong>1</strong> a separate sharp layer for models (characters, NPCs, MD3 props). <strong>2</strong> the older variant: harder edges where character shadows meet scenery.</li><li><code>r_shadowCasterLod 0</code> — 1: characters cast shadows with the same detail level you see. By default the shadow uses the detail level for its own distance, which can make it look simpler than the model.</li></ul>\n<p><strong>Compare:</strong> <code>r_sunShadowModelLayerCompare 2</code> — one shared shadow. No split screen: a model is drawn into one shadow map or the other.</p>\n<h4>Debug</h4>\n<ul><li><code>r_shadowDebug 11</code>, <code>12</code>, <code>13</code> — character receivers and casters, sun on characters (<code>r_entitySunLight</code>), model layer.</li><li><code>r_shadowCasterStats 1</code> — print character shadow casters and their detail levels once per second.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-character-shadows.md\" target=\"_blank\" rel=\"noopener\">rend2-character-shadows.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/character-sun-shadows-before.jpg",
    "caption": "Before: Kyle and the scenery share a soft sun shadow map. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/character-sun-shadows-after.jpg",
    "caption": "After: Kyle casts a sharper shadow in the separate model layer. Follow the shadow directly below the boots. The demonstration uses an 8-degree test sun and FOV 45."
   }
  ]
 },
 "shadows/contact-shadows": {
  "group": "Lighting, shadows and reflections · Shadows",
  "title": "Contact shadows",
  "cvar": "r_contactShadows",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Contact shadows",
    "html": "<p>Adds small sun shadows where the shadow maps are too coarse: under feet, behind small props, in carved detail. Needs realtime sun (see above).</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_contactShadows 0</code> — 1 on. Turning it on from off needs <code>vid_restart</code>.</li><li><code>r_contactShadowLength 16</code> — how far a contact shadow reaches, in world units.</li><li><code>r_contactShadowStrength 0.85</code> — darkness.</li><li><code>r_contactShadowSoft 0</code> — 1 softer edges.</li></ul>\n<p><strong>Compare:</strong> <code>r_contactShadowsCompare</code> — 1 split screen (none left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>For each pixel the shader steps a short way toward the sun through the on-screen depth image and checks whether something is in front. It can't see objects outside the screen.</p></div>\n<ul><li><code>r_contactShadowSteps 12</code> — steps per ray.</li><li><code>r_contactShadowThickness 6</code> — assumed thickness of what blocks the ray.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_aoDebug 6</code> — contact shadows only.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/contact-shadows-before.jpg",
    "caption": "Before: Soft shadow map around Kyle’s boots. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/contact-shadows-after.jpg",
    "caption": "After: Screen-space contact darkens the boot-to-snow junction. Look along the edges of both soles. Contact length 32, strength 1, FOV 30."
   }
  ]
 },
 "shadows/dynamic-light-shadows": {
  "group": "Lighting, shadows and reflections · Shadows",
  "title": "Dynamic light shadows",
  "cvar": "r_dlightMode",
  "rend2": "Rend2's point-light shadows; this build adds caches and faster submission.",
  "mod": false,
  "sections": [
   {
    "title": "Dynamic light shadows",
    "html": "<p>Sabers, explosions and other dynamic lights can cast realtime shadows.</p>\n<p><em>Original Rend2 feature:</em> this build adds the caches and faster submission below; several features here build on it.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium to heavy, depending on how many lights cast shadows.</p>\n<ul><li><code>r_dlightMode 1</code> <em>(restart)</em> — 2 dynamic lights cast shadows. With <a href=\"#f/lighting/many-dynamic-lights-forward\">Forward+</a>, <code>r_forwardPlusMaxShadowLights</code> limits how many.</li><li><code>r_dlightShadowBias 0</code> — 1 a more consistent offset, with less shadow acne and fewer detached shadows.</li></ul>\n<p>The scene-walk and layered-submission optimizations below are enabled by default. Both point-shadow caches remain opt-in after fresh exact-depth checks reported unresolved differences. Their capability checks retain the per-face/full-redraw fallback. Switch them directly; none needs a restart. A saved explicit 0 in an existing config is preserved. See the <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-optimization-defaults.md\" target=\"_blank\" rel=\"noopener\">2026-11-23 audit</a> for coverage and limitations:</p>\n<ul><li><code>r_shadowCache 0</code> — 1: reuse a light's shadow while nothing in it changes; 2 compares one frame with a full redraw.</li><li><code>r_shadowStaticCache 0</code> — 1: keep the static world part and redraw only moving objects over it. Needs OpenGL 4.3 or <code>ARB_copy_image</code>.</li><li><code>r_shadowSinglePass 1</code> — 1: walk the scene once per light instead of once per cube face.</li><li><code>r_shadowLayered 1</code> — 1: share submission and a layered target across cube faces where supported. The geometry is still drawn once per covered face.</li></ul>\n<div class=\"how\"><h3>How it works</h3><p>Each shadowed light renders the scene into a cube of six depth images. The caches above skip redrawing parts that haven't changed.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_shadowDebug 10</code> — point-light shadow visibility.</li><li><code>r_shadowCache 2</code>, <code>r_shadowStaticCache 2</code> — compare full-slot reuse or static-world split with a full redraw in the same scene (slow). Both reset to 1 after the check; set them back to 0 to return to the default.</li><li><code>r_shadowVerify 1</code> — draw every cube both ways on the next frame and print differences.</li><li><code>r_shadowStats 1</code> — CPU cost of shadow and camera views, once per second.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/dynamic-light-shadows-before.jpg",
    "caption": "Before: Three fixed test point lights cast light across the snow with a shadow budget of zero. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/shadows/dynamic-light-shadows-after.jpg",
    "caption": "After: The same lights cast Kyle’s shadow across the snow. The point lights stay fixed. Forward+ shadow budget 0 and 4, with dynamic-light mode 2 in both frames."
   }
  ]
 },
 "shadows/ray-traced-shadows": {
  "group": "Lighting, shadows and reflections · Shadows",
  "title": "Ray traced shadows",
  "cvar": "r_sunShadowMode 2",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Ray traced shadows",
    "html": "<p>Sun and selected dynamic lights can trace the scene's real triangles for shadow edges, including rigid props and skinned characters. This is a software BVH tracer using OpenGL shaders; it does not need an RTX card. Shadow maps still cover fog, water and unsupported casters. Enable realtime sun first for sun shadows (<code>r_forceSun 1</code> on stock maps).</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy; depends on resolution, scene complexity, character count and traced lights.</p>\n<ul><li><code>r_sunShadowMode 0</code> <em>(restart)</em> — 2 ray traced sun; 1 is the stabilized shadow-map mode above.</li><li><code>r_dlightMode 1</code> <em>(restart)</em> — 3 ray traced dynamic-light shadows; unselected lights retain shadow cubes.</li><li><code>r_rtShadowsSoft 1</code> — soft edges with frame accumulation/filtering; 0 hard shadows.</li><li><code>r_rtShadowsHybrid 1</code> — sun: trace near shadow-map edges and let cascades decide clear areas. Faster, but very thin casters can be missed there; 0 traces every pixel.</li><li><code>r_rtShadowsCompute 1</code> — use compacted GL 4.3 compute work where available; 0 uses the GL 3.2 full-screen path.</li><li><code>r_rtShadowsHalfRes 0</code> <em>(restart)</em> — 1 trace one pixel per 2×2 block; soft mode rotates samples over frames.</li><li><code>r_rtShadowsResidual 1</code> — retain shadow-map shadows for cutouts, plants, moving shaders and characters outside tracing limits. 0 removes those surface shadows.</li><li><code>r_rtShadowsMaxCharacters 8</code>, <code>r_rtShadowsCharacterDistance 2048</code> — nearest characters traced and their camera distance limit.</li><li><code>r_rtShadowsMaxLights 4</code> — most important dynamic lights to trace, 0–4.</li><li><code>r_rtShadowsLightRadius 4</code> — light-source radius for soft dynamic shadows. Sun softness uses <code>r_shadowSunAngularDiameter</code>.</li><li><code>r_rtShadowsBias 1</code> — ray-origin offset scale; raise against speckles, lower against detached contact shadows.</li></ul>\n<p><strong>Compare:</strong> <code>r_rtShadowsCompare 2</code> — use sun shadow maps instead of traced sun shadows. <code>r_rtLightShadowsCompare 2</code> — use dynamic-light shadow cubes instead of tracing. Neither supports split screen; both switch live while their traced mode stays enabled.</p>\n<h4>Debug</h4>\n<ul><li><code>r_rtShadowsStats 1</code> — traced instances, skinned triangles, dropped models and CPU cost.</li><li><code>r_rtShadowsDebug 1..5</code> — sun visibility, light visibility, this frame's rays, BVH traversal, hybrid decisions.</li></ul>"
   }
  ],
  "media": []
 },
 "reflections/screen-space-reflections-ssr": {
  "group": "Lighting, shadows and reflections · Reflections",
  "title": "Screen-space reflections (SSR)",
  "cvar": "r_ssr",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Screen-space reflections (SSR)",
    "html": "<p>Rend2's reflections come from cubemaps: 360° snapshots taken at a few points of the map when it loads (only with <code>r_cubeMapping 1</code>, which is off by default). They never show characters, sabers or anything that moves, and they are often misplaced. SSR reflects what is actually on screen: a polished floor mirrors the duelists standing on it, and a lit corridor shows in a wet wall. What SSR can't see — things off screen or behind other objects — falls back to the cubemap, or to no reflection without cubemaps. Works best with <code>r_hdr 1</code>; without it bright reflections are clipped.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; high quality and rough-surface rays can be heavy.</p>\n<ul><li><code>r_ssr 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_ssrQuality 1</code> — 0 low, 1 medium, 2 high, 3 ultra.</li><li><code>r_ssrTemporal 0</code> <em>(restart)</em> — 1: average reflections over frames. Smoother and less noisy, with slight ghosting when things move fast. Needed for <a href=\"#f/reflections/rough-reflections\">rough reflections</a>.</li><li><code>r_ssrMaxRoughness 0.6</code> — surfaces rougher than this use only the cubemap; lower it if blurry reflections look wrong.</li><li><code>r_ssrEmitters 1</code> — sabers, blaster bolts and other glowing effects are reflected even when off screen.</li><li><code>r_ssrEmitterIntensity 1</code> — their brightness.</li></ul>\n<p><strong>Compare:</strong> <code>r_ssrCompare</code> — 1 split screen (cubemap reflections left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>For each glossy pixel the shader marches a ray through the on-screen depth image until it hits a surface, and uses that pixel's color as the reflection. A confidence value fades SSR out near screen edges and where the ray misses, so it blends into the cubemap without a seam. Sabers and effects are added separately as analytic light sources, which is why they reflect from off screen too.</p></div>\n<ul><li><code>r_ssrMaxDistance 1024</code> — longest reflection ray, in world units.</li><li><code>r_ssrThickness 8</code> — how thick on-screen surfaces are assumed to be; too low lets rays pass behind thin objects.</li><li><code>r_ssrEdgeFade 0.1</code> — fade band at screen edges.</li><li><code>r_ssrBlendStrength 1</code> — 0 cubemap only … 1 full SSR where reliable.</li><li><code>r_ssrRoughOcclusion 1</code> <em>(restart)</em> — on rough surfaces SSR keeps the cubemap's darkening in baked shadow; 0 lets light reflections \"ghost\" on shadowed walls.</li><li><code>r_ssrEmitterMaxRoughness 0.35</code> — rougher surfaces don't reflect sabers and effects (their dynamic light already makes a highlight there).</li><li><code>r_ssrSteps 0</code>, <code>r_ssrRefineSteps 0</code> — march and refinement steps; 0 from the quality.</li><li><code>r_ssrHalfRes -1</code> — trace at half resolution: -1 from the quality, 0 full, 1 half.</li><li><code>r_ssrHiZ -1</code> — faster hierarchical tracing: -1 from the quality, 0 off, 1 on.</li><li><code>r_ssrTemporalWeight 0.9</code> — how much history frame averaging keeps.</li><li><code>r_depthPrepass 1</code> — the depth pre-pass SSR, AO and contact shadows rely on; keep it on.</li></ul>\n<p>Speed options. Defaults are measured to be fastest; change only to compare.</p>\n<ul><li><code>r_ssrReceiverCull -1</code> — skip pixels that need no reflection early: -1 automatic, 0 off, 1 always.</li><li><code>r_ssrResolveCache 1</code> — turn half-resolution hits into colors once per frame, then upsample.</li><li><code>r_ssrFusedResolve 1</code> — without frame averaging, resolve reflections inside the final blend instead of a separate pass.</li><li><code>r_ssrHitCache 0</code> — 1: reuse still-valid hits from previous frames. Checking an old hit costs about as much as tracing a new one, so it is off.</li><li><code>r_ssrFootprintDepth 1</code> — blurry reflections don't smear a foreground object into the background. Needs hierarchical tracing.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_ssrDebug 1..12</code> — normal, roughness, reflectance, hit/miss, hit distance, confidence, raw SSR, cubemap, combined, replaced part, saber/effect reflections, reused hits.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-ssr.md\" target=\"_blank\" rel=\"noopener\">rend2-ssr.md</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-ssr-validation.md\" target=\"_blank\" rel=\"noopener\">validation</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/reflections/screen-space-reflections-ssr-before.jpg",
    "caption": "Before: SSR disabled, fallback reflections retained (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/reflections/screen-space-reflections-ssr-after.jpg",
    "caption": "After: Screen-space reflection of the visible ship (vjun1)"
   }
  ]
 },
 "reflections/rough-reflections": {
  "group": "Lighting, shadows and reflections · Reflections",
  "title": "Rough reflections",
  "cvar": "r_ssrStochastic",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rough reflections",
    "html": "<p>On a rough floor, a lamp's reflection should stretch into a long streak toward you at shallow angles. Ordinary SSR traces one mirror ray and blurs it, which gives a round smudge instead. This mode traces rays scattered the way a rough surface really scatters light, so reflections take the right shape. It looks grainy for a moment after fast movement, until the frame history settles. Needs <code>r_ssr 1</code> and <code>r_ssrTemporal 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy compared with ordinary SSR.</p>\n<ul><li><code>r_ssrStochastic 0</code> <em>(restart)</em> — 1 on.</li></ul>\n<p>No compare cvar: the rough rays need their own passes and history; <code>r_ssrCompare</code> compares SSR as a whole.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each pixel traces one ray in a random direction drawn from its surface's roughness, shares results with its neighbours, and averages over frames.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_ssrDebug 7</code> — raw reflection before blending.</li></ul>"
   }
  ],
  "media": []
 },
 "reflections/fog-in-reflections": {
  "group": "Lighting, shadows and reflections · Reflections",
  "title": "Fog in reflections",
  "cvar": "r_ssrReflectedFog",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Fog in reflections",
    "html": "<p>With volumetric fog, a distant object seen in a reflection should be as hazy as when you look at it directly. This makes the reflected ray pass through the fog too. It is on whenever SSR or modern water is; also used by water reflections. Needs <code>r_volumetricFog 2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_ssrReflectedFog 1</code> <em>(restart)</em> — 0 off.</li></ul>\n<p><strong>Compare:</strong> <code>r_ssrReflectedFogCompare</code> — 1 split screen (no fog in reflections left), 2 off (also for water reflections).</p>\n<div class=\"how\"><h3>How it works</h3><p>The fog between the reflecting surface and the reflected hit is sampled along the ray and applied to the reflection. Cubemap fallback and saber/effect reflections don't get it.</p></div>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/reflections/fog-in-reflections-before.jpg",
    "caption": "Before: Reflected ray without fog integration (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/reflections/fog-in-reflections-after.jpg",
    "caption": "After: Fog integrated along the reflected ray (vjun1) Authored local fog over the ship; puddles 0.6 coverage / 0.04 roughness, exposure +1. Small stochastic SSR noise remains between captures."
   }
  ]
 },
 "materials/automatic-materials-from-stock-textures-auto-pbr": {
  "group": "Materials and surfaces · Materials",
  "title": "Automatic materials from stock textures (Auto PBR)",
  "cvar": "r_autoPBR",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Automatic materials from stock textures (Auto PBR)",
    "html": "<p>Stock JKA textures are only color pictures: nothing tells the renderer whether a surface is metal, leather or cloth. Rend2 therefore lights them all as the same fully matte, non-metallic material. Auto PBR guesses the material from texture and model names — <code>metal</code>, <code>leather</code>, <code>cloth</code>, <code>helmet</code>, droids, stormtroopers, weapons and so on — and gives each kind its own glossiness and metalness. Armor then shines differently from a robe under the same lamp.</p>\n<p>Textures that already come with material maps (PBR texture packs) are never changed.</p>\n<ul><li><code>r_autoPBR 0</code> — <strong>0</strong> original Rend2: everything fully matte, non-metal. <strong>1</strong> everything slightly less matte, still non-metal. <strong>2</strong> guess the material per texture.</li></ul>\n<p><strong>Compare:</strong> <code>r_autoPBRCompare</code> — 1 split screen (Rend2's material left), 2 Rend2's material.</p>\n<div class=\"how\"><h3>How it works</h3><p>When a material loads, its shader and texture names are split into words and matched against lists: material words (<code>steel</code>, <code>leather</code>, <code>robe</code>…), <code>models/weapons2</code> (metal), whole characters (droids → metal, troopers and vehicles → painted plastic, Wookiees → fur) and body parts (<code>head</code>, <code>hands</code> → skin; <code>torso</code>, <code>legs</code> → cloth). Each class has a fixed roughness and metalness. Nothing is computed per frame.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_autoPBRDebug 1</code> — color by guessed class: yellow metal, salmon skin, blue cloth, brown leather, green plastic, purple hair, grey generic, white authored.</li><li><code>r_autoPBRDebug 2</code> — where the values came from: authored map, automatic guess, converted legacy shine. Red means the surface is still drawn with the old vertex lighting (see <a href=\"#f/materials/shiny-stock-models-troopers-droids-weapons\">shiny models</a>).</li><li><code>r_pbrDumpMaterials [used|all|auto|authored|gouraud|&lt;class&gt;]</code> — list materials with their class and values.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-auto-pbr.md\" target=\"_blank\" rel=\"noopener\">rend2-auto-pbr.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/automatic-materials-from-stock-textures-auto-pbr-before.jpg",
    "caption": "Before: Uniform non-metallic stock-material response (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/automatic-materials-from-stock-textures-auto-pbr-after.jpg",
    "caption": "After: Automatically classified metal response (t3_stamp) Stock textures under a camera-attached white test spotlight; exposure +1, FOV 60."
   }
  ]
 },
 "materials/shiny-stock-models-troopers-droids-weapons": {
  "group": "Materials and surfaces · Materials",
  "title": "Shiny stock models (troopers, droids, weapons)",
  "cvar": "r_autoPBRConvert",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Shiny stock models (troopers, droids, weapons)",
    "html": "<p>In Rend2, about 130 stock shaders that use the original \"shiny\" effect are still drawn the old way, with lighting computed only at mesh vertices: every stormtrooper and droid, Boba Fett, most weapons, vehicles and some map objects. They get no normal maps, no sun shadows on themselves and no reflections, which is why they look flat next to everything else. This option converts them to the modern per-pixel path, and their old highlight mask decides which parts are glossy or metallic.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_autoPBRConvert 0</code> <em>(restart)</em> — 1 convert.</li></ul>\n<p>Combine it with <code>r_autoPBR 2</code> so the converted parts get the right material class.</p>\n<p>No compare cvar: the shaders are rebuilt when they load, so only <code>vid_restart</code> switches it.</p>\n<div class=\"how\"><h3>How it works</h3><p>The old shaders draw a lit color layer plus an additive \"specular\" layer masked by a <code>_spec</code> texture, and sometimes a fake chrome layer. The conversion removes those layers and turns the <code>_spec</code> mask into a per-pixel glossiness/metal map: bright areas of the mask become glossier and, on metal classes, metallic. With <code>r_cubeMapping 1</code>, the fake chrome layer is dropped because real reflections replace it.</p></div>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/shiny-stock-models-troopers-droids-weapons-before.jpg",
    "caption": "Before: Legacy vertex-lit shiny shader (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/shiny-stock-models-troopers-droids-weapons-after.jpg",
    "caption": "After: Converted per-pixel material (t2_rogue) White test spotlight, FOV 40, exposure +1; SSR and SSGI bypassed. Inspect the helmet and shoulder highlights at full resolution."
   }
  ]
 },
 "materials/roughness-variation": {
  "group": "Materials and surfaces · Materials",
  "title": "Roughness variation",
  "cvar": "r_autoPBRRoughness",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Roughness variation",
    "html": "<p>With Auto PBR, a whole texture gets one glossiness value, so a wall or armor plate shines evenly. This adds subtle dull and glossy patches derived from the texture's own detail. It does not turn bright pixels into metal.</p>\n<ul><li><code>r_autoPBRRoughness 0</code> — 1 on. Turning it on needs <code>vid_restart</code>; needs <code>r_autoPBR 1</code> or <code>2</code>.</li></ul>\n<p><strong>Compare:</strong> <code>r_autoPBRRoughnessCompare</code> — 1 split screen (one roughness per texture left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>At load time the renderer measures local contrast in each color texture — creases, scratches, painted detail — and turns it into a glossiness map that varies about ±0.1 around the class value. Materials with authored maps or converted shine are left alone. This adds loading time, not frame time.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_autoPBRDebug 3</code> — final roughness in grey; blue means the surface doesn't use auto roughness.</li></ul>"
   }
  ],
  "media": []
 },
 "materials/matte-surfaces": {
  "group": "Materials and surfaces · Materials",
  "title": "Matte surfaces",
  "cvar": "r_diffuseBRDF",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Matte surfaces",
    "html": "<p>Changes how rough matte surfaces — cloth, plaster, stone — catch light. With the Burley model rough surfaces brighten a little toward grazing angles and smooth ones darken slightly at their edges, which looks less like plastic. The difference is subtle.</p>\n<ul><li><code>r_diffuseBRDF 0</code> — 0 Lambert (the classic model), 1 Burley/Disney.</li></ul>\n<p><strong>Compare:</strong> <code>r_diffuseBRDFCompare</code> — 1 split screen (Lambert left), 2 Lambert.</p>\n<p>Use a per-pixel-lit surface for the comparison. On stock maps, <code>r_forceSun 2</code> with <code>r_sunlightMode 2</code> <em>(restart)</em> supplies a bright test sun. Mode 1 only modulates baked lighting with shadows, which can hide the difference.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/matte-surfaces-before.jpg",
    "caption": "Before: Lambert diffuse response (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/matte-surfaces-after.jpg",
    "caption": "After: Burley diffuse response at grazing angles (t3_hevil) Three stationary test point lights near the floor; sun disabled, exposure -1. assets8_pbr1 textures. Subtle response difference on the angled wall."
   }
  ]
 },
 "materials/snow-in-low-sun": {
  "group": "Materials and surfaces · Materials",
  "title": "Snow in low sun",
  "cvar": "r_snowMaterial",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Snow in low sun",
    "html": "<p>Low sunlight spreads softly across snow-covered slopes. On the sunlit terrain in Hoth, the effect is visible at the same exposure in both frames below.</p>\n<ul><li><code>r_snowMaterial 0</code> <em>(restart)</em> — 1 enables snow scattering.</li><li><code>r_sunlightMode 2</code> <em>(restart)</em> — enables direct realtime sunlight for this effect. Compare <code>r_snowMaterial 0</code> and <code>1</code> under a low sun, with <code>vid_restart</code> after each change.</li></ul>\n<div class=\"how\"><h3>How it works</h3><p><code>lightall</code> redistributes direct diffuse sunlight toward the forward-scattering direction. The response compensates for the extra cosine attenuation on grazing snow and fades out by a solar elevation of 30°. The renderer reads snow tags from both the shader and the BSP, so generated terrain and its lit alpha-blended transitions receive the effect on their existing passes. Map authors can use <code>surfaceMaterial snow</code>. The feature works independently of <code>r_materialClassification</code>.</p></div>\n<p><strong>Cost.</strong> The lobe uses arithmetic in the existing shader, with no extra texture fetches or passes. Four hidden single-player runs on an RTX 2060 at 1600 × 900 measured 1.67 ms off and 1.75 ms on for the main view after subtracting the depth prepass per sample. The full main-view medians were 2.98 ms off and 2.75 ms on, with a faster depth prepass in the enabled runs. The measurement excluding the prepass gives a difference of about 0.08 ms for this view.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/snow-scattering-hoth2-before.png",
    "caption": "Before: standard snow shading on a sunlit hoth2 slope, with fixed camera and exposure, reduced fog and a 10° sun."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/snow-scattering-hoth2-after.png",
    "caption": "After: stronger snow scattering at the same exposure, on the same slope."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/snow-scattering-hoth2-difference.png",
    "caption": "Absolute RGB difference amplified four times. The slider shows the original captured brightness."
   }
  ]
 },
 "materials/stable-highlights": {
  "group": "Materials and surfaces · Materials",
  "title": "Stable highlights",
  "cvar": "r_specularAA",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Stable highlights",
    "html": "<p>Fine normal-map detail on glossy surfaces makes highlights sparkle and crawl when you move. Specular anti-aliasing widens highlights that are too small for a pixel, so armor and polished floors stay calm. Energy compensation keeps rough metal from looking too dark, and takes the light a surface reflects off its diffuse part so it isn't counted twice.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_specularAA 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_brdfEnergyCompensation 0</code> — 1 on: multiple-scattering compensation and the diffuse / specular energy split. 0 is Rend2's original BRDF.</li></ul>\n<p><strong>Compare:</strong> <code>r_specularAACompare</code>, <code>r_brdfEnergyCompensationCompare</code> — 1 split screen (original left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>The renderer estimates how much the surface normal varies inside one pixel (from screen derivatives and the normal map's mip levels) and raises the roughness of that pixel to match. The simple reflection model loses light on rough surfaces that would really bounce more than once inside the surface; energy compensation adds that light back.</p></div>\n<ul><li><code>r_specularAAStrength 0.15</code> — how much normal variation widens highlights.</li><li><code>r_specularAAMaxAdded 0.25</code> — limit on the added roughness.</li><li><code>r_pbrLegacyRoughness 1</code> — convert older glossiness conventions (Auto PBR, spec-gloss maps) to one roughness scale; 0 is a comparison mode.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_specularAADebug 1..6</code> — material roughness, material alpha, effective roughness, added roughness, normal variation, effective alpha.</li><li><code>r_pbrEnergyDebug 1..4</code> — diffuse, specular and total energy, lost energy.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-specular-aa.md\" target=\"_blank\" rel=\"noopener\">rend2-specular-aa.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/stable-highlights-before.jpg",
    "caption": "Before: Original diffuse/specular energy split (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/stable-highlights-after.jpg",
    "caption": "After: Energy-conserving PBR response (t3_stamp) Energy-compensation example under a fixed white test spotlight."
   }
  ]
 },
 "materials/rounded-map-edges": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Rounded map edges",
  "cvar": "r_bevelNormals",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rounded map edges",
    "html": "<p>Small sharp corners on walls, pillars and steps catch a soft band of light, making old brush-built architecture look less razor-edged. The shape and collision stay the same: the outline of a corner is still sharp. The effect is clearest in highlights and directional light; existing baked shadows stay as they were.</p>\n<p class=\"cost\"><strong>Cost:</strong> light on eligible surfaces; extra map-loading time and texture memory.</p>\n<ul><li><code>r_bevelNormals 0</code> <em>(restart)</em> — 1 bake and use rounded-edge normals on static planar map surfaces.</li><li><code>r_bevelRadius 4</code> <em>(restart)</em> — width of the shading transition in map units, 0.25–32.</li><li><code>r_bevelAtlasScale 4</code> <em>(restart)</em> — requested texture resolution relative to the lightmaps, 1–8. Thin bevels need more texels; large maps automatically reduce the scale to fit the texture-size limit and a 256 MiB atlas budget.</li></ul>\n<p class=\"req\">Needs normal or specular mapping and at least 18 fragment texture units. Curves, models, doors, transparent/two-sided surfaces and deforming materials keep their original shading. Shared lightmap texels that would need different bevels are left unchanged.</p>\n<p><strong>Compare:</strong> <code>r_bevelNormalsCompare</code> — 1 split screen (sharp original edges left), 2 the original edges, without <code>vid_restart</code>.</p>\n<div class=\"how\"><h3>How it works</h3><p>At map load, the renderer finds convex edges between neighboring faces and bakes the normal changes into separate textures using the map's lightmap coordinates. Subsequent loads reuse the saved atlas after checking the geometry, settings and checksum. In the material shader, one additional texture lookup rotates the lighting normal while retaining normal-map detail. Positions, triangles and depth are unchanged; no edge search runs during gameplay.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_bevelCacheDelete [map basename]</code> — delete the current or named map's atlas from the active mod's writable <code>cache/bevel</code> directory. Use a plain name such as <code>t1_fatal</code>, without <code>maps/</code> or <code>.bsp</code>. The loaded atlas remains until map reload; the next enabled load generates a new one.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-bevel-normals.md\" target=\"_blank\" rel=\"noopener\">rend2-bevel-normals.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/rounded-map-edges-before.jpg",
    "caption": "Before: Sharp original shading (t1_fatal). Stock textures, Auto PBR 2, fixed white camera spotlight, Forward+; identical camera and lighting."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/rounded-map-edges-after.jpg",
    "caption": "After: Cached rounded-edge normals, radius 4 and atlas scale 4 (t1_fatal). Stock textures, Auto PBR 2, fixed white camera spotlight, Forward+; identical camera and lighting."
   }
  ]
 },
 "materials/fine-material-detail": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Fine material detail",
  "cvar": "r_detailTextureSynthesis",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Fine material detail",
    "html": "<p>Close walls, armor, cloth and wood gain small pits, brushing, scratches, pores or weave selected by their material. The original texture keeps its larger pattern. Needs <code>r_materialClassification 1</code> and per-pixel lighting (normal or specular mapping enabled); unsupported materials and cards without enough texture units keep their original look.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium on close surfaces.</p>\n<ul><li><code>r_detailTextureSynthesis 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_detailTextureMicro 0</code> <em>(restart)</em> — extra detail for very close views, strength 0–2.</li><li><code>r_detailTexturePBR 1</code> — strength of the small roughness changes, 0–2.</li></ul>\n<p><strong>Compare:</strong> <code>r_detailTextureSynthesisCompare</code> — 1 split screen (textures without generated detail left), 2 no generated detail.</p>\n<div class=\"how\"><h3>How it works</h3><p>Seamless material tiles add normal and roughness detail near the camera and fade out with distance. Optional analytic microdetail adds finer shapes when magnifying the surface. Unknown, water, sky, effect and blended materials are skipped; uncertain classifications weaken the detail.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-material-classification.md#detail-texture-synthesis\" target=\"_blank\" rel=\"noopener\">detail synthesis</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/fine-material-detail-before.jpg",
    "caption": "Before: Synthesized detail off (t1_sour)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/fine-material-detail-after.jpg",
    "caption": "After: Synthesized detail on (t1_sour)"
   }
  ]
 },
 "materials/stone-joints-and-relief": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Stone joints and relief",
  "cvar": "r_voronoiFracturing",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Stone joints and relief",
    "html": "<p>Rock and masonry get shallow cracks and recessed painted joints. The pattern follows the existing texture instead of cutting an unrelated grid across it. Needs <code>r_materialClassification 1</code> and <code>r_gl43 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium nearby; heavier with geometry displacement.</p>\n<ul><li><code>r_voronoiFracturing 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_voronoiFracturingGeometry 0</code> — 1 also displaces close stone geometry (experimental).</li></ul>\n<p><strong>Compare:</strong> <code>r_voronoiFracturingCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>A relief map derived at material load supplies small normal changes and cavity shading. Optional tessellation displaces the mesh near the camera, fading along original triangle edges and with distance. Collision geometry is unchanged. Eligible opaque single-pass BSP rock/masonry is supported; mixed materials, marble, silhouette POM and special stages keep their original path.</p></div>\n<p class=\"mod\"><strong>Mod authors:</strong> <code>stoneRelief auto|masonry|strata|rock|off</code> at shader scope chooses the relief profile; eligibility checks still apply.</p>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-voronoi-fracturing.md\" target=\"_blank\" rel=\"noopener\">rend2-voronoi-fracturing.md</a>.</p>"
   }
  ],
  "media": []
 },
 "materials/relief-detail-pom": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Relief detail (POM)",
  "cvar": "r_parallaxMapping",
  "rend2": "Rend2's parallax mapping; this build adds adaptive steps, fade, self-shadows and silhouettes.",
  "mod": false,
  "sections": [
   {
    "title": "Relief detail (POM)",
    "html": "<p>Makes cracks, brick joints and panel grooves look recessed instead of painted on, and shift correctly as you move. It only works on textures that come with a height map (<code>_nh</code> images from texture packs, or the <code>heightMap</code> shader keyword). Stock JKA textures have none, so without such a pack nothing changes.</p>\n<p><em>Original Rend2 feature:</em> this build adds adaptive steps, the distance fade, <a href=\"#f/materials/shadows-inside-relief\">shadows inside relief</a>, <a href=\"#f/materials/relief-silhouettes\">relief silhouettes</a> and <a href=\"#f/materials/screen-space-relief-ssdm\">SSDM</a>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium on large surfaces close to the camera.</p>\n<ul><li><code>r_parallaxMapping 0</code> — 1 on.</li><li><code>r_pomAdaptiveSteps 0</code> — 1: spend fewer samples when looking straight at a surface and more at shallow angles, where steps would show. Usually better quality for the same cost.</li><li><code>r_pomFadeStart 0</code>, <code>r_pomFadeEnd 0</code> — distances where relief starts to flatten and where it switches off (plain normal mapping). 0 = never.</li></ul>\n<div class=\"how\"><h3>How it works</h3><p>For each pixel the shader walks a short ray into the texture's height map until it hits the surface, then draws the texture from that point. More steps remove stair-step artifacts at shallow angles.</p></div>\n<ul><li><code>r_pomMinSteps 8</code>, <code>r_pomMaxSteps 32</code> — ray steps when looking straight at a surface / along it (adaptive mode).</li><li><code>r_pomBinarySteps 8</code> — final refinement of the hit point.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_pomDebug 1..8</code> — height, displaced texture coordinates, ray depth, sun / local-light self-shadow, view steps, shadow steps, distance fade. Turning it on needs <code>vid_restart</code>.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-pom.md\" target=\"_blank\" rel=\"noopener\">rend2-pom.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/relief-detail-pom-before.jpg",
    "caption": "Before: Normal mapping without POM (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/relief-detail-pom-after.jpg",
    "caption": "After: POM shifts the height-mapped tile surface (t3_hevil) Uses color and normal-height textures from assets8_pbr1. Silhouette and relief self-shadows bypassed; only POM changes."
   }
  ]
 },
 "materials/screen-space-relief-ssdm": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Screen-space relief (SSDM)",
  "cvar": "r_reliefMapping",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Screen-space relief (SSDM)",
    "html": "<p>Stone blocks can project beyond the original flat outline, while their joints affect ambient occlusion and other effects that read scene depth. SSDM is an alternative to POM. It re-samples the original material textures at the reconstructed surface, so the image keeps its texture detail.</p>\n<p class=\"req\">Needs height-mapped textures (<code>normalHeightMap</code>, <code>_nh</code>, or <code>heightMap</code>). Stock JKA textures do not supply height maps. Currently supports opaque static lightmapped world surfaces in the main view; hidden surfaces and animated models keep their existing geometry. MSAA must be off.</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy at high resolutions and on large nearby surfaces. Screen buffers use about 147 MiB at 1080p; SSDM is off by default.</p>\n<ul><li><code>r_reliefMapping -1</code> <em>(restart)</em> — compatibility with the old <code>r_parallaxMapping</code> setting; <strong>0</strong> normal mapping, <strong>1</strong> POM, <strong>2</strong> SSDM.</li><li><code>r_normalMapping 1</code>, <code>r_ext_framebuffer_multisample 0</code> — required for SSDM; restart after changing them.</li><li><code>r_ssdmSilhouette 1</code> — 0 keeps displacement inside the original visible footprint.</li><li><code>r_ssdmStrength 1</code> — height multiplier, 0 disables SSDM live. Normal mapping remains on.</li></ul>\n<p><strong>Compare:</strong> <code>r_reliefMappingCompare 2</code> — normal mapping instead of SSDM. No split screen: the relief moves surface pixels and outlines across the line.</p>\n<div class=\"how\"><h3>How it works</h3><p>The renderer builds a mip pyramid of projected surface displacement and searches from coarse levels to fine ones. It writes the reconstructed depth before screen-space lighting, then samples the original material using the source triangle's coordinates. SSAO/GTAO, contact shadows, SSR and SSGI read that shared depth.</p></div>\n<ul><li><code>r_ssdmLevels 4</code> <em>(restart)</em> — pyramid levels, 1–6. More levels support larger screen offsets.</li><li><code>r_ssdmIterations 6</code> — maximum refinement steps per level, 1–8; converged pixels stop early.</li><li><code>r_ssdmMaxDisplacement 32</code> — maximum offset in pixels, limited by the allocated pyramid.</li><li><code>r_reliefFadeStart -1</code>, <code>r_reliefFadeEnd -1</code> — shared POM/SSDM distance fade; -1 inherits the older POM fade controls.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_ssdmDebug 1</code>, <code>2</code>, <code>3</code> — source offset, reconstructed depth, accepted surface / flat fallback.</li><li><code>r_speeds 100</code> — GPU timings, including the SSDM pass. Material shading is measured with the main pass.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-ssdm.md\" target=\"_blank\" rel=\"noopener\">rend2-ssdm.md</a>. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/../tools/rend2/feature_gallery/sessions/ssdm/README.md\" target=\"_blank\" rel=\"noopener\">Location analysis and capture recipe</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/screen-space-relief-ssdm-before.jpg",
    "caption": "Before: Normal mapping, no displacement (yavin2)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/screen-space-relief-ssdm-after.jpg",
    "caption": "After: SSDM with external silhouettes (yavin2). Same height maps, lighting and camera; centered relief bias 0.5."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/screen-space-relief-ssdm-silhouette-off.jpg",
    "caption": "Control: SSDM with external silhouettes disabled (yavin2). Compare with After to isolate the outline change."
   }
  ]
 },
 "materials/glass-optics": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Glass optics",
  "cvar": "r_glassSurface",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Glass optics",
    "html": "<p>Close-up glass reflects its room with angle-dependent Fresnel, local prefiltered cubemaps and subtle surface detail: micro roughness, wipe marks and sparse abrasions. Frosted panes blur the background; curved Hoth glass refracts it. The new shader activates when projected surface bounds cover at least 25% of the view.</p>\n<ul><li><code>r_glassSurface 0</code> — default off; 1 enables glass optics. Requires <code>vid_restart</code>.</li><li><code>r_glassMinCoverage 0.25</code> — minimum fraction of the view occupied by projected glass bounds, 0–1.</li></ul>\n<p>On RTX 2060 at 1280×720, an intact Byss window costs <strong>0.027–0.031 ms</strong> for the full glass pass (0.027–0.032 ms with 4× MSAA). The near Hoth bacta tank costs <strong>0.117 ms</strong>, including its scene copy. Distant views submit no new glass draws; the Byss far pair is pixel-identical. These are direct pass timings, not controlled net frame-cost deltas.</p>\n<p>Reflections reuse Rend2's capture/prefilter path: up to eight 256×256 static probes captured once at map load, including with <code>r_cubeMapping 0</code>. This adds loading work and up to approximately 32 MiB HDR probe storage. Clear panes need no scene copy or per-frame captures. Moving objects are not refreshed in static reflections.</p>\n<p>The gallery shows intact stock Byss windows from two angles and the curved Hoth tank, all captured in hidden single-player. The earlier Hoth medical window contains a large authored broken opening and has been replaced as the main flat-glass example.</p>\n<p><a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-glass.md\" target=\"_blank\" rel=\"noopener\">Screenshots, architecture, GPU samples and limitations</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-byss-window-before.png",
    "caption": "Before: intact stock Byss window, original material"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-byss-window-after.png",
    "caption": "After: local room reflections and subtle micro roughness"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-byss-grazing-before.png",
    "caption": "Before: the same Byss window at an angle"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-byss-grazing-after.png",
    "caption": "After: reflected ceiling and fixtures at a grazing angle"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-byss-far-before.png",
    "caption": "Before: the Byss window from farther away"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-byss-far-after.png",
    "caption": "After: below coverage threshold, pixel-identical view"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-hoth3-near-before.png",
    "caption": "Before: stock Hoth bacta tank, frozen simulation and FX"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-hoth3-near-after.png",
    "caption": "After: curved glass, same frozen scene"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-hoth3-far-before.png",
    "caption": "Before: Hoth bacta tank from farther away"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/glass-hoth3-far-after.png",
    "caption": "After: below coverage threshold, pixel-identical view"
   }
  ]
 },
 "materials/adaptive-per-pixel-displacement": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Adaptive per-pixel displacement",
  "cvar": "r_reliefMapping 3",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Adaptive per-pixel displacement",
    "html": "<p>Raised detail keeps its cutout edges. Surfaces with smooth height transitions can use a short local reconstruction, while hard edges and grazing rays can still trace the height map through the shell.</p>\n<ul><li><code>r_reliefMapping 3</code> followed by <code>vid_restart</code> enables adaptive displacement.</li><li><code>r_reliefMapping 2</code> selects SSDM and <code>r_reliefMapping 4</code> selects Silhouette POM.</li><li><code>r_pomSilhouetteDebug 12</code> shows the chosen path in mode 3. Green is local reconstruction, cyan is a hit after one height read, orange is the SPOM trace and blue is the subpixel path or the base of the distance fade.</li></ul>\n<p>The renderer uses the steepest slope found in each height texture and its mips to decide when a local result is safe. On a smooth texture, this lets more pixels skip the shell march. In the smooth test panel on an RTX 2060 at 1600×900, the revised gate cut main-view GPU time by 7.6% near normal and 3.7% obliquely. The shell still supplies the silhouette and depth-tested visibility.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/adaptive-displacement-before.jpg",
    "caption": "SSDM on a height-mapped panel at a grazing angle."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/adaptive-displacement-after.jpg",
    "caption": "Adaptive displacement with the same camera, lighting and material."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/adaptive-displacement-paths.jpg",
    "caption": "Smooth relief path view: green is local reconstruction, cyan is a one-read cap hit, orange is the shell trace."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/adaptive-displacement-yavin2.jpg",
    "caption": "Adaptive relief on the Yavin2 temple pier."
   }
  ]
 },
 "materials/shadows-inside-relief": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Shadows inside relief",
  "cvar": "r_pomSelfShadow",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Shadows inside relief",
    "html": "<p>Raised parts of a POM texture cast shadows into its grooves, so brick and carved stone show depth when a light moves across them. Needs <code>r_parallaxMapping 1</code> and height-mapped textures, as above.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium to heavy with many local lights.</p>\n<ul><li><code>r_pomSelfShadow 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_pomSelfShadowLightMode 1</code> — which lights cast relief shadows: <strong>0</strong> sun only, <strong>1</strong> sun + the strongest nearby light, <strong>2</strong> sun + the strongest few (<code>r_pomSelfShadowMaxLocalLights</code>), <strong>3</strong> all lights.</li><li><code>r_pomSelfShadowStrength 1</code> — 0 none … 1 full.</li></ul>\n<p><strong>Compare:</strong> <code>r_pomSelfShadowCompare</code> — 1 split screen (no relief shadows left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>After finding the visible point in the height map, the shader walks a second short ray toward each light and checks whether higher relief blocks it. Every extra light costs another ray.</p></div>\n<ul><li><code>r_pomSelfShadowMaxLocalLights 2</code> — lights for mode 2.</li><li><code>r_pomSelfShadowSteps 12</code> — samples per shadow ray.</li><li><code>r_pomSelfShadowSoftness 4</code> — edge hardness; higher is harder.</li><li><code>r_pomSelfShadowBias 0.02</code> — start offset of the shadow ray; raise it if grooves get speckled shadow.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_pomDebug 4</code>, <code>5</code> — sun / local-light self-shadow.</li><li><code>r_pomDebugFreezeLight 1</code> — freeze the sun direction for comparisons.</li></ul>"
   }
  ],
  "media": []
 },
 "materials/relief-silhouettes": {
  "group": "Materials and surfaces · Surface detail and relief",
  "title": "Relief silhouettes",
  "cvar": "r_pomSilhouette",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Relief silhouettes",
    "html": "<p>Ordinary POM only fakes depth inside a surface; its outline stays flat. This draws the relief as a thin shell, so rocks and broken panels look uneven at their edges too, and the shell casts sun shadows. Far away it falls back to ordinary POM. Needs <code>r_parallaxMapping 1</code> and height-mapped textures.</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy on large surfaces close to the camera.</p>\n<ul><li><code>r_pomSilhouette 0</code> <em>(restart)</em> — 1 on, for materials that ask for it (<code>pomSilhouette</code> keyword).</li><li><code>r_autoPOMSilhouette 1</code> — console command: also use it on every material that has an ordinary POM height map. Run after <code>r_pomSilhouette 1</code> and a map load; saved in <code>r_autoPOMSilhouetteMode</code>.</li><li><code>r_pomSilhouetteDistance 512</code> — shells are drawn this close; farther surfaces use ordinary POM.</li></ul>\n<p><strong>Compare:</strong> <code>r_pomSilhouetteCompare</code> — 1 split screen (ordinary POM left), 2 ordinary POM.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> add the shader keyword <code>pomSilhouette</code> and a stage with <code>normalHeightMap</code>, <code>parallaxDepth</code> and <code>parallaxBias</code>. Optional <code>pomSilhouetteDistance</code> and <code>pomSilhouetteSteps</code> override range and quality per shader. Use it for deep edge relief and keep ordinary POM for flat detail.</p>\n<div class=\"how\"><h3>How it works</h3><p>The renderer extrudes a shell above the mesh, traces the height map through it and discards empty parts. Unlike ordinary POM this can change the visible outline.</p></div>\n<ul><li><code>r_pomSilhouetteFade 96</code> — width of the crossfade to ordinary POM.</li><li><code>r_pomSilhouetteSteps 12</code>, <code>r_pomSilhouetteMaxSteps 48</code> — ray steps looking straight / along the surface.</li><li><code>r_pomSilhouetteViewDependence 1</code> — how fast steps grow toward shallow angles.</li><li><code>r_pomSilhouetteBinarySteps 6</code> — hit refinement.</li><li><code>r_pomSilhouetteShadows 1</code> — shells cast into the sun shadows.</li><li><code>r_pomSilhouetteContactShadows 0</code> — 1: apply contact shadows to shell pixels (tends to blacken grooves).</li><li><code>r_autoPOMSilhouette &lt;shader&gt; 0|1|default</code>, <code>r_autoPOMSilhouette clear</code> — per-shader override (a trailing <code>*</code> matches a prefix) and clearing them.</li><li><code>r_autoPOMSilhouetteMode 0</code> — stores the global choice of <code>r_autoPOMSilhouette</code>; set it with the command.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_pomSilhouetteDebug 1..8</code>, <code>10</code>, <code>11</code> — shell, wireframes, walls, discarded pixels, hit depth, step count, depth, normal (the old split view 9 is <code>r_pomSilhouetteCompare 1</code>).</li><li><code>r_pomSilhouetteInfo</code> — shell counts, memory, fallbacks, last-frame statistics.</li><li><code>r_autoPOMSilhouette list</code> — candidates and why others were rejected; <code>r_autoPOMSilhouette &lt;shader&gt;</code> — one shader's state.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-silhouette-pom.md\" target=\"_blank\" rel=\"noopener\">rend2-silhouette-pom.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/materials/relief-silhouettes-before.jpg",
    "caption": "Before: Ordinary POM leaves a straight outer edge along the dark strip. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/materials/relief-silhouettes-after.jpg",
    "caption": "After: Silhouette POM breaks the edge along the joints between tiles. Inspect the diagonal edge between the lit tiles and dark trim. Demonstration uses height maps from the optional PBR texture pack."
   }
  ]
 },
 "characters/light-across-the-body": {
  "group": "Characters · Look",
  "title": "Light across the body",
  "cvar": "r_entityLightGrid",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Light across the body",
    "html": "<p>Characters aren't lit by the map's lightmaps. Instead the map stores a 3D grid of light samples (the light grid), each with an ambient color, a main light color and that light's direction. The original game picks <strong>one</strong> sample at the character's position and lights the whole body with it, so a character walking through a doorway changes brightness all at once, and an arm in a beam of light is no brighter than the rest.</p>\n<p class=\"cost\"><strong>Cost:</strong> light for mode 1, medium for mode 2.</p>\n<ul><li><code>r_entityLightGrid 0</code> <em>(restart)</em> — <strong>0</strong> one sample per character (original). <strong>1</strong> three samples at feet, waist and head height, blended up the body: a character standing in a shaft of light gets a lit head and dark legs. <strong>2</strong> every pixel takes its own smoothly interpolated grid sample: light changes across the body and along outstretched limbs.</li><li><code>r_entityLightProbes 1</code> <em>(restart)</em> — mode 2 only. The grid stores one main light direction plus flat ambient; this turns each sample into a smooth directional light, so the lit side wraps naturally around the body and the shadowed side isn't uniformly flat.</li></ul>\n<p><strong>Compare:</strong> <code>r_entityLightGridCompare 2</code> — one sample per model. No split screen: a model takes its light one way for the whole body.</p>\n<h4>Debug</h4>\n<ul><li><code>r_entityLightGridDebug 1..11</code> <em>(restart)</em> — ambient, main light, direction, validity, grid cell, the three modes, the difference between them, probe brightness and direction.</li></ul>\n<p>To add current shader and area-light emission, see <a href=\"#f/lighting/material-lights-on-characters-and-moving-objects\">Material lights on characters and moving objects</a>. Its separate live SH probes work with any grid mode or the prepared reflected-light path. They do not replace the baked grid or require recompiling the map.</p>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-grid-reconstruction-removal.md\" target=\"_blank\" rel=\"noopener\">rend2-grid-reconstruction-removal.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/light-across-the-body-before.jpg",
    "caption": "Before: Single light-grid sample for the whole character. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/light-across-the-body-after.jpg",
    "caption": "After: Light-grid shading varies across the torso, sleeves and boots. Look at the Jedi in the doorway and the foreground prop. FOV 26, frozen pose."
   }
  ]
 },
 "characters/multiple-lights-on-characters": {
  "group": "Characters · Look",
  "title": "Multiple lights on characters",
  "cvar": "r_characterLighting",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Multiple lights on characters",
    "html": "<p>A trooper next to a glowing panel can catch warm light on one arm and blue light from a passing saber on the other. Each character samples the lights around their own body. A blaster bolt or explosion contributes when the game effect submits a light. A bright sprite alone may have no light attached.</p>\n<h4>Getting started</h4>\n<p>Use a build with the character lighting controls. Enable Forward+, the depth prepass and local lights together. Reload the map after the restart.</p>\n<pre><code>set r_forwardPlus 1\nset r_depthPrepass 1\nset r_dlightMode 2\nset r_ltcAreaLights 1\nset r_ltcAutoAreaLights 1\nset r_ltcSaberAreaLights 1\nset r_sunlightMode 1\nset r_characterLightSources 31\nset r_characterLighting 1\nvid_restart</code></pre>\n<ul><li><code>r_characterLighting 0</code> <em>(restart)</em> — <strong>0</strong> keeps the existing grid settings. <strong>1</strong> samples emissive materials at three heights on each Ghoul2 model. Forward+ shades local lights and the extended shape of area lights per pixel. Start here for close views.</li><li><strong>2</strong> also blends diffuse light from eligible unshadowed points, rectangles and lines through those three directional samples (L1 spherical harmonics). Nearby light can look softer. Specular highlights stay separate per light. Spotlights, the sun and shadowed blades retain per-pixel visibility.</li></ul>\n<h4>Choose the sources</h4>\n<p>Add the values for the sources you want in <code>r_characterLightSources 31</code> <em>(restart)</em>.</p>\n<ul><li><strong>1</strong> — emissive surfaces such as wall panels.</li><li><strong>2</strong> — area lights (LTC), including ceiling lamps and saber blades.</li><li><strong>4</strong> — points and spotlights, including blaster fire and explosions.</li><li><strong>8</strong> — direct sunlight on maps with a sun.</li><li><strong>16</strong> — reflected light, environment maps and fallback fill.</li></ul>\n<p>Modes 1 and 2 bypass the original baked light grid for these characters. To use a prepared reflected field, enable <code>r_lightReconUse 1</code> and <code>r_lightReconEntities 1</code>. Without it, <code>r_characterAmbient 0.14</code> supplies neutral fill. Set it to 0 to inspect individual sources. Enabling this feature does not bake a new field. Unlit surfaces and menu models keep their existing appearance.</p>\n<p><strong>Compare</strong> — use mask 27 to remove point lights and spots from characters, or 23 to remove the sun. Return to 31 for all five groups. See <a href=\"#f/characters/armor-detail-in-bright-flashes\">Armor detail in bright flashes</a> to adjust intense nearby lights.</p>\n<h4>Cost and diagnostics</h4>\n<ul><li><code>r_characterEmitterCache 1</code> reuses unchanged emitter calculations and sampled texture masks. Moving models still update light positions and directions. Use 0 for a timing baseline or 2 to verify cached results against a fresh calculation.</li><li><code>r_characterLightProfile 0</code> — 1 logs CPU timings in microseconds. Mode 2 logs scene light counts, summed point colors and sun availability. Turn profiling off for frame benchmarks.</li></ul>\n<p>In a fixed t1_danger view with 43 character receivers at 960 × 540, the sum of the median CPU times for collecting level and model emitters fell from 3.06 to 0.89 ms with caching. A second comparison gave 4.44 to 1.03 ms. Total frame times varied substantially. These figures cover only emitter collection.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/multiple-lights-on-characters-saber-before.png",
    "caption": "Original character lighting on t1_danger (mode 0)."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/multiple-lights-on-characters-saber-after.png",
    "caption": "Mode 1, mask 31. Compare the blue edge of the left arm and the warmer right side."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/multiple-lights-on-characters-sun-before.png",
    "caption": "Hoth with direct sun disabled on characters (mask 23)."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/multiple-lights-on-characters-sun-after.png",
    "caption": "Mask 31 restores highlights on the helmet, shoulder and thighs. Snow moves between captures."
   }
  ]
 },
 "characters/armor-detail-in-bright-flashes": {
  "group": "Characters · Look",
  "title": "Armor detail in bright flashes",
  "cvar": "r_characterPointLimit",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Armor detail in bright flashes",
    "html": "<p>Look at the rectangular panel on the trooper’s back during a shot. A nearby light can turn the whole plate white. A soft limit keeps the red tint while revealing the panel edge, belt and shoulder seams.</p>\n<ul><li><code>r_characterPointLimit 0.5</code> works immediately in <code>r_characterLighting</code> modes 1 and 2. Set it to <strong>0</strong> to disable the limit. Try <strong>0.95</strong> for brighter peaks.</li></ul>\n<p>The renderer scales all three color channels together before shading the material or projecting light into the body probes. Light below one quarter of the limit keeps its original intensity. Brighter point lights gradually approach the limit. This applies to each point light on the character, including lights unrelated to combat. Several lights and glossy highlights can still add up.</p>\n<p>The blade, spotlights, sunlight, level lighting and full-screen damage flash keep their original brightness. The bright core of the bolt is still visible.</p>\n<p><strong>Compare</strong> — both pairs use <a href=\"#f/characters/multiple-lights-on-characters\">Multiple lights on characters</a> in mode 1 with mask 31 on t1_danger. Each pair holds the game time and light inputs fixed while the limit changes from 0 to 0.5. Camera shake can shift the explosion view slightly.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-blaster-before.png",
    "caption": "Blaster shot with the limit off. The back plate washes out."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-blaster-after.png",
    "caption": "Limit 0.5. Red light still reaches the belt and shoulders. The bolt stays bright."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-explosion-before.png",
    "caption": "Explosion with the limit off. Large areas of armor turn white."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-explosion-after.png",
    "caption": "Limit 0.5. The plates remain distinct through the damage flash. Camera shake shifts the view slightly."
   }
  ]
 },
 "characters/sun-on-characters": {
  "group": "Characters · Look",
  "title": "Sun on characters",
  "cvar": "r_entitySunLight",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Sun on characters",
    "html": "<p class=\"req\">Needs realtime sun shadows (<a href=\"#f/shadows/sun-shadows\"><code>r_forceSun 1</code></a> on stock maps). The sky shader must also declare a sun direction and brightness (<code>sun</code>, <code>q3map_sun</code> or <code>q3gl2_sun</code>), and the light grid must contain enough samples aligned with it. Otherwise the renderer keeps the original grid lighting; <code>r_forceSun</code> alone does not supply this calibration. Stock examples with sun metadata include <code>t1_rail</code>, <code>t3_hevil</code>, <code>hoth2</code> and <code>t3_rift</code>.</p>\n<p>The light grid merges the sun and every lamp into one main light whose direction is an average, rarely where the sun really is. When a character steps into a sun shadow, Rend2 just darkens that merged light, so the shading still comes from the wrong side and doesn't match the shadow on the ground.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_entitySunLight 0</code> <em>(restart)</em> — 1: take the sun out of the grid light and light models from the real sun direction, with per-pixel sun shadows. Only with <code>r_entityLightGrid 0</code>.</li><li><code>r_entityShadowAmbient 0</code> — in sun shadow the world loses its ambient light too, but characters keep theirs and look too bright. 0 darkens only the main light (original), 1 also the whole ambient, like the world, values in between partly.</li></ul>\n<p><strong>Compare:</strong> <code>r_entitySunLightCompare 2</code> — the grid's merged light (no split screen: a model's light is split once per model). <code>r_entityShadowAmbientCompare</code> — 1 split screen, 2 off.</p>\n<h4>Debug</h4>\n<ul><li><code>r_shadowDebug 12</code> — sun on characters.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/sun-on-characters-before.jpg",
    "caption": "Before: Merged light-grid direction on the character (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/sun-on-characters-after.jpg",
    "caption": "After: Calibrated sun direction and per-pixel sun visibility (t3_hevil) Subtle change on the upper body and face. Entity sun lighting enabled; grid mode 0, exposure +1."
   }
  ]
 },
 "characters/ambient-light-from-the-surroundings": {
  "group": "Characters · Look",
  "title": "Ambient light from the surroundings",
  "cvar": "r_diffuseIBL",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Ambient light from the surroundings",
    "html": "<p>A character's ambient light from the grid is one color from every side. With this, the side facing a bright wall or an open door gets more light and the side facing a dark corridor less. Uses the map's cubemaps, which are built at map load.</p>\n<p class=\"cost\"><strong>Cost:</strong> light; longer map loading.</p>\n<ul><li><code>r_diffuseIBL 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_diffuseIBLStrength 1</code> — how strongly the direction modulates the ambient.</li></ul>\n<p><strong>Compare:</strong> <code>r_diffuseIBLCompare</code> — 1 split screen (flat grid ambient left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>For each cubemap the renderer computes how much light arrives from each direction. Models use that to vary the original grid ambient around the body; it modulates, rather than replaces, the map's lighting.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_diffuseIBLDebug 1..5</code> — incoming light, modulation, old and new ambient, selected cubemap.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/ambient-light-from-the-surroundings-before.jpg",
    "caption": "Before: Flat ambient from the light grid. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/ambient-light-from-the-surroundings-after.jpg",
    "caption": "After: Directional ambient softens the transition across the lit shoulder and prop. Compare the near prop and the upper body at the doorway. Per-pixel light grid stays enabled throughout."
   }
  ]
 },
 "characters/skin-subsurface-scattering": {
  "group": "Characters · Look",
  "title": "Skin (subsurface scattering)",
  "cvar": "r_skinSSS",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Skin (subsurface scattering)",
    "html": "<p>In real life light enters skin, scatters under it and comes out a few millimetres away, often reddened by blood. That's why faces have soft light-to-shadow transitions, and why ears and fingers glow red against a bright light. Without it skin looks like painted plastic. This works on existing characters: faces and hands of organic characters are recognized automatically. Droids, armor and fur are left alone.</p>\n<p class=\"cost\"><strong>Cost:</strong> light for mode 1, medium for mode 2.</p>\n<ul><li><code>r_skinSSS 0</code> <em>(restart)</em> — <strong>0</strong> off. <strong>1</strong> cheap soft falloff: light wraps a little further around the face, reds more than blues. An approximation, not real scattering. <strong>2</strong> real screen-space scattering: the skin's lighting is blurred over a few millimetres around each pixel, so pores and hard shadow edges soften while highlights stay sharp. Needs <code>r_hdr 1</code>.</li><li><code>r_skinSSSStrength 1</code> — mode 2: how much of the skin lighting is replaced by the scattered version.</li><li><code>r_skinSSSWidth 8</code> — mode 2: scattering distance in millimetres; 8 matches real skin.</li><li><code>r_skinSSSTransmission 0</code> — light shining through thin parts (ears, fingers) from behind; 0 off.</li><li><code>r_skinSSSMixedHeads 0</code> <em>(restart)</em> — 1: also scatter <code>*_head</code> textures, which mix face, hair and ears in one image. Eyes and hair may then blur.</li></ul>\n<p><strong>Compare:</strong> <code>r_skinSSSCompare</code> — 1 split screen (no scattering left), 2 off.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> <code>skinScatter &lt;0..1&gt;</code> sets a material's scattering strength (0 turns it off); <code>skinMask &lt;image&gt;</code> limits it to skin on a mixed texture (red channel).</p>\n<div class=\"how\"><h3>How it works</h3><p>Mode 2 renders the scene, then blurs only the diffuse light of skin pixels with a skin-shaped profile, in two passes, stopping at depth and normal edges so the blur doesn't leak onto the background. Mode 1 just changes the shading falloff per color channel.</p></div>\n<ul><li><code>r_skinSSSQuality 1</code> — blur taps per pass: 0 = 11, 1 = 17, 2 = 25.</li><li><code>r_skinSSSFollowSurface 1</code> — how strongly depth and normal edges stop the blur.</li><li><code>r_skinSSSWrap 0.3</code> — mode 1: how far light wraps.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_skinSSSDebug 1..8</code> — classification, skin mask, raw skin lighting, blur passes, final change, everything but skin, blur radius.</li><li><code>r_skinSSSList [used|all|skin]</code> — which materials scatter and why.</li><li><code>r_skinSSSKernel</code> — print the blur profile.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-skin-sss.md\" target=\"_blank\" rel=\"noopener\">rend2-skin-sss.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/skin-subsurface-scattering-before.jpg",
    "caption": "Before: Skin scattering and transmission bypassed (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/skin-subsurface-scattering-after.jpg",
    "caption": "After: Optional approximate backlight transmission enabled (t3_stamp) Three test point lights behind Kyle; skin mode 2 and optional transmission 1. Approximate transmission, not default diffusion alone."
   }
  ]
 },
 "characters/hair-and-eyes": {
  "group": "Characters · Look",
  "title": "Hair and eyes",
  "cvar": "r_materialModels",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Hair and eyes",
    "html": "<p>Hair gets a stretched highlight shaped by the strand direction, like real hair, and eyes a smooth wet shine, where a material supports it. On stock models that is only the few hair surfaces named exactly <code>hair</code>/<code>hairs</code> (some Jedi, Ugnaught and Weequay heads). Most stock hair is painted into the head texture, and eyes share textures with the face, so they need modded assets.</p>\n<p class=\"cost\"><strong>Cost:</strong> light, on these materials only.</p>\n<ul><li><code>r_materialModels 0</code> — 1 on.</li></ul>\n<p><strong>Compare:</strong> <code>r_materialModelsCompare</code> — 1 split screen (the standard material left), 2 off.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> declare <code>materialType hair</code> or <code>materialType eye</code> inside a lit stage; <code>materialType standard</code> opts out. <code>materialMap</code> holds hair direction in RG and coverage in B. On a mixed skin/eye texture use the same image as <code>skinMask</code>.</p>\n<div class=\"how\"><h3>How it works</h3><p>Hair reflects light differently along and across the strand direction, which stretches the highlight. Eyes use a smooth, non-metallic surface — a wet highlight, not a simulated eyeball.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_materialModelDebug 1..7</code> — type, tangent, bitangent, hair direction, hair highlight, eye highlight, mask.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-hair-eye-materials.md\" target=\"_blank\" rel=\"noopener\">rend2-hair-eye-materials.md</a>.</p>"
   }
  ],
  "media": []
 },
 "characters/smoother-cinematic-characters": {
  "group": "Characters · Look",
  "title": "Smoother cinematic characters",
  "cvar": "r_phongTessellation",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Smoother cinematic characters",
    "html": "<p>Close player and NPC bodies in scripted SP cinematics get smoother outlines, reducing visible triangle corners on heads and shoulders. It follows the original normals; it adds no sculpted detail and changes no collision or animation. Needs <code>r_gl43 1</code> and GPU tessellation support.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium to heavy; grows quickly with the subdivision level and number of selected characters.</p>\n<ul><li><code>r_phongTessellation 0</code> — 1 on.</li><li><code>r_phongTessMaxCharacters 1</code> — nearest visible bodies to smooth; 0 disables selection.</li><li><code>r_phongTessDistance 160</code> — maximum camera distance in game units; fades over the last quarter.</li><li><code>r_phongTessGameplay 0</code> <em>(restart)</em> — 1 also during gameplay. MP needs this because it has no SP scripted-camera signal.</li><li><code>r_phongTessLevel 4</code> — subdivisions per edge, 2–16.</li><li><code>r_phongTessStrength 0.5</code>, <code>r_phongTessMaxDisplacement 1</code> — smoothing strength and displacement limit in world units.</li></ul>\n<p><strong>Compare:</strong> <code>r_phongTessellationCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>Triangles are subdivided after skinning and projected toward their vertex tangent planes. Creases and material seams are preserved. Color, depth and motion use the same shape; shadow maps keep the original mesh. Unsupported material effects and view models keep their original path. SP needs the updated game DLL as well as the renderer; MP needs the updated cgame.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_phongTessDebug 1..3</code> — selection statistics, selected bodies, displacement.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-phong-tessellation.md\" target=\"_blank\" rel=\"noopener\">rend2-phong-tessellation.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/smoother-cinematic-characters-before.jpg",
    "caption": "Before: Original character triangles (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/smoother-cinematic-characters-after.jpg",
    "caption": "After: Phong-smoothed head and shoulder silhouette (t3_stamp) Frozen, spawned Kyle; gameplay tessellation enabled, level 4, strength 0.5, FOV 50."
   }
  ]
 },
 "characters/feet-on-the-ground-foot-ik": {
  "group": "Characters · Movement",
  "title": "Feet on the ground (foot IK)",
  "cvar": "r_footIK",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Feet on the ground (foot IK)",
    "html": "<p>The original animations are made for flat floors. On stairs, slopes and ledges the lower foot hangs in the air and the upper one sinks into the ground, and feet always stay level, even on a steep hillside. With foot IK each foot finds the ground under it: the hips drop to the lower foot, the other knee bends, and a foot standing on the ground tilts along the slope. Works for the player and every human NPC, in SP and MP.</p>\n<p class=\"cost\"><strong>Cost:</strong> light (CPU): three short traces per visible character per frame.</p>\n<ul><li><code>r_footIK 0</code> — 1 on.</li><li><code>r_footIKLock 0</code> — 1: a foot standing on the ground sticks to its spot while the character moves, so feet don't slide when the walk animation is slower or faster than the movement. The foot lets go when the animation lifts it.</li><li><code>r_footIKLockSlide 12</code> — with locking: a held foot lets go when the animated foot is this many units away.</li><li><code>r_footIKMaxStep 18</code> — the largest height difference a foot follows, up or down, in game units (18 = one stair step).</li><li><code>r_footIKAlign 35</code> — the largest tilt of a foot onto a slope, in degrees; 0 keeps feet level.</li></ul>\n<p><strong>Compare:</strong> <code>r_footIKCompare 2</code> — the feet as animated. No split screen: a pose is computed one way.</p>\n<div class=\"how\"><h3>How it works</h3><p>Once per frame the renderer finds what each character stands on, then traces the ground under each animated foot. The hips drop by the lowest foot's offset, each leg is bent with two-bone IK so its ankle reaches the ground, and a planted foot is turned to the ground's slope. Everything is smoothed over a few frames and fades out while jumping or falling. Only the displayed pose changes, and things attached to the body, such as a saber in the hand, follow it; collision, movement and animation choice don't. Needs the standard humanoid skeleton; ragdolls are left alone.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_footIKDebug 1</code> — ground heights, hip drop and foot locks per character, twice a second.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-foot-ik.md\" target=\"_blank\" rel=\"noopener\">rend2-foot-ik.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/feet-on-the-ground-foot-ik-before.jpg",
    "caption": "Before: Feet as animated, hanging above the slope (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/feet-on-the-ground-foot-ik-after.jpg",
    "caption": "After: Both feet on the slope, uphill knee bent (yavin1b) Frozen Kyle across a 27° slope; foot IK on, foot locking off; exposure +1, FOV 65."
   },
   {
    "type": "slot",
    "kind": "video",
    "caption": "Video coming: feet held in place while walking (r_footIKLock)"
   }
  ]
 },
 "characters/joint-volume-dual-quaternion-skinning": {
  "group": "Characters · Movement",
  "title": "Joint volume (dual quaternion skinning)",
  "cvar": "r_g2DualQuat",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Joint volume (dual quaternion skinning)",
    "html": "<p>Bent and twisted joints keep their volume. The original skinning blends the bone matrices at each vertex, so a knee or hip bent far, or a forearm twisted, pinches thin, and a twist near 180° collapses the limb to a sliver (the \"candy wrapper\" look). Dual quaternion skinning keeps the joint's volume, but with the stock weights (painted for the original skinning) the outside of a bend bulges. Optimized centers of rotation (mode 2) keep the volume with less of that bulge where a joint's weights spread wide, such as hips, seat and shoulders. On a hinge with a short blend, like Kyle's knee, both modes give nearly the same shape: the boxy knee there comes from the model's few edge loops, which no skinning method can add. It applies to every Ghoul2 model: players, NPCs, creatures. Works in SP and MP.</p>\n<p class=\"cost\"><strong>Cost:</strong> light while playing. The vertex shader does more math per vertex for skinned models; bone data stays the same size. Mode 2 adds one vertex stream and computes the centers when a model loads: about 20 ms per player model (t3_stamp: 18 models, 0.36 s).</p>\n<ul><li><code>r_g2DualQuat 0</code> <em>(restart)</em> — 1 dual quaternions, 2 optimized centers of rotation.</li></ul>\n<p><strong>Compare:</strong> <code>r_g2DualQuatCompare 2</code> — the original linear skinning, without <code>vid_restart</code>. No split screen: a vertex is skinned one way.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each bone's matrix is turned into a rotation (quaternion), a translation and a scale along each axis. Mode 1 blends the four bones of a vertex as dual quaternions, which keeps the result a rigid rotation instead of an average of matrices that shrinks. Mode 2 (Le &amp; Hodgins 2016) gives every vertex a center of rotation, computed at load from the triangles whose skinning weights resemble its own: the vertex turns by the blended rotation about that center, and the center moves the way the original skinning moves it. Either way the blend is turned back into a matrix, so normals, tangents, motion vectors and shadow passes use it unchanged. Ray traced shadows skin their copy of the model the same way. Bolted items, collision and animation are not affected.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-g2-dual-quat.md\" target=\"_blank\" rel=\"noopener\">rend2-g2-dual-quat.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/characters/joint-volume-dual-quaternion-skinning-before.jpg",
    "caption": "Before: Original linear skinning: the bent thigh and hip pinch (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/characters/joint-volume-dual-quaternion-skinning-after.jpg",
    "caption": "After: Optimized centers of rotation (r_g2DualQuat 2): the bent thigh, seat and kneeling leg keep their volume (t3_stamp) Kyle kneeling, one frozen pose switched live with r_g2DualQuatCompare; the boxy knee on the floor is the mesh. Exposure +2, FOV 50."
   }
  ]
 },
 "characters/softer-ragdolls": {
  "group": "Characters · Movement",
  "title": "Softer ragdolls",
  "cvar": "r_ragSoftLimits",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Softer ragdolls",
    "html": "<p>When a character dies, the ragdoll swings its limbs until each joint hits its hard limit and stops dead, so bodies look stiff and snap. With soft limits a limb slows down as it nears the end of its range and springs back a little. Works in SP and MP.</p>\n<p class=\"cost\"><strong>Cost:</strong> light (CPU), only while ragdolls are active.</p>\n<ul><li><code>r_ragSoftLimits 0</code> — 1 on.</li><li><code>r_ragSoftLimitZone 0.18</code> — how much of the end of each joint range is springy.</li><li><code>r_ragSoftLimitStiffness 0.25</code> — spring strength.</li><li><code>r_ragNeutralPull 0.0002</code> — weak pull toward the joint's middle position.</li></ul>\n<p>The original hard limit stays as the final stop.</p>\n<p><strong>Compare:</strong> <code>r_ragSoftLimitsCompare 2</code> — the hard limits only. No split screen: a ragdoll is simulated one way.</p>"
   }
  ],
  "media": []
 },
 "characters/softer-animation-sp": {
  "group": "Characters · Movement",
  "title": "Softer animation (SP)",
  "cvar": "r_animSoftLimits",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Softer animation (SP)",
    "html": "<p>Animated limbs ease in and rebound slightly when they reach the end of their usual movement, instead of stopping abruptly. Works with the existing animations; single player only.</p>\n<p class=\"cost\"><strong>Cost:</strong> light (CPU), plus a one-time scan of the animation files.</p>\n<ul><li><code>r_animSoftLimits 0</code> — <strong>0</strong> off, <strong>1</strong> all characters, <strong>2</strong> everyone except the player.</li><li><code>r_animSoftLimitBounce 0.35</code> — how much a stopped motion bounces back.</li><li><code>r_animSoftLimitZone 0.18</code> — width of the soft zone at each end of the range.</li><li><code>r_animSoftLimitMargin 0.1</code> — extra range allowed beyond the measured motion; applied when the animations are scanned.</li></ul>\n<p><strong>Compare:</strong> <code>r_animSoftLimitsCompare 2</code> — the unmodified animation. No split screen: a pose is computed one way.</p>\n<div class=\"how\"><h3>How it works</h3><p>The renderer scans each animation file once to measure how far every joint moves, then eases motion near those limits. Only the displayed pose changes; gameplay and animation choice don't.</p></div>\n<h4>Debug</h4>\n<ul><li><code>developer 1</code> — print the range-scan results.</li></ul>"
   }
  ],
  "media": []
 },
 "effects/soft-smoke-contact": {
  "group": "Effects and destruction · Smoke",
  "title": "Soft smoke contact",
  "cvar": "r_softParticles",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Soft smoke contact",
    "html": "<p>Smoke fades into walls and floors instead of ending in a hard rectangle, and disappears smoothly near the camera. Simple smoke billboards get rounded view-depth thickness while retaining their stock texture. This is already enabled; it does not simulate a 3D cloud or change effect assets.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium; large overlapping clouds cost more.</p>\n<p>All settings in this section need <code>vid_restart</code>:</p>\n<ul><li><code>r_softParticles 1</code> — <strong>0</strong> hard intersections, <strong>1</strong> soften alpha sprites, <strong>2</strong> also additive sprites.</li><li><code>r_softParticleDistance 8</code> — maximum contact-fade distance in world units; 0 disables contact fading.</li><li><code>r_particleVolume 1</code> — rounded thickness on supported alpha billboards; 0 flat contact fading. Oriented quads and complex materials keep the flat fallback.</li><li><code>r_particleSoftScale 0.1</code> — flat-fallback fade distance as a fraction of sprite radius, capped by <code>r_softParticleDistance</code>; 0 uses that fixed distance.</li><li><code>r_particleNearFade 1</code> — smooth fading near the camera.</li><li><code>r_particleCulling 1</code> — conservative near-camera FX bounds; 0 restores legacy culling independently of the shader fade.</li></ul>\n<p><strong>Compare:</strong> <code>r_softParticlesCompare 2</code> — the original hard intersections and no near-camera fade. No split screen: sprites are drawn by programs without the split test. For the culling and batching changes as well, use the <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/samples/particles-modern.cfg\" target=\"_blank\" rel=\"noopener\">modern</a> and <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/samples/particles-legacy.cfg\" target=\"_blank\" rel=\"noopener\">legacy</a> presets, then <code>vid_restart</code>.</p>\n<div class=\"how\"><h3>How it works</h3><p>Alpha sprites read opaque scene depth and fade over their visible thickness. Simple billboards use a rounded depth interval; complex or modified materials retain their existing UVs and flat fallback. It cannot solve collisions or arbitrary intersecting transparent meshes.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-particles.md\" target=\"_blank\" rel=\"noopener\">particle rendering</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-smoke-volume-benchmark.md\" target=\"_blank\" rel=\"noopener\">smoke benchmark and screenshots</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/soft-smoke-contact-before.jpg",
    "caption": "Before: Smoke sprite ends at a hard floor intersection (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/soft-smoke-contact-after.jpg",
    "caption": "After: Soft depth contact removes the hard intersection (t2_rogue) Controlled sprite: distance 118, radius 64. Legacy hard contact versus the enabled soft-particle preset; particle lighting and SSR bypassed."
   }
  ]
 },
 "effects/smoke-and-glass-ordering": {
  "group": "Effects and destruction · Smoke",
  "title": "Smoke and glass ordering",
  "cvar": "r_transparencySort",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Smoke and glass ordering",
    "html": "<p>Supported smoke, glass and translucent surface passes draw in depth order, so nearer smoke no longer disappears behind the reflection pass of stock glass. Each material's passes stay together. Compatible adjacent sprites also share draw calls. These settings are already enabled.</p>\n<p>All four settings need <code>vid_restart</code>:</p>\n<ul><li><code>r_transparencySort 1</code> — depth-order compatible translucent world/model surfaces and particles within each authored render layer.</li><li><code>r_particleSort 1</code> — particle-only depth ordering when <code>r_transparencySort 0</code>.</li><li><code>r_particleBatching 1</code> — batch adjacent compatible single-pass sprites after sorting.</li><li><code>r_particleDepthOnDemand 1</code> — copy scene depth only when a particle draw needs it.</li></ul>\n<p><strong>Compare:</strong> <code>r_transparencySortCompare 2</code> — the original shader-sort order. No split screen: the draw order is one list for the whole view. The legacy preset above switches all particle changes off. Center-depth sorting cannot correctly order every intersecting mesh; refraction, depth-writing, deformed and other special materials retain their existing paths.</p>\n<h4>Debug</h4>\n<ul><li><code>r_particleProfile 1</code> — main-pass CPU and sorting/submission records. Mode 2 buffers records until <code>r_particleTest profile-dump</code> to keep log output outside measured frames.</li><li><code>r_particleTest</code> — controlled smoke fixtures with <code>developer 1</code>; <code>r_particleTest 0</code> removes them.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-particles.md\" target=\"_blank\" rel=\"noopener\">particle rendering</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-smoke-volume-benchmark.md\" target=\"_blank\" rel=\"noopener\">measured costs and limitations</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/particles/glass-before.png",
    "caption": "Before: late glass reflection over smoke (controlled fixture)"
   },
   {
    "type": "image",
    "src": "assets/media/particles/glass-after.png",
    "caption": "After: glass passes kept in their depth-ordered packet"
   }
  ]
 },
 "effects/volumetric-smoke": {
  "group": "Effects and destruction · Smoke",
  "title": "Volumetric smoke",
  "cvar": "r_volumetricParticles",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Volumetric smoke",
    "html": "<p>Original smoke is a stack of flat transparent pictures. It doesn't block what is behind it in proportion to its thickness, lamps don't color it, and sun beams don't enter it. With this, smoke from effects also becomes real fog in the volumetric fog grid: it is lit and shadowed like the rest of the fog, hides the background according to its depth, and sabers glow inside it. The original sprites are still drawn on top.</p>\n<p>Stock effects have no volume data, so the game recognizes known smoke effects automatically. Mods can also give their effects volume directly.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; heavy when large clouds overlap.</p>\n<ul><li><code>r_volumetricParticles 0</code> — 1 on. Without it nothing below is shown.</li><li><code>fx_physicalization 0</code> — automatic volume for stock smoke: <strong>0</strong> off, <strong>1</strong> every recognized effect, <strong>2</strong> only effects in <code>fx_physicalizationOptIn</code>, <strong>3</strong> every recognized effect except <code>fx_physicalizationOptOut</code>.</li><li><code>fx_physicalizationStrength 1</code> — density of the automatic smoke, 0–16.</li><li><code>fx_physicalizationOptIn \"\"</code>, <code>fx_physicalizationOptOut \"\"</code> — effect names for modes 2 and 3, separated by spaces, commas or semicolons, e.g. <code>\"volumetric/black_smoke;rocket/explosion\"</code>. A list only picks among recognized effects; it can't turn an unknown effect into smoke.</li><li><code>fx_physicalizationComposite 0</code> — 1: also smoke inside composite explosions.</li><li><code>fx_physicalizationEmission 0</code> — 1: known stock flames and fireballs <a href=\"#f/fog/glowing-gas\">glow</a>.</li><li><code>fx_physicalizationAdaptive 0</code> — 1: fit size, softness and density of automatic smoke to each effect.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricParticlesCompare</code> — 1 split screen (flat sprites only left), 2 off. It covers the automatic smoke too.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> add this to an EFX <code>Particle</code> or <code>OrientedParticle</code>; it works even with <code>fx_physicalization 0</code>:</p>\n<pre><code>volumetricMedia\n{\n    extinction 0.04 0.06\n    albedo 0.07 0.07 0.07\n    radiusScale 1\n    aspect 1 1 0.8\n    softness 0.7\n}</code></pre>\n<p><code>extinction</code> sets how much light the smoke blocks, <code>albedo</code> its color (dark here), the rest its shape.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each accepted particle adds a soft 3D blob of density to the fog cells it covers, every frame. Authored data wins; automatic matching is conservative and only accepts effects it recognizes. The most important particles are uploaded first, up to a limit.</p></div>\n<ul><li><code>r_volumetricParticlesMax 128</code> controls the upload budget. With <a href=\"#f/effects/dense-volumetric-steam\">expanded storage</a>, 128 selects the expanded budget and lower values set an explicit cap.</li><li><code>r_volumetricParticlesScale 1</code> — density multiplier.</li><li><code>r_volumetricParticlesHistory 0.3</code> — how much frame averaging is kept where smoke changes; lower reduces smearing behind moving smoke.</li><li><code>fx_physicalizationAggregate 0</code> — experimental: merge exactly overlapping automatic clouds.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 26..28</code> — particle density, history reduction, bounds.</li><li><code>r_volumetricParticlesDebug 1</code> — print culling statistics.</li><li><code>r_volparticles</code> — submission, culling and upload limits.</li><li><code>fx_physicalizationDebug 1</code> — classification and submitted smoke.</li><li><code>fxaudit &lt;efx&gt;</code> — whether an effect qualifies (SP, <code>developer 1</code>).</li><li><code>fx_physicalizationSources 0</code> — 1: track which effect each particle belongs to, for <code>fxsources</code> (SP/MP, <code>developer 1</code>). No visual change.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/legacy-fx-physicalization.md\" target=\"_blank\" rel=\"noopener\">legacy-fx-physicalization.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/volumetric-smoke-before.jpg",
    "caption": "Before: Smoke sprite without a fog-grid volume (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/volumetric-smoke-after.jpg",
    "caption": "After: Authored smoke scatters light in the fog grid (t3_stamp) Authored stationary fixture, not automatic stock classification: radius 48, alpha 0.15, extinction 0.03, albedo 0.7, volume radius scale 1.5, softness 0.7. Three stationary test point lights, spread 1. Fog sun scale 0 and baked scale 1. Sprite retained in both images."
   }
  ]
 },
 "effects/smoke-shadows-from-spotlights": {
  "group": "Effects and destruction · Smoke",
  "title": "Smoke shadows from spotlights",
  "cvar": "r_smokeShadows",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Smoke shadows from spotlights",
    "html": "<p>A cloud of smoke in front of a spotlight dims the light that reaches the floor and walls behind it. A cloud outside the camera's view can still cast a shadow. Rend2 selects one projected spotlight whose cone overlaps the smoke.</p>\n<p>Set <code>r_smokeShadows 1</code>, <code>r_spotLights 1</code>, <code>r_spotLightShadows 1</code>, <code>r_dlightMode 2</code> (or <code>3</code>), and <code>r_volumetricParticles 1</code>, then run <code>vid_restart</code>. The effect defaults to off and requires OpenGL 4.3 and a particle effect with <a href=\"#f/effects/volumetric-smoke\">volumetric media</a>. The spotlight's 256 × 256 map records the accumulated optical depth at 16 distances so a surface in front of the smoke still receives the light.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/smoke-shadows-from-spotlights-before.png",
    "caption": "The fixed spotlight lights the wall and floor."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/smoke-shadows-from-spotlights-after.png",
    "caption": "Smoke outside the frame casts a soft spotlight shadow on both surfaces."
   }
  ]
 },
 "effects/smoke-shadows-from-the-sun": {
  "group": "Effects and destruction · Smoke",
  "title": "Smoke shadows from the sun",
  "cvar": "r_smokeSunShadows",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Smoke shadows from the sun",
    "html": "<p>Smoke casts a soft shadow onto surfaces lit by the realtime sun. The sun uses a separate orthographic optical-depth map, so it can cast smoke shadows in the same frame as a <a href=\"#f/effects/smoke-shadows-from-spotlights\">spotlight</a>. The map covers a 2,048-unit square around the camera in light space and fades out at the edges.</p>\n<p>Set <code>r_smokeSunShadows 1</code> and <code>r_volumetricParticles 1</code>, then run <code>vid_restart</code>. The effect defaults to off and requires OpenGL 4.3 and <a href=\"#f/shadows/sun-shadows\">realtime sunlight</a>. On a stock map without a realtime sun, enable <code>r_forceSun 1</code> to use the map's sun direction.</p>\n<p><strong>Stock-map replay.</strong> Load <code>devmap t3_hevil</code> in SP. The stock thermal detonator effect submits smoke with <code>fx_physicalization 1</code> and <code>fx_physicalizationComposite 1</code>. The comparison uses <code>r_sunlightMode 2</code> and <code>r_volumetricFog 0</code>, both set before <code>vid_restart</code>. Run the commands below after loading the map. The brighter sun and denser smoke make the shadow easy to see against the stone tiles.</p>\n<pre><code>developer 1\nr_forceSun 1\nr_forceSunLightScale 4\nr_forceSunMapLightScale 0.55\nfx_physicalization 1\nfx_physicalizationComposite 1\nfx_physicalizationStrength 7\nfixedtime 16\nfxcam 650 -907 2468 0\nwait 16\nfxplay thermal/explosion 70 93\nfxcam 817 -734 2524 245 23\nwait 92\nfx_freeze 1</code></pre>\n<p>Toggle <code>r_volumetricParticles 0</code> and <code>1</code> to compare the shadow on the frozen frame. The smoke sprites stay visible. Set <code>fx_freeze 0</code> to resume the effect.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-thermal-before.jpg",
    "caption": "Frozen thermal detonator smoke on the stock t3_hevil terrace, with smoke volume submission disabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-thermal-after.jpg",
    "caption": "The same cloud casts a soft shadow on the stone tiles."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-before.png",
    "caption": "The realtime sun lights the wall and floor."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-after.png",
    "caption": "The same sunlight is dimmed by smoke outside the frame."
   }
  ]
 },
 "effects/animated-explosion-smoke-and-steam": {
  "group": "Effects and destruction · Smoke",
  "title": "Animated explosion smoke and steam",
  "cvar": "r_fxFlipbook",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Animated explosion smoke and steam",
    "html": "<p>The optional <code>zzzzz_rend2_stock_smoke.pk3</code> updates the lingering smoke from rockets and thermal detonators, plus eight steam effects. The puffs curl, rise and disperse. Each material blends between the 16 frames of its smoke or vapor atlas and uses six baked light responses to shade the animated shape. Existing flashes, sparks, sounds and scorch marks are kept.</p>\n<p>Copy the PK3 into <code>base</code> or the active mod directory. Run <code>exec rend2_stock_smoke.cfg</code>, then <code>vid_restart</code>. The preset enables motion, flipbooks, six-way sprite lighting, <code>r_volumetricFog 2</code>, <code>r_volumetricParticles 1</code> and <code>r_volumetricSelfShadow 2</code>. Set <code>r_volumetricParticles 0</code> for lit sprites alone, or <code>r_fxFlipbook 0</code> for a still image. To restore the original effect definitions, remove the PK3 and restart the game.</p>\n<p><strong>Lighting and light shafts.</strong> The animated layer uses camera-facing sprites that pick up the direction, color and shadows of scene lighting. The same puffs contribute density to the <a href=\"#f/effects/volumetric-smoke\">fog grid</a>. Each volume is a soft ellipsoid that follows its sprite's motion, size and alpha fade. The existing rocket volume is carried forward, thermal smoke has denser and darker media, and steam has lighter, cooler media with more forward scattering.</p>\n<p>With <a href=\"#f/fog/shadows-inside-thick-fog\">media self-shadowing</a>, that density can dim light traveling through it. <code>r_volumetricSelfShadow 1</code> handles sunlight, and mode <code>2</code> also handles a limited set of dynamic lights. Apply the mode with <code>vid_restart</code>. A visible shaft needs a suitable light, scattering medium along the beam and contrast from a shadow or a narrow beam. Smoke density attenuates light within the fog pass.</p>\n<p>For shadows cast by these puffs onto walls and floors, see <a href=\"#f/effects/smoke-shadows-from-spotlights\">spotlight smoke shadows</a> and <a href=\"#f/effects/smoke-shadows-from-the-sun\">sun smoke shadows</a>.</p>\n<p><strong>Measured cost.</strong> Hidden SP on Hoth3 at 960×540 on an RTX 2060. Each load froze eight instances of one effect and collected 85 frames per run, with two runs per preset. The previous PK3 used lit sprites. The updated preset adds particle media and mode-2 self-shadowing. Combined fog GPU passes took 0.329–0.332 → 0.467–0.475 ms for rockets, 0.338–0.351 → 0.531–0.533 ms for thermal detonators, and 0.363–0.367 → 0.574–0.582 ms for steam. The eight steam emitters hit the 128-volume upload limit in both runs.</p>\n<p>The newer <a href=\"#f/effects/stock-fire-exhaust-and-explosions\">stock FX pack</a> includes these assets. <a href=\"#f/effects/dense-volumetric-steam\">Dense volumetric steam</a> covers the expanded upload path.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-rocket-smoke-before.jpg",
    "caption": "Before: Rocket smoke after the blast (Hoth3). Original effects."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-rocket-smoke-after.jpg",
    "caption": "After: Rocket smoke after the blast (Hoth3). Animated smoke and steam PK3."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-thermal-smoke-before.jpg",
    "caption": "Before: Thermal detonator smoke after the blast (Hoth3). Original effects."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-thermal-smoke-after.jpg",
    "caption": "After: Thermal detonator smoke after the blast (Hoth3). Animated smoke and steam PK3."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-pressurized-steam-before.jpg",
    "caption": "Before: Running pressurized steam emitter (Hoth3). Original effects."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-pressurized-steam-after.jpg",
    "caption": "After: Running pressurized steam emitter (Hoth3). Animated smoke and steam PK3."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-rocket-light-shaft-before.jpg",
    "caption": "Before: Rocket smoke (Hoth3). Lit sprites. Fixed test spotlight and background fog, media self-shadowing enabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-rocket-light-shaft-after.jpg",
    "caption": "After: Rocket smoke (Hoth3). Density and scattering from the same animated puffs. Fixed test spotlight and background fog, media self-shadowing enabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-thermal-light-shaft-before.jpg",
    "caption": "Before: Thermal detonator smoke (Hoth3). Lit sprites. Fixed test spotlight and background fog, media self-shadowing enabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-thermal-light-shaft-after.jpg",
    "caption": "After: Thermal detonator smoke (Hoth3). Density and scattering from the same animated puffs. Fixed test spotlight and background fog, media self-shadowing enabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-steam-light-shaft-before.jpg",
    "caption": "Before: Steam (Hoth3). Lit sprites. Fixed test spotlight and background fog, media self-shadowing enabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/stock-steam-light-shaft-after.jpg",
    "caption": "After: Steam (Hoth3). Density and scattering from the same animated puffs. Fixed test spotlight and background fog, media self-shadowing enabled."
   }
  ]
 },
 "effects/dense-volumetric-steam": {
  "group": "Effects and destruction · Smoke",
  "title": "Dense volumetric steam",
  "cvar": "r_volumetricParticlesStorage",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Dense volumetric steam",
    "html": "<p>Many overlapping jets can exhaust the uniform-buffer budget of 128 uploaded smoke volumes. Set <code>r_volumetricParticlesStorage 1</code> and run <code>vid_restart</code> to use expanded shader storage on the OpenGL 4.3 compute fog path. It can hold up to 1,024 live submissions and the history required for recently expired particles. The renderer retains each particle's ellipsoid, density and lighting. The default setting is <code>0</code>. OpenGL 3.2 and configurations without the compute fog path use the uniform-buffer path.</p>\n<p>The default <code>r_volumetricParticlesMax 128</code> admits the expanded budget when expanded storage is active. An explicit value below 128 still lowers the budget. <code>r_volparticles</code> reports uploaded and capped volumes and the per-slice list pool.</p>\n<p>In hidden SP on Hoth3, twelve jets produced 257 live volumes. Expanded storage uploaded all 257 and dropped none. The uniform path uploaded 128. The same 96-volume budget produced pixel-identical frames in the checked region. Combined fog passes took 4.000 → 4.022 ms on the equal-budget comparison and 4.298–4.310 → 5.363 ms with 129 additional volumes. These RTX 2060 runs used a fixed spotlight and a thin background haze at 960 × 540. The GPU reported its P8 power state. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-volumetric-fog.md#expanded-particle-storage\" target=\"_blank\" rel=\"noopener\">Storage details</a> · <a href=\"#f/effects/animated-explosion-smoke-and-steam\">Smoke and steam light shafts</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-steam-storage-before.jpg",
    "caption": "Before: Twelve steam jets with 128 volumes uploaded."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-steam-storage-after.jpg",
    "caption": "After: The same jets with all 257 volumes uploaded."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-steam-equal-budget-before.jpg",
    "caption": "Before: Uniform storage with a 96-volume budget."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-steam-equal-budget-after.jpg",
    "caption": "After: Expanded storage with the same 96 volumes. The checked image region matched exactly."
   }
  ]
 },
 "effects/lit-smoke-sprites": {
  "group": "Effects and destruction · Smoke",
  "title": "Lit smoke sprites",
  "cvar": "r_particleLighting",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Lit smoke sprites",
    "html": "<p>Ordinary smoke sprites keep their painted color everywhere: bright white smoke in a dark room. With this, they take the light around them: dark in the dark, orange next to fire, blue next to a saber. Glowing additive effects (sparks, flames) stay unlit. Works on stock effects.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium.</p>\n<ul><li><code>r_particleLighting 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_particleLightingMix 1</code> — 0 the painted color … 1 fully lit.</li><li><code>r_particleLightingScale 1</code> — brightness of the light; 1 leaves smoke in average map light unchanged.</li><li><code>r_particleLightingFloor 0.03</code> — minimum brightness, so smoke never goes fully black.</li></ul>\n<p><strong>Compare:</strong> <code>r_particleLightingCompare</code> — 1 split screen (painted color left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each sprite samples baked, sun and dynamic light from the volumetric fog's light grid at its position. Only the color changes, not shape or motion.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_particleLightingDebug 1..5</code> — light field, baked only, sun only, dynamic only, which sprites are lit.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/lit-smoke-sprites-before.jpg",
    "caption": "Before: Smoke with its painted color (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/lit-smoke-sprites-after.jpg",
    "caption": "After: Smoke sampling the surrounding light field (t3_stamp) Controlled renderer sprite: distance 120, radius 36, count 1. Particle lighting mix 1, scale 1, floor 0.03. Fog grid enabled. Small background effect differences remain in the repeat control (mean 0.041/255), compared with a lighting change of 16.39/255."
   }
  ]
 },
 "effects/light-from-sparks-and-fire": {
  "group": "Effects and destruction · Fire, sparks and explosions",
  "title": "Light from sparks and fire",
  "cvar": "r_fxLights",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Light from sparks and fire",
    "html": "<p>Sparks, blaster bolts, fire and flashes in stock effects are bright on screen, but most of them light nothing around them. With this, glowing effect sprites become short-lived lights: a fire tints the wall next to it, a shower of sparks flickers on the floor. Nearby sprites share one light, only the brightest are kept, and these lights cast no shadows, so they stay cheap. Effects that already carry their own light are left alone. Needs <code>r_forwardPlus 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light (a few extra lights in the Forward+ list).</p>\n<ul><li><code>r_fxLights 0</code> — 1 on.</li><li><code>r_fxLightsMax 16</code> — most effect lights at once.</li><li><code>r_fxLightsScale 7</code> — how far the light reaches for a given glow.</li><li><code>r_fxLightsMerge 64</code> — sprites closer than this (in units) share one light.</li></ul>\n<p><strong>Compare:</strong> <code>r_fxLightsCompare</code> — 2 off (no split screen: a light reaches both sides).</p>\n<div class=\"how\"><h3>How it works</h3><p>Every frame the glowing (additive) effect sprites are collected, their brightness is estimated from color and size (stock fires use measured values from the effect tables), sprites close to each other are merged, and the brightest groups become point lights whose reach grows with the square root of their power.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-fx-upgrades.md#1-fx-lights-r_fxlights\" target=\"_blank\" rel=\"noopener\">rend2-fx-upgrades.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/light-from-sparks-and-fire-before.jpg",
    "caption": "Before: Fire sprite without an extracted light (t3_stamp)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/light-from-sparks-and-fire-after.jpg",
    "caption": "After: Fire lights nearby surfaces (t3_stamp) Authored stationary sprite with the stock fire2 shader, radius 24, color 1/0.25/0.05. Effect-light scale 28 (default 7), maximum 32, exposure +1. Area lights, SSGI and volumetric fog bypassed."
   }
  ]
 },
 "effects/heat-haze": {
  "group": "Effects and destruction · Fire, sparks and explosions",
  "title": "Heat haze",
  "cvar": "r_fxDistortion",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Heat haze",
    "html": "<p>Hot air above fire, explosions and muzzle flashes bends what is behind it, and explosions with a shock ring push a ripple through the scene. Stock effects have no such layer; this adds it to effects recognized as fire, explosions, flashes and shock waves. The haze is weaker far away and doesn't show through walls.</p>\n<p class=\"cost\"><strong>Cost:</strong> light (one half-resolution pass and one full-screen pass when such effects are on screen).</p>\n<ul><li><code>r_fxDistortion 0</code> — 1 on; needs <code>vid_restart</code>.</li><li><code>r_fxDistortionStrength 1</code> — amount of distortion.</li><li><code>r_fxDistortionMax 96</code> — most distorting sprites at once.</li></ul>\n<p><strong>Compare:</strong> <code>r_fxDistortionCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>The recognized sprites draw a field of small screen offsets (rising noise for heat, an expanding ring for shock waves) into a half-resolution buffer; one pass then shifts the image by that field.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-fx-upgrades.md#2-heat-haze--distortion-r_fxdistortion\" target=\"_blank\" rel=\"noopener\">rend2-fx-upgrades.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/heat-haze-before.jpg",
    "caption": "Before: Fire sprite without heat distortion (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/heat-haze-after.jpg",
    "caption": "After: Heat distortion bends the sprite and background (t2_rogue) Controlled stationary authored sprite using the stock fire2 shader. Distortion strength 4 for visibility; all additional FX layers, GPU particles and extracted lights bypassed. Camera and effect are frozen for the comparison."
   }
  ]
 },
 "effects/extra-sparks-and-embers": {
  "group": "Effects and destruction · Fire, sparks and explosions",
  "title": "Extra sparks and embers",
  "cvar": "r_fxGpuParticles",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Extra sparks and embers",
    "html": "<p>Blaster impacts on metal, explosions and spark showers throw extra sparks that fly, fall, bounce off floors and walls and stretch with their speed; explosions and fires release glowing embers that drift up and swirl. The original effect is still drawn as before; this adds detail on top. The particles run on the graphics card, so thousands cost little. Needs a GL 4.3 card and <code>r_gl43 1</code>; otherwise the setting does nothing.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_fxGpuParticles 0</code> — 1 on; needs <code>vid_restart</code>.</li><li><code>r_fxGpuParticlesDensity 1</code> — amount of extra particles, 0–4.</li></ul>\n<p><strong>Compare:</strong> <code>r_fxGpuParticlesCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>When an effect is played, the game tells the renderer what kind of effect it is. The renderer adds new particles to a pool of 8192 on the graphics card, which moves them with gravity, drag and swirling turbulence and bounces them off whatever is visible on screen.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-fx-upgrades.md#3-gpu-secondary-particles-r_fxgpuparticles\" target=\"_blank\" rel=\"noopener\">rend2-fx-upgrades.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/extra-sparks-and-embers-before.jpg",
    "caption": "Before: Stock thermal explosion only (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/extra-sparks-and-embers-after.jpg",
    "caption": "After: Secondary GPU sparks and embers (t2_rogue) Stock thermal/explosion effect spawned at distance 130. Secondary-particle density 4; additional FX layers, distortion and extracted sprite lights bypassed. Frozen at 35 frames after the event."
   }
  ]
 },
 "effects/fuller-impacts-and-explosions": {
  "group": "Effects and destruction · Fire, sparks and explosions",
  "title": "Fuller impacts and explosions",
  "cvar": "r_fxLayering",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Fuller impacts and explosions",
    "html": "<p>Many stock impacts and explosions are missing parts a modern game would show: a blaster hit on metal has no sparks, a hit on stone raises no dust, an explosion lights nothing and leaves no mark. This recognizes stock impacts and explosions and adds only what each one lacks: sparks, dust kicked up from the surface, a short flash of light, a shock ripple and a scorch mark. Flesh, water, glass, saber and Force effects are never changed. Sparks and dust need a GL 4.3 card (<code>r_gl43 1</code>), the light needs <code>r_forwardPlus 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_fxLayering 0</code> — 1 on; needs <code>vid_restart</code>. Works in single player and multiplayer.</li></ul>\n<p><strong>Compare:</strong> <code>r_fxLayeringCompare</code> — 2 off (no split screen: lights and marks belong to the whole scene).</p>\n<div class=\"how\"><h3>How it works</h3><p>Effects are recognized by their file names (for example <code>blaster/wall_impact</code> or <code>explosions/explosion1</code>), and the effect's own parts are checked, so a layer is added only when the effect doesn't have one already. The added parts use the same systems as <a href=\"#f/effects/extra-sparks-and-embers\">extra sparks</a>, <a href=\"#f/effects/heat-haze\">heat haze</a>, <a href=\"#f/effects/light-from-sparks-and-fire\">light from sparks and fire</a> and the game's decals.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-fx-upgrades.md#4-auto-layering-r_fxlayering\" target=\"_blank\" rel=\"noopener\">rend2-fx-upgrades.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fuller-impacts-and-explosions-before.jpg",
    "caption": "Before: Stock thermal explosion (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fuller-impacts-and-explosions-after.jpg",
    "caption": "After: Missing effect layers added (t2_rogue) Two replays of stock thermal/explosion at distance 130, captured 10 frames after each trigger. Additional GPU detail and standalone distortion bypassed; the layering supplies its own missing layers. Effect randomness and timing can differ between the replays."
   }
  ]
 },
 "effects/motion-blurred-sparks": {
  "group": "Effects and destruction · Fire, sparks and explosions",
  "title": "Motion-blurred sparks",
  "cvar": "r_fxMotionBlur",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Motion-blurred sparks",
    "html": "<p>A spark, ember or bit of debris that crosses the screen in one frame used to show as a dot jumping from place to place. With this, fast particles are drawn as short streaks along the way they moved since the last frame, counting both their own speed and the camera's turn, so they look like a camera saw them. A streak is as bright in total as the dot it replaces, so nothing gets brighter, and particles still fade softly where they touch walls. Slow particles and smoke stay as they were. Works on the effect sprites and on the <a href=\"#f/effects/extra-sparks-and-embers\">extra sparks</a>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_fxMotionBlur 0</code> — 1 on.</li><li><code>r_fxMotionBlurShutter 0.5</code> — streak length as a fraction of the last frame's motion, 0–1.</li><li><code>r_fxMotionBlurMax 64</code> — longest streak in pixels.</li></ul>\n<p><strong>Compare:</strong> <code>r_fxMotionBlurCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>The game tells the renderer where each sprite was last frame; the renderer projects both positions with this and last frame's camera and stretches the sprite between them, dimming it by how much longer it got.</p></div>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-fx-upgrades.md#5-particle-motion-blur-r_fxmotionblur\" target=\"_blank\" rel=\"noopener\">rend2-fx-upgrades.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/motion-blurred-sparks-before.jpg",
    "caption": "Before: Particle motion blur bypassed (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/motion-blurred-sparks-after.jpg",
    "caption": "After: Particle motion blur enabled (t2_rogue) Adjacent-frame stills; the animation compares both modes within each frame. Particle shutter 1, max 96 pixels, fixedtime 16, GPU density 4."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/motion-blurred-sparks-comparison.gif",
    "caption": "Animated comparison: before left, after right (t2_rogue)"
   }
  ]
 },
 "effects/fire-reacts-to-force-push-and-pull": {
  "group": "Effects and destruction · Stock FX upgrade",
  "title": "Fire reacts to Force Push and Pull",
  "cvar": "fx_fireForce",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Fire reacts to Force Push and Pull",
    "html": "<p>Force Push bends the flame away from the caster. Force Pull draws it toward the caster. The base stays close to the burner while loose smoke and sparks travel with the gust. A strong cast at close range can briefly put out the flame and its dynamic light. The flame relights on its own while the emitter is running.</p>\n<p><code>fx_fireForce 1</code> enables this by default with the updated <a href=\"#f/effects/stock-fire-exhaust-and-explosions\">stock FX pack</a>. Set it to <code>0</code> for a live comparison. In single player, both the player and NPCs can affect fire. Mod authors can enable the response per flame, smoke, spark or light primitive using <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-stock-fx-upgrade.md#force-push-and-pull\" target=\"_blank\" rel=\"noopener\"><code>fireResponse</code></a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/force-fire-push.jpg",
    "caption": "Force Push from an NPC bends the flame to the right."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/force-fire-pull.jpg",
    "caption": "Force Pull from the same NPC bends the flame to the left."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/force-fire-blowout.jpg",
    "caption": "A strong player Push snuffs out a brazier on kor1."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/force-fire-relight.jpg",
    "caption": "The same brazier after the flame and its dynamic light recover."
   }
  ]
 },
 "effects/stock-fire-exhaust-and-explosions": {
  "group": "Effects and destruction · Stock FX upgrade",
  "title": "Stock fire, exhaust and explosions",
  "cvar": "",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Stock fire, exhaust and explosions",
    "html": "<p>The optional <code>~rend2_stock_fx.pk3</code> updates 66 stock effect definitions and includes the earlier <a href=\"#f/effects/animated-explosion-smoke-and-steam\">smoke and steam pack</a>. Warm and cool torches have distinct flame shapes and rising smoke. The early fireball uses its own atlas. Mines, detpacks and large scripted blasts have separately tuned lingering smoke. An additive hot trail and detached smoke puffs give rocket and jetpack exhaust different lifetimes. Ship exhaust and swoop boost use tuned age curves.</p>\n<p>Put the PK3 in <code>GameData/base</code> or the active mod directory and keep the <code>~</code> prefix for load priority. Run <code>exec rend2_stock_fx.cfg</code> and <code>vid_restart</code> to enable the render and client switches. The original authored pack supplies the Korriban entity override that selects the baked-light torch variant.</p>\n<p>In the hidden SP stress test with 24 emitters, main-view GPU time for the mini flame jet went from 3.31–3.34 to 2.97–3.03 ms. Rocket exhaust reduced recorded draw-list entries from 120–127 to 79–91. Its GPU ranges overlapped. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-stock-fx-upgrade.md\" target=\"_blank\" rel=\"noopener\">Installation, pack coverage and all four stress tests</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-torch-before.jpg",
    "caption": "Before: Warm torch using the previous authored pack."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-torch-after.jpg",
    "caption": "After: The updated flame silhouette and rolling smoke."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-blue-torch-before.jpg",
    "caption": "Before: Blue torch using the previous authored pack."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-blue-torch-after.jpg",
    "caption": "After: Blue flame atlas and a separately fading plume."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-mini-jet-before.jpg",
    "caption": "Before: A staged mini flame jet using the previous pack."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-mini-jet-after.jpg",
    "caption": "After: The same jet with an animated hot core and fewer particles."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-exhaust-before.jpg",
    "caption": "Before: A stress bank of staged rocket exhaust emitters."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-exhaust-after.jpg",
    "caption": "After: The same bank with detached soot puffs and a shorter hot trace."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-detpack-before.jpg",
    "caption": "Before: Detpack explosion with the previous authored effects."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-detpack-after.jpg",
    "caption": "After: Detpack explosion with the updated fireball and lingering smoke."
   }
  ]
 },
 "effects/stock-arcs-sparks-water-and-dust": {
  "group": "Effects and destruction · Stock FX upgrade",
  "title": "Stock arcs, sparks, water and dust",
  "cvar": "",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Stock arcs, sparks, water and dust",
    "html": "<p>Power bolts keep their bright core and add short electric forks. Blue sparks use fewer redundant sprites and can use the GPU spark pool. The spark explosion's smoke children now point to their stock files.</p>\n<p>Water splashes pair short-lived spray with a ring aligned to the contact plane. Projectile impacts reuse the water entry event and ripple impulse. Waterfall contact spray works alongside the existing mist. Acid and lava retain their own color and fading. Rock impacts, falling dust and cold breath use animated puffs.</p>\n<p>With 24 emitters in hidden SP on Hoth3, main-view GPU time for blue sparks went from 3.13–3.80 to 2.90–2.99 ms on an RTX 2060. The water scene went from 3.05–3.11 to 3.31–3.44 ms with the new ring and animated spray cloud. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-stock-fx-upgrade.md\" target=\"_blank\" rel=\"noopener\">Stock effect pack and test setup</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-powerbolt-before.jpg",
    "caption": "Before: Staged power bolt with its previous light and two lines."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-powerbolt-after.jpg",
    "caption": "After: Short electrical forks along the same core."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-blue-sparks-before.jpg",
    "caption": "Before: A stress bank of 24 blue spark emitters."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-blue-sparks-after.jpg",
    "caption": "After: The same bank with fewer redundant CPU sprite particles."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-water-impact-before.jpg",
    "caption": "Before: Staged stock water impact."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-water-impact-after.jpg",
    "caption": "After: Shorter spray and an aligned expanding ring."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-falling-dust-before.jpg",
    "caption": "Before: Staged dustfall effect with its stock smoke texture."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-falling-dust-after.jpg",
    "caption": "After: The same effect with animated drifting dust."
   }
  ]
 },
 "effects/material-impacts-and-weapon-effects": {
  "group": "Effects and destruction · Stock FX upgrade",
  "title": "Material impacts and weapon effects",
  "cvar": "fx_stockMaterialImpacts",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Material impacts and weapon effects",
    "html": "<p>The impact trace selects directional metal sparks, a mineral dust puff or a short glass glint. Weapon-specific contact flashes, sounds and marks still play. The pack also updates saber contact sparks and steam, Force Lightning and Drain accents, and the Disruptor impact ring.</p>\n<ul><li><code>fx_stockMaterialImpacts 1</code> adds material-specific details to supported blaster and projectile wall hits.</li><li><code>fx_stockSaberTrail 1</code> fades the older edge, avoids stretched segments after large steps, and clips the SP blade to a solid hit.</li><li><code>fx_stockSaberCore 1</code> stabilizes the glow and core width during ignition.</li><li><code>fx_stockDisruptor 1</code> adds a brief warm halo between the existing start and impact positions of primary and charged shots.</li></ul>\n<p>The four client controls default to off and apply live. Hidden SP captured live saber swings and Disruptor shots. Material-specific sprites were also staged directly for inspection. Both SP and MP client modules built in Release x64. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-stock-fx-upgrade.md#client-controls\" target=\"_blank\" rel=\"noopener\">Compatibility and supported wall hits</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-disruptor-before.jpg",
    "caption": "Before: Live Disruptor shot at a console."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-disruptor-after.jpg",
    "caption": "After: The same shot with the warm halo on the traced beam."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-saber-before.jpg",
    "caption": "Before: Live swing with the legacy blade and trail."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-saber-after.jpg",
    "caption": "After: Live swing with the revised blade and trail settings."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-saber-contact-before.jpg",
    "caption": "Before: Staged saber block using the original effects."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-saber-contact-after.jpg",
    "caption": "After: Revised spark trails and soft contact smoke."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-impact-metal.jpg",
    "caption": "Directional metal sparks. Direct EFX preview on Hoth3."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-impact-stone.jpg",
    "caption": "Mineral impact dust. Direct EFX preview on Hoth3."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-impact-glass.jpg",
    "caption": "Short glint for glass impacts. Direct EFX preview on Hoth3."
   }
  ]
 },
 "effects/authored-particle-motion-and-materials": {
  "group": "Effects and destruction · Authoring and rendering",
  "title": "Authored particle motion and materials",
  "cvar": "fx_modernMotion",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Authored particle motion and materials",
    "html": "<p>An EFX can give a smoke puff its own drag, curl, lift and wind response. Age curves control its size, opacity and brightness. The renderer blends adjacent frames of an authored sprite atlas. Six baked direction maps make the changing smoke shape respond to the scene's main light direction.</p>\n<ul><li><code>fx_modernMotion 1</code> enables the authored forces and age curves.</li><li><code>r_fxFlipbook 1</code> plays and blends the atlas. With the switch off the material uses its still frame.</li><li><code>r_fxSixWay 1</code> enables directional shading when the material supplies the maps.</li><li><code>fx_modernWorld 1</code> lets particles with <code>worldResponse</code> react to nearby motion and a Force Push. It also enables the separate surface-aware blaster detail.</li><li><code>r_fxGpuParticleRange 1</code> lets the existing OpenGL 4.3 GPU spark, ember and dust pool skip inactive blocks at its ends. Overlapping bursts and pool wrap can keep the range wide.</li></ul>\n<p>These switches default to off. The sample PK3 contains opt-in recipes and original art. The separate stock FX pack applies selected techniques to the stock effect paths. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-modern-vfx.md\" target=\"_blank\" rel=\"noopener\">Authoring syntax and SP preview commands</a> · <a href=\"#f/effects/stock-fire-exhaust-and-explosions\">Stock FX pack</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-motion-before.jpg",
    "caption": "Before: Sample smoke with stock particle motion."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-motion-after.jpg",
    "caption": "After: The same sample recipe with authored flow and age curves enabled."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-flipbook-before.jpg",
    "caption": "Before: Still fallback on the sample smoke material."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-flipbook-after.jpg",
    "caption": "After: Age-driven flipbook playback on the same effect."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-six-way-before.jpg",
    "caption": "Before: Sample smoke under the fixed test light, directional masks off."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-six-way-after.jpg",
    "caption": "After: Six-way shading enabled under the same light."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-force-field-before.jpg",
    "caption": "Before: Sample smoke without world response."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-force-field-after.jpg",
    "caption": "After: The same sample smoke responding to a staged Force Push field."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-trail-shape-before.jpg",
    "caption": "Before: Sample sparks with particle history trails off."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-trail-shape-after.jpg",
    "caption": "After: The same sparks with their authored trails enabled."
   }
  ]
 },
 "effects/particle-ribbon-batching": {
  "group": "Effects and destruction · Authoring and rendering",
  "title": "Particle ribbon batching",
  "cvar": "r_fxTrailBatching",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Particle ribbon batching",
    "html": "<p>An authored trail connects recent particle positions into a tapered ribbon. With batching enabled, compatible additive ribbons share a vertex pair between adjacent segments and send each ribbon as one indexed surface. The original UVs, colors, widths and triangles are retained.</p>\n<p>Set <code>fx_modernTrails 1</code> to draw authored ribbons and <code>r_fxTrailBatching 1</code> to batch them. Both default to off and apply live. Alpha-blended, depth-writing, multi-pass and cross-fog ribbons keep segment submission. Each batched ribbon sorts as one surface. The existing 192-segment budget still applies.</p>\n<p>On Hoth3 at 960 × 540 on an RTX 2060, 24 staged trails filled that budget with 192 segments from 18 ribbons. Two runs per mode collected 118 frames per run. Total draw-list items fell from 334 to 160. CPU main-view record and submission fell from 3.830–4.051 ms to 2.323–2.351 ms. Main-view GPU time fell from 4.793–5.056 ms to 3.202–3.249 ms.</p>\n<p>Six pixels in the trail region changed by one display code. The alpha fallback matched exactly. In a separate OpenGL 3.2 run with per-surface transparency sorting off, the original additive draws were already coalesced. In that case total draw items stayed at 120 and polygon submissions dropped from 197 to 23. <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-modern-vfx.md#ribbon-draw-batching\" target=\"_blank\" rel=\"noopener\">Benchmark and capture commands</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-ribbon-batch-before.jpg",
    "caption": "Before: 24 staged ribbons with segment submission."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/fx-public-ribbon-batch-after.jpg",
    "caption": "After: The same frozen ribbons with one indexed surface per compatible ribbon."
   }
  ]
 },
 "effects/breaking-objects-fracture": {
  "group": "Effects and destruction · Destruction",
  "title": "Breaking objects (fracture)",
  "cvar": "r_fracture",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Breaking objects (fracture)",
    "html": "<p>Breakable crates, rocks, barrels and glass used to vanish and throw out a handful of ready-made chunk models that had nothing to do with their shape. With this, the object itself breaks: it is cut into pieces of its own surface, so the pieces keep its textures, and each piece falls, tumbles, bounces and comes to rest on the ground. How it breaks depends on the material: stone cracks into chunks that are smaller near the hit, wood splits into long splinters, metal tears into a few dented pieces, and glass cracks out from the hit into shards. Works for <code>func_breakable</code>, <code>misc_model_breakable</code> and <code>func_glass</code>, in SP and MP.</p>\n<p class=\"cost\"><strong>Cost:</strong> light. Breaking takes a few milliseconds of CPU once; after that the pieces cost about as much as the same number of small models.</p>\n<ul><li><code>r_fracture 0</code> — 1 on.</li><li><code>r_fractureDetail 1</code> — how many pieces, 0.25–4.</li><li><code>r_fractureMaxPieces 160</code> — the most pieces at a time; the oldest go first.</li><li><code>r_fractureLifetime 25</code> — seconds before pieces sink into the ground and vanish.</li><li><code>r_fractureMaterial 1</code> — also tell the material from the surface's texture, not only from the map; 0 uses the map's setting only.</li><li><code>r_fractureSelfCollision 1</code> — pieces bump into each other; 0 lets them pass through.</li></ul>\n<p><strong>Compare:</strong> <code>r_fractureCompare 2</code> — the stock chunks. No split screen: an object breaks one way.</p>\n<div class=\"how\"><h3>How it works</h3><p>When a breakable dies, the game tells the renderer which model broke, where it was hit and from which side. The renderer cuts the model into cells (a Voronoi split, with a pattern chosen by the material), wraps each cell in the original surface and caps the cut faces with the object's main texture. The pieces are rigid bodies with mass and spin, thrown by the hit, and they roll and slide on the level with friction and come to rest. They hit the level and solid objects such as doors, not players or NPCs, and they never hurt or push anything: they are only drawn. Anything that can't be broken this way breaks the stock way.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_fractureInfo</code> — pieces on screen and the cost of the last break.</li><li><code>r_fractureDebug 1</code> — why a break was refused, and every piece in <code>r_fractureInfo</code>.</li><li><code>r_fractureProp &lt;model&gt; [material]</code>, <code>r_fractureProp pane</code>, then <code>r_fractureProp break</code> — place a model or a glass pane in front of you and break it (cheat).</li><li><code>r_fractureTest [material]</code> — break a copy of the breakable in front of you (cheat).</li><li><code>r_fractureClear</code> — remove all pieces.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-fracture.md\" target=\"_blank\" rel=\"noopener\">rend2-fracture.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/breaking-objects-fracture-stone.gif",
    "caption": "Stone: a desert rock breaks into 29 chunks, finer near the hit (ffa3)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/breaking-objects-fracture-wood.gif",
    "caption": "Wood: an Imperial crate splits into long splinters (ffa3)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/breaking-objects-fracture-metal.gif",
    "caption": "Metal: Imperial barrels tear into a few dented pieces (ffa3)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/breaking-objects-fracture-glass.gif",
    "caption": "Glass: a frosted pane cracks out from the hit into 46 shards (ffa3)"
   }
  ]
 },
 "fog/volumetric-fog": {
  "group": "Fog, sky and atmosphere · Fog and haze",
  "title": "Volumetric fog",
  "cvar": "r_volumetricFog",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Volumetric fog",
    "html": "<p>The original fog only fades surfaces toward a color with distance. Volumetric fog fills the space itself: sun beams fall through windows and are cut by shadows, sabers and blaster bolts glow in the haze around them, and lamps light the fog near them.</p>\n<p>It lights the fog a map already has (its fog volumes). <strong>A map without fog shows nothing new</strong> until you add a fog source: <a href=\"#f/fog/ground-haze\">ground haze</a>, <a href=\"#f/weather/rain-haze\">rain haze</a> or authored <a href=\"#f/fog/local-fog-volumes-mod-authors\">local fog</a>. Sun beams need realtime sun (<a href=\"#f/shadows/sun-shadows\"><code>r_forceSun 1</code></a> on stock maps).</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; fine grids and the extra options below can make it heavy.</p>\n<ul><li><code>r_volumetricFog 0</code> <em>(restart)</em> — <strong>0</strong> off. <strong>1</strong> Rend2's original volumetric fog: fog lit only by the map's baked light, no sun beams or dynamic lights (see <em>Original Rend2 fog</em> below). <strong>2</strong> the volumetric fog described here.</li><li><code>r_volumetricFogQuality 1</code> <em>(restart)</em> — 0 low, 1 medium, 2 high: the size of the 3D grid the fog is computed in.</li><li><code>r_volumetricFogSunScale 1</code> — strength of sunlight in fog (beams).</li><li><code>r_volumetricFogDlightScale 1</code> — strength of dynamic lights in fog.</li><li><code>r_volumetricFogStaticScale 1</code> — strength of the map's baked light in fog.</li><li><code>r_volumetricFogAnisotropy 0.2</code> — how much fog glows when you look toward a light: 0 the same from every side, higher brighter toward the light (stronger beams against the sun), negative brighter with the light behind you.</li><li><code>r_volumetricFogDlightShadows 1</code> — dynamic lights cast shadows into fog (needs <code>r_dlightMode 2</code>).</li><li><code>r_volumetricFogBloom 0</code> — let bright fog glow add to bloom.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricFogCompare 2</code> — no fog grid: surfaces get their own fog again (as with <code>r_volumetricFog 1</code>). No split screen: opaque surfaces get their fog either from one composite of the whole view or from their own fog passes.</p>\n<p>The features below build on the fog grid and can be split: their compare cvars split the grid by screen column, so the line is about one fog cell wide.</p>\n<div class=\"how\"><h3>How it works</h3><p>The space in front of the camera is divided into a 3D grid of small cells shaped to the view (froxels: frustum voxels). Every frame each cell gets its fog density and the light that reaches it — baked light from the map's light grid, the sun with its shadow maps, dynamic lights with theirs — and then light and fog are summed along each view ray. Where the map's baked light includes the sun, that part is replaced by the realtime sun, so it can cast beams. The grid is coarse, so results are jittered and averaged over frames.</p></div>\n<ul><li><code>r_volumetricFogGridScale 0</code> <em>(restart)</em> — screen pixels per cell; 0 from the quality.</li><li><code>r_volumetricFogSlices 0</code> <em>(restart)</em> — depth slices; 0 from the quality.</li><li><code>r_volumetricFogFar 0</code> — how far the grid reaches; 0 automatic (4096). Beyond it, the last slice is extended.</li><li><code>r_volumetricFogTemporal 1</code> — jitter and average over frames; 0 is noisier but reacts instantly.</li><li><code>r_volumetricFogHistoryWeight 0.9</code> — how much history to keep.</li><li><code>r_volumetricFogReset 0</code> — set by the game to clear history after a camera cut.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 1..29</code> — density, sun (unshadowed / shadowed), dynamic lights, baked light, scattering, transmittance, history, slices, density by source (map fog, ground haze, noise, local volumes, effects), dynamic lights per cell. Later numbers are listed in the sections below.</li><li><code>r_volumetricFogFreeze 1</code> — freeze the current fog volume and camera.</li><li><code>r_vfog</code> — inspect or change the fog state.</li></ul>\n<h3 class=\"sub\">Original Rend2 fog (<code>r_volumetricFog 1</code>)</h3>\n<p><em>Original Rend2 feature.</em> <code>r_volumetricFog 1</code> keeps Rend2's own volumetric fog: the map's fog volumes are lit by its baked light only, with no sun beams, shadows or dynamic lights. It is still used for views without the new fog grid (portals, mirrors, sky portals).</p>\n<p class=\"cost\"><strong>Cost:</strong> medium.</p>\n<ul><li><code>r_volumetricFogSamples 48</code> <em>(restart)</em> — samples per ray; fewer is faster but banded.</li><li><code>r_volumetricFogDefaultScale 1.0</code> <em>(restart)</em> — density of fog volumes that don't set their own scale.</li><li><code>r_volumetricFogScale 1.0</code> — temporary density multiplier (not saved).</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-volumetric-fog.md\" target=\"_blank\" rel=\"noopener\">rend2-volumetric-fog.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/volumetric-fog-before.jpg",
    "caption": "Before: Original surface fog (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/volumetric-fog-after.jpg",
    "caption": "After: Volumetric fog grid with sun lighting (vjun1)"
   }
  ]
 },
 "fog/ground-haze": {
  "group": "Fog, sky and atmosphere · Fog and haze",
  "title": "Ground haze",
  "cvar": "r_volumetricFogHeight",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Ground haze",
    "html": "<p>Low mist that is thick near the ground and thins with height, on any map, without fog brushes. A simple way to get visible beams on maps without fog. Needs <code>r_volumetricFog 2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_volumetricFogHeight 0</code> — 1 on.</li><li><code>r_volumetricFogHeightOpaqueDistance 3000</code> — at ground level, the distance where the haze becomes opaque. Lower is thicker.</li><li><code>r_volumetricFogHeightFalloff 256</code> — how quickly it thins with height; larger means a taller layer.</li><li><code>r_volumetricFogHeightColor \"0.7 0.75 0.8\"</code> — haze color.</li><li><code>r_volumetricFogHeightBase auto</code> — world height of the ground; auto picks the lowest floor (a map's <code>env.json</code> can override it).</li><li><code>r_volumetricFogHeightMaxDensity 1</code> — density cap below the base height.</li><li><code>r_volumetricFogHeightTopHeight 0</code> — height where the haze fades out completely; 0 never.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricFogHeightCompare</code> — 1 split screen, 2 off.</p>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 12</code> — ground-haze density.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/ground-haze-before.jpg",
    "caption": "Before: Height fog disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/ground-haze-after.jpg",
    "caption": "After: Height fog enabled (yavin1b)"
   }
  ]
 },
 "fog/uneven-fog": {
  "group": "Fog, sky and atmosphere · Fog and haze",
  "title": "Uneven fog",
  "cvar": "r_volumetricFogNoise",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Uneven fog",
    "html": "<p>Breaks uniform fog into drifting patches and wisps, so mist looks less like a smooth wall. Choose which fog sources get it.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_volumetricFogNoise 0</code> — add bits: <strong>1</strong> ground haze, <strong>2</strong> map fog volumes, <strong>4</strong> whole-map fog, <strong>8</strong> local volumes marked for noise. Example: <code>3</code> for ground haze and map fog.</li><li><code>r_volumetricFogNoiseScale 4096</code> — size of the large patches, in world units.</li><li><code>r_volumetricFogNoiseContrast 1</code> — patchiness: 0 uniform, 1 between none and double density, higher sparser clumps. Average density stays the same.</li><li><code>r_volumetricFogNoiseWind \"0 0 0\"</code> — drift speed and direction, world units per second.</li><li><code>r_volumetricFogNoiseDetailScale 900</code>, <code>r_volumetricFogNoiseDetailContrast 0</code> — a second, finer noise layer; 0 contrast turns it off (cheaper).</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricFogNoiseCompare</code> — 1 split screen (uniform fog left), 2 off.</p>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 13..15</code> — noise, density without and with noise.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/uneven-fog-before.jpg",
    "caption": "Before: Uniform map fog (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/uneven-fog-after.jpg",
    "caption": "After: Spatial patches in the map fog (vjun1)"
   }
  ]
 },
 "fog/lamps-lighting-the-fog": {
  "group": "Fog, sky and atmosphere · Light in fog",
  "title": "Lamps lighting the fog",
  "cvar": "r_volumetricAreaLights",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Lamps lighting the fog",
    "html": "<p>Glowing ceiling panels and light strips can light the air beneath them, instead of only glowing on their own surface. Needs <a href=\"#f/fog/volumetric-fog\">volumetric fog</a>, <a href=\"#f/lighting/lamp-shaped-lights-ltc\">Forward+ and lamp-shaped lights</a>: <code>r_forwardPlus 1</code>, <code>r_ltcAreaLights 1</code> (restart), then <code>r_volumetricAreaLights 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; depends on how many lamps reach the fog. Cached area-light shadows and fog self-shadowing add cost.</p>\n<ul><li><code>r_volumetricAreaLights 0</code> — <strong>0</strong> off, <strong>1</strong> area lights scatter in fog. Changes live; no restart.</li><li><code>r_ltcAutoAreaLights 1</code> — use confident lamp shapes from glow, emissive and surfacelight shaders when the map has no area-light file; <strong>2</strong> also accepts looser shapes. Use <code>r_ltcReloadLights</code> after changing this.</li><li><code>r_ltcIntensityScale 1</code> — brightness of these lamps, on surfaces and in fog.</li><li><code>r_volumetricFogDlightScale 1</code> — strength of all local lights in fog, including these lamps.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricAreaLightsCompare</code> — 1 split screen (no area-light scattering left), 2 off. Surface lighting, fog density and the baked-light baseline stay the same.</p>\n<p>The feature needs air to scatter in. A clear room may show very little; add <a href=\"#f/fog/ground-haze\">ground haze</a> or a local fog volume for a dusty interior. Legacy glow textures carry relative brightness, so stock lamps at scale 1 can be subtle beside the baked light. The examples below explicitly state any showcase settings. <code>r_volumetricEmission</code> is separate: it makes the gas itself glow. Saber fog keeps its existing behaviour.</p>\n<div class=\"how\"><h3>How it works</h3><p>The same rectangles used for surface lighting enter the fog's local-light lists. The rectangle's size, emitting side and distance set its contribution; four samples account for the scattering direction and available area-light shadows. Cached world and character shadows need <code>r_ltcStaticShadows</code>, <code>r_volumetricFogDlightShadows 1</code> and <code>r_dlightMode 2</code>. Lights without cached visibility remain unshadowed. Results are evaluated each frame, so switching the light leaves no temporal trail.</p></div>\n<p>The optional <a href=\"#f/lighting/material-lights-on-characters-and-moving-objects\">material-light shadow policy</a>, <code>r_emitterShadows 1</code> <em>(restart)</em>, instead selects rectangles using separate area, intensity, power and source-count limits. Its current world/model cubemaps are also used by enabled fog sources; the new pool does not require the legacy <code>r_ltcStaticShadows</code>/<code>r_dlightMode 2</code> path. It does not enable area-light scattering or material fog families by itself. Tube/saber fog keeps its existing shadow controls.</p>\n<p>Design notes and capture analysis: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-volumetric-area-lights.md\" target=\"_blank\" rel=\"noopener\">rend2-volumetric-area-lights.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/lamps-lighting-the-fog-before.jpg",
    "caption": "Before: Extracted ceiling lamps do not light the fog (hoth3). Showcase: uniform haze opaque distance 3000, lamp intensity scale 16, baked fog light scale 0.25; exposure +1. Identical settings in both images."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/lamps-lighting-the-fog-after.jpg",
    "caption": "After: The same stock glow lamps illuminate the air below them (hoth3). Only r_volumetricAreaLightsCompare changes from 2 to 0; supported player camera, stock textures, cached lamp shadows."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/lamps-lighting-the-fog-stock-before.jpg",
    "caption": "Stock settings, before: Area-light scattering disabled (hoth3). Original map fog; no added haze, lamp scale 1 and baked fog light scale 1; exposure +1."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/lamps-lighting-the-fog-stock-after.jpg",
    "caption": "Stock settings, after: Area-light scattering enabled (hoth3). The same lamps add a subtler glow to the original map fog; identical camera, surfaces and exposure."
   }
  ]
 },
 "fog/material-and-moving-lights-in-fog": {
  "group": "Fog, sky and atmosphere · Light in fog",
  "title": "Material and moving lights in fog",
  "cvar": "r_volumetricModelLights",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Material and moving lights in fog",
    "html": "<p>Animated signs, additional glow layers, curved light strips and glowing models can light <a href=\"#f/fog/volumetric-fog\">volumetric fog</a>. These sources are selected separately from the static <a href=\"#f/fog/lamps-lighting-the-fog\">lamp lights</a>. Needs <code>r_volumetricFog 2</code> and a scattering medium. All switches below default to <strong>0</strong>, change live and need no restart.</p>\n<p class=\"cost\"><strong>Cost:</strong> potentially heavy; animated texture sampling and skinned models add CPU work every frame. Enable the source families needed by the map.</p>\n<ul><li><code>r_volumetricShaderAnimation 0</code> — wave brightness, animated textures, moving texture coordinates, entity/vertex color and wave/move/bulge deforms of emitting surfaces.</li><li><code>r_volumetricShaderStages 0</code> — sum all glow/emissive layers of a material.</li><li><code>r_volumetricCompilerLights 0</code> — use <code>surfacelight</code> brightness and <code>lightColor</code> / <code>q3map_lightRGB</code> color hints, including materials without a glow stage.</li><li><code>r_volumetricModelLights 0</code> — glowing MD3 and Ghoul2 models, following their current pose, skins and shader overrides.</li><li><code>r_volumetricBrushLights 0</code> — glowing brush models, following doors and other movers.</li><li><code>r_volumetricPatchLights 0</code> — glowing curved BSP patches.</li><li><code>r_volumetricAdditiveLights 0</code> — additive material stages without a glow marker; environment reflection stages are excluded.</li><li><code>r_volumetricEmitterMaxLights 64</code> — additional light budget, 1–256 per view.</li><li><code>r_volumetricEmitterDistance 2048</code> — selection and maximum influence distance in map units.</li><li><code>r_volumetricCompilerScale 0.001</code> — conversion of old compiler brightness to relative light intensity. Compiler units are not nits.</li></ul>\n<p><strong>Compare:</strong> each source switch has a matching <code>Compare</code> cvar, for example <code>r_volumetricModelLightsCompare 2</code>: 0 normal, 2 disables that family. No split screen: source selection and budgets belong to the whole view. Animation, extra stages and compiler hints also apply to models, movers and patches when those geometry families are enabled.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each frame, emitting texture regions are sampled and fitted to small rectangles, grouped by connected geometry and surface orientation. These rectangles enter only the fog lighting lists; surface lighting keeps its existing sources. A successfully selected replacement suppresses the matching automatic static lamp in fog to avoid counting it twice. The new switches work independently of <code>r_volumetricAreaLights</code> and the LTC surface-light switches.</p></div>\n<p>These switches light the fog; they do not add direct light to characters or walls and do not update light probes. The new sources have no geometry-shadow cache, so they can leak through walls; media self-shadow and liquid absorption still apply. Texture sampling and planar fits approximate fine details. Video textures and camera-facing/text deforms are not reconstructed. Compiler sources may overlap light already baked into the map. SSGI, IBL and light emitted by glowing smoke are outside this feature; <code>r_volumetricEmission</code> keeps its existing self-glow behaviour.</p>\n<p>Design notes, map examples and validation: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-volumetric-material-lights.md\" target=\"_blank\" rel=\"noopener\">rend2-volumetric-material-lights.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-animation-before.jpg",
    "caption": "Before: Animated shader: wave and scrolling UV, t1_danger; r_volumetricShaderAnimationCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-animation-after.jpg",
    "caption": "After: Animated shader: wave and scrolling UV, t1_danger; r_volumetricShaderAnimationCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-stages-before.jpg",
    "caption": "Before: Multiple glow stages, t2_rancor; r_volumetricShaderStagesCompare 2 → 0; fog-light scale 4, opaque distance 1600, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-stages-after.jpg",
    "caption": "After: Multiple glow stages, t2_rancor; r_volumetricShaderStagesCompare 2 → 0; fog-light scale 4, opaque distance 1600, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-compiler-before.jpg",
    "caption": "Before: Compiler surfacelight, t2_dpred; r_volumetricCompilerLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-compiler-after.jpg",
    "caption": "After: Compiler surfacelight, t2_dpred; r_volumetricCompilerLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-models-before.jpg",
    "caption": "Before: Emissive MD3 model, t2_dpred; r_volumetricModelLightsCompare 2 → 0; fog-light scale 4, opaque distance 800, g 0.85."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-models-after.jpg",
    "caption": "After: Emissive MD3 model, t2_dpred; r_volumetricModelLightsCompare 2 → 0; fog-light scale 4, opaque distance 800, g 0.85."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-brushes-before.jpg",
    "caption": "Before: Emissive brush door, t2_dpred; r_volumetricBrushLightsCompare 2 → 0; fog-light scale 4, opaque distance 200, g 0.85."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-brushes-after.jpg",
    "caption": "After: Emissive brush door, t2_dpred; r_volumetricBrushLightsCompare 2 → 0; fog-light scale 4, opaque distance 200, g 0.85."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-patches-before.jpg",
    "caption": "Before: Tessellated BSP patch, t2_rogue; r_volumetricPatchLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-patches-after.jpg",
    "caption": "After: Tessellated BSP patch, t2_rogue; r_volumetricPatchLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-additive-before.jpg",
    "caption": "Before: Unmarked additive stage, t1_danger; r_volumetricAdditiveLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/material-fog-additive-after.jpg",
    "caption": "After: Unmarked additive stage, t1_danger; r_volumetricAdditiveLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7."
   }
  ]
 },
 "fog/shadows-inside-thick-fog": {
  "group": "Fog, sky and atmosphere · Dense fog and smoke",
  "title": "Shadows inside thick fog",
  "cvar": "r_volumetricSelfShadow",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Shadows inside thick fog",
    "html": "<p>In thick smoke or dense mist, the side facing the light should be bright and the far side dark, because the fog itself blocks light. Plain volumetric fog lets light through every cell unhindered, so dense clouds glow evenly. This makes the fog shadow itself.</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy.</p>\n<ul><li><code>r_volumetricSelfShadow 0</code> <em>(restart)</em> — <strong>0</strong> off, <strong>1</strong> from the sun, <strong>2</strong> from the sun and the strongest dynamic lights.</li><li><code>r_volumetricSelfShadowMaxLights 2</code> — dynamic lights for mode 2 (0–4).</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricSelfShadowCompare</code> — 1 split screen, 2 off (light bouncing below turns off with it).</p>\n<div class=\"how\"><h3>How it works</h3><p>For each fog cell the renderer samples density along a short ray toward the light and dims the light by what it passes through. More samples, longer rays and more lights cost more.</p></div>\n<ul><li><code>r_volumetricSelfShadowSamples 6</code> — samples along the sun ray (dynamic lights use half).</li><li><code>r_volumetricSelfShadowDistance 768</code> — length of that ray, in world units.</li><li><code>r_volumetricSelfShadowOutsideHeightFog 1</code> — beyond the ray, count ground haze analytically; 0 ignore it.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 40..45</code> — density, optical depth toward the sun, fog shadow, geometry shadow, both.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/shadows-inside-thick-fog-before.jpg",
    "caption": "Before: Unattenuated light through the fog (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/shadows-inside-thick-fog-after.jpg",
    "caption": "After: Dense fog blocks light inside itself (t3_hevil) Controlled local-fog fixture with three fixed test point lights. Self-shadow mode 2, three selected lights, 12 samples; multiple scattering bypassed."
   }
  ]
 },
 "fog/light-bouncing-inside-fog": {
  "group": "Fog, sky and atmosphere · Dense fog and smoke",
  "title": "Light bouncing inside fog",
  "cvar": "r_volumetricMultiScatter",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Light bouncing inside fog",
    "html": "<p>Real clouds and steam are white inside because light bounces around in them many times. With self-shadowing alone thick white fog gets unnaturally dark at its core. This adds back the light those bounces would bring, while dark smoke stays dark. Needs <code>r_volumetricSelfShadow 1</code> or <code>2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium.</p>\n<ul><li><code>r_volumetricMultiScatter 0</code> — <strong>0</strong> off, <strong>1</strong> for the sun, <strong>2</strong> for the sun and self-shadowed dynamic lights.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricMultiScatterCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>A few cheap extra scattering steps (\"octaves\") each let light penetrate deeper, with less energy and more evenly in all directions — an approximation of many bounces without tracing them.</p></div>\n<ul><li><code>r_volumetricMultiScatterOctaves 2</code> — extra steps, 1–3.</li><li><code>r_volumetricMultiScatterAttenuation 0.25</code> — how much deeper each step reaches; lower is deeper.</li><li><code>r_volumetricMultiScatterContribution 0.5</code> — light returned per step.</li><li><code>r_volumetricMultiScatterPhase 0.5</code> — how quickly the steps lose their direction.</li><li><code>r_volumetricMultiScatterLength 64</code> — typical size of a dense cloud; thin fog gets almost none.</li><li><code>r_volumetricMultiScatterShadowFill 0.25</code> — how far it may brighten geometry shadows inside thick fog (0–0.5).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 46..50</code> — single, multiple and combined scattering, their ratio, optical depth.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/light-bouncing-inside-fog-before.jpg",
    "caption": "Before: Self-shadowed fog with single scattering (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/light-bouncing-inside-fog-after.jpg",
    "caption": "After: Approximate multiple scattering brightens the cloud (t3_hevil) Controlled local-fog fixture with three fixed test point lights. Self-shadow mode 2 remains enabled; multiple-scattering mode 2."
   }
  ]
 },
 "fog/colored-fog-absorption": {
  "group": "Fog, sky and atmosphere · Dense fog and smoke",
  "title": "Colored fog absorption",
  "cvar": "r_volumetricFogRGBExtinction",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Colored fog absorption",
    "html": "<p>Normally fog dims everything behind it evenly, so it can only darken or tint by its own glow. With this, fog can absorb colors differently: deep water swallows red first and turns things blue-green, colored smoke tints the scene behind it.</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy (memory and time).</p>\n<ul><li><code>r_volumetricFogRGBExtinction 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_volumetricFogHeightExtinction \"1 1 1\"</code> — ground haze: relative absorption of red, green and blue.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricFogRGBCompare</code> — 1 split screen (gray absorption left), 2 gray absorption.</p>\n<p>Underwater fog and water/slime/lava already define their colors; this lets the fog keep them. Effect smoke stays neutral.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> <code>fogExtinctionColor 3 0.5 0.5</code> in a map fog shader, <code>\"Extinction\": [3,0.5,0.5]</code> in a local volume.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each fog cell stores three transparencies, one per color channel, instead of one; compositing then needs two draws.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 51..56</code> — absorption, transparency, color shift, difference, chroma, far transparency.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/colored-fog-absorption-before.jpg",
    "caption": "Before: Scalar extinction (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/colored-fog-absorption-after.jpg",
    "caption": "After: Per-channel extinction changes the fog and background colors (t3_hevil) Controlled local-fog fixture with three fixed test point lights. RGB extinction enabled; authored relative extinction 3/0.5/0.5. Multiple scattering stays enabled."
   }
  ]
 },
 "fog/glowing-gas": {
  "group": "Fog, sky and atmosphere · Dense fog and smoke",
  "title": "Glowing gas",
  "cvar": "r_volumetricEmission",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Glowing gas",
    "html": "<p>Lets fog and smoke glow by themselves: luminous gas, a fireball volume, hot smoke. It glows even with no lamp nearby, and adds to bloom, but doesn't light the surfaces around it. Stock content doesn't glow unless <code>fx_physicalizationEmission 1</code>; mods can author it.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_volumetricEmission 0</code> — global glow strength; 0 off, 1 as authored.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricEmissionCompare</code> — 1 split screen, 2 off.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> local fog volumes take <code>\"Emissive\": [r,g,b]</code> and <code>\"EmissiveDensity\": value</code>. In EFX <code>volumetricMedia</code> add <code>emissive 6 3 1.2</code>, <code>emissiveDensity 0.02</code> and optionally <code>emissiveTint 1</code>.</p>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 30..34</code> — scattered light, glow, both, integrated glow, history.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/effects/glowing-gas-before.jpg",
    "caption": "Before: Local fog without emission (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/effects/glowing-gas-after.jpg",
    "caption": "After: Warm light emitted inside the fog (t3_hevil) Authored local volume: emission 0.5/0.1/0.02, strength 1; sun and dynamic fog lighting disabled."
   }
  ]
 },
 "fog/local-fog-volumes-mod-authors": {
  "group": "Fog, sky and atmosphere · Fog volumes",
  "title": "Local fog volumes",
  "cvar": "",
  "rend2": "",
  "mod": true,
  "sections": [
   {
    "title": "Local fog volumes",
    "html": "<p>Place a pocket of steam, a low smoke bank or a box of dusty air on a map without recompiling it. Volumes are lit and shadowed like any other fog. Needs <code>r_volumetricFog 2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light for a few small volumes; many overlapping ones medium.</p>\n<p>Add a <code>FogVolumes</code> array to <code>cubemaps/&lt;map&gt;/env.json</code>:</p>\n<pre><code>{&quot;FogVolumes&quot;:[{&quot;Shape&quot;:&quot;sphere&quot;,&quot;Origin&quot;:[0,0,128],&quot;Radius&quot;:96,\n&quot;Opaque&quot;:250,&quot;Color&quot;:[0.55,0.55,0.58],&quot;Softness&quot;:0.6}]}</code></pre>\n<p><code>Origin</code> and <code>Radius</code> place it, <code>Opaque</code> is the distance at which it becomes opaque, <code>Color</code> its color. Boxes use <code>Size</code> and optional <code>Angles</code>; ellipsoids are also supported.</p>\n<p><strong>Compare:</strong> <code>r_fogVolumesCompare</code> — 1 split screen (no local volumes left), 2 off.</p>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 16..19</code> — local density, share, bounds, volumes per slice.</li><li><code>r_fogvol</code> — print volumes and statistics. <code>r_fogvol add ...</code> adds a test volume, <code>r_fogvol test &lt;count&gt; [spread]</code> a stress test, <code>r_fogvol remove &lt;index&gt; | clear</code> removes them, <code>r_fogvol slices</code> shows per-slice lists, <code>r_fogvol dump</code> prints test volumes as a <code>FogVolumes</code> array to paste into <code>env.json</code>.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/local-fog-volumes-mod-authors-before.jpg",
    "caption": "Before: Local fog volume disabled (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/local-fog-volumes-mod-authors-after.jpg",
    "caption": "After: Soft ellipsoidal fog bank (vjun1) Authored demonstration volume, not stock map content."
   }
  ]
 },
 "fog/different-kinds-of-fog-mod-authors": {
  "group": "Fog, sky and atmosphere · Fog volumes",
  "title": "Different kinds of fog",
  "cvar": "",
  "rend2": "",
  "mod": true,
  "sections": [
   {
    "title": "Different kinds of fog",
    "html": "<p>Steam, dust and dark smoke scatter light differently: steam is bright and glows toward the light, smoke absorbs. Fog sources can set this individually; without it the global <code>r_volumetricFogAnisotropy</code> applies.</p>\n<ul><li>Map fog shaders: <code>fogAlbedo 0.9 0.4 0.3</code> (share of light scattered rather than absorbed, per color) and <code>fogAnisotropy 0.6</code> (how strongly it glows toward the light), next to <code>fogParms</code>.</li><li>Local volumes: <code>\"Anisotropy\": 0.6</code>. Effect media: <code>anisotropy 0.6</code>.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 35..39</code> — absorption, albedo, scattering lobes, mixed anisotropy, sun phase.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/fog/different-kinds-of-fog-mod-authors-before.jpg",
    "caption": "Before: Both banks use the same neutral medium (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/fog/different-kinds-of-fog-mod-authors-after.jpg",
    "caption": "After: Dark and pale media with separate scattering settings (vjun1) Authored demonstration media, not stock map content."
   }
  ]
 },
 "sky/diffuse-skylight-preview": {
  "group": "Fog, sky and atmosphere · Sky",
  "title": "Diffuse skylight preview",
  "cvar": "r_skyDiffuse",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Diffuse skylight preview",
    "html": "<p>Light from the sky illuminates exposed surfaces in real time, even under overcast skies with direct sun disabled. The renderer samples how much sky a surface can see and weights each direction by the angle at which it meets the surface. An exposed roof catches the light, while the same roof shields the carriage below.</p>\n<p>This is the completed tool for checking skylight one frame at a time. It is intended for shot-by-shot review on prepared, unbaked maps in development builds that include the preview. Visibility uses static BSP geometry. The preview cost can vary considerably by shot.</p>\n<ul><li><code>r_skyDiffuse 0</code> is off by default. Set it to <code>1</code> and restart video to use a verified unbaked map profile in linear HDR.</li><li><code>r_skyDiffuseMode 0</code> bypasses the dome live. <code>1</code> shows the full render, <code>2</code> shows sky visibility and <code>3</code> isolates the dome contribution on supported surfaces.</li><li><code>r_skyDiffuseSun 0</code> controls the profile's separate direct sun. <code>r_skyDiffuseInfo</code> reports the loaded profile and renderer support.</li></ul>\n<p><a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-sky-diffuse-preview.md\" target=\"_blank\" rel=\"noopener\">Setup, capture commands and validation</a></p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/sky/diffuse-skylight-preview-before.jpg",
    "caption": "Before — diffuse sky dome bypassed on the open t1_rail roof in SP. Both captures use the same camera, fixed exposure, local lights and zeroed BSP lighting. Direct sun is off."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/sky/diffuse-skylight-preview-after.jpg",
    "caption": "After — diffuse light from the overcast sky reveals the roof's surface texture."
   }
  ]
 },
 "sky/atmosphere": {
  "group": "Fog, sky and atmosphere · Sky",
  "title": "Atmosphere",
  "cvar": "r_atmosphere",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Atmosphere",
    "html": "<p>In real air distant mountains and buildings turn pale and bluish, and the sky is brighter near the horizon. JKA draws the far distance as crisp as the near one. This adds that haze, and optionally replaces the painted skybox with a computed sky that matches the sun.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_atmosphere 0</code> — 1 on.</li><li><code>r_atmosphereAerialScale 1</code> — <strong>the main look setting.</strong> 1 is physically correct, but JKA views span only a few hundred metres of air, so the haze is barely visible. 8–30 makes it clearly visible.</li><li><code>r_atmosphereSky 0</code> — <strong>0</strong> keep the skybox, add horizon haze and sun glow. <strong>1</strong> blend skybox and computed sky. <strong>2</strong> computed sky only. Maps with sky portals always use 0.</li><li><code>r_atmosphereSkyBlend 0.5</code> — mode 1: share of the computed sky.</li><li><code>r_atmosphereStart 0</code> — no haze closer than this distance (world units).</li><li><code>r_atmosphereSunGlow 1</code> — mode 0: glow around the sun over the skybox. Lower it if the skybox's painted sun is elsewhere.</li></ul>\n<p><strong>Compare:</strong> <code>r_atmosphereCompare</code> — 1 split screen (original sky and distance left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>The renderer models two kinds of scattering along long view paths: air molecules (Rayleigh), which make the sky blue and distances bluish, and dust/haze (Mie), which makes a whitish glow around the sun. The result is applied to distant surfaces and the sky before volumetric fog.</p></div>\n<ul><li><code>r_atmosphereRayleigh 1</code>, <code>r_atmosphereMie 1</code>, <code>r_atmosphereOzone 1</code> — density of air, of haze, and of ozone (sky color only).</li><li><code>r_atmosphereMieG 0.8</code> — how tightly the haze glow hugs the sun.</li><li><code>r_atmosphereSunIntensity 1</code> — sun brightness.</li><li><code>r_atmosphereSunColor 1</code> — sun color: <strong>0</strong> the map's sun as seen above the atmosphere, <strong>1</strong> as seen on the ground, <strong>2</strong> white.</li><li><code>r_atmosphereSunSize 0.53</code> — sun disc size in degrees.</li><li><code>r_atmosphereUnitScale 0.03</code> — metres per world unit (a 64-unit player is about 1.8 m).</li><li><code>r_atmosphereGroundZ auto</code> — world height of the ground; auto picks the lowest floor.</li><li><code>r_atmosphereAltitude 0</code> — ground altitude above sea level, in metres.</li></ul>\n<p>The original <code>r_drawSun</code> still decides whether a sun disc is drawn, so it isn't drawn twice.</p>\n<h4>Debug</h4>\n<ul><li><code>r_atmosphereDebug 1..8</code> — air glow, haze glow, transparency, distance haze, computed sky alone, overlap with fog, lookup tables, distance bands.</li><li><code>r_atmosphereInfo</code> — configuration and status.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-atmosphere.md\" target=\"_blank\" rel=\"noopener\">rend2-atmosphere.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/sky/atmosphere-before.jpg",
    "caption": "Before: Original overcast skybox (hoth2)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/sky/atmosphere-after.jpg",
    "caption": "After: Computed atmosphere and aerial haze (hoth2) Snow disabled and map fog scale 0.03 in both images. Sky mode 2, aerial scale 16, sun intensity 8, exposure +1; clouds disabled."
   }
  ]
 },
 "sky/volumetric-clouds": {
  "group": "Fog, sky and atmosphere · Sky",
  "title": "Volumetric clouds",
  "cvar": "r_clouds",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Volumetric clouds",
    "html": "<p>Real 3D clouds above the map, with shaded undersides and bright edges toward the sun, drifting with the wind. Optional cloud shadows move across the ground and through fog.</p>\n<p class=\"cost\"><strong>Cost:</strong> heavy.</p>\n<ul><li><code>r_clouds 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_cloudCoverage 0.5</code> — 0 clear sky, 0.5 scattered clouds, 1 overcast.</li><li><code>r_cloudShadows 0</code> — 1: clouds shade the sunlit world and the sun in fog.</li><li><code>r_cloudWindSpeed 10</code>, <code>r_cloudWindDir 45</code> — wind in m/s and its direction in degrees.</li><li><code>r_cloudBase 1500</code>, <code>r_cloudTop 4000</code> — cloud layer height, in metres above the ground.</li><li><code>r_cloudDensity 1</code> — how thick the clouds are.</li><li><code>r_cloudScale 2</code> <em>(restart)</em> — render resolution divisor: 1 full, 2 half, 4 quarter. Lower numbers look sharper and cost much more.</li><li><code>r_cloudSkyPortal 0</code> — 1: also draw clouds on maps with sky portals (approximate).</li><li><code>r_cloudLegacy 1</code> — SP <code>fx_cloudlayer</code> entities: <strong>0</strong> ignored (their old haze is drawn), <strong>1</strong> used as a hint for the cloud style, <strong>2</strong> drawn as a literal ring (testing).</li></ul>\n<p><strong>Compare:</strong> <code>r_cloudsCompare</code> — 1 split screen (original sky left, no cloud shadows there), 2 off. <code>r_cloudShadowsCompare</code> — 1 split screen, 2 off, for the shadows alone.</p>\n<div class=\"how\"><h3>How it works</h3><p>For each pixel a ray is marched through a layer of noise-shaped cloud density, checking light toward the sun at each step. The result is rendered at reduced resolution and averaged over frames.</p></div>\n<ul><li><code>r_cloudSteps 64</code>, <code>r_cloudStepLength 150</code> — maximum steps per ray and step length in metres.</li><li><code>r_cloudMaxDistance 60</code> — how far clouds are drawn, in km.</li><li><code>r_cloudShadowSteps 5</code> — light steps toward the sun.</li><li><code>r_cloudMSOctaves 3</code> — approximated multiple scattering; 1 single scattering only (darker clouds).</li><li><code>r_cloudAmbient 1</code> — sky light on clouds.</li><li><code>r_cloudAnisotropy 0.6</code> — strength of the bright edge toward the sun.</li><li><code>r_cloudDetail 1</code> — 0 skip the fine erosion noise (cheaper, blobbier).</li><li><code>r_cloudShapeScale 12</code>, <code>r_cloudDetailScale 1.5</code>, <code>r_cloudWeatherScale 40</code> — sizes (km) of the shape noise, detail noise and coverage map.</li><li><code>r_cloudTemporal 0.9</code> — frame averaging; 0 off.</li><li><code>r_cloudShadowExtent 8</code> — size of the cloud-shadow area around the camera, in km.</li><li><code>r_cloudShadowInterval 1</code> — frames between cloud-shadow updates.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_cloudDebug 1..11</code> — ray interval, density, noises, sun light, scattering, history, radiance, legacy mask, coverage map, shadow map.</li><li><code>r_cloudInfo</code> — configuration and status.</li><li><code>r_cloudLayerTest</code> — test cloud-layer entity handling.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-volumetric-clouds.md\" target=\"_blank\" rel=\"noopener\">rend2-volumetric-clouds.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/sky/volumetric-clouds-before.jpg",
    "caption": "Before: Computed sky over the Hoth ridgeline with clouds bypassed. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/sky/volumetric-clouds-after.jpg",
    "caption": "After: A broken cloud layer above the same ridge. Hoth mission entrance, FOV 82. Computed sky and scaled map fog are held constant."
   }
  ]
 },
 "weather/rain-streaks": {
  "group": "Weather · Rain",
  "title": "Rain streaks",
  "cvar": "r_rainStreaks",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rain streaks",
    "html": "<p>Original rain is thin bright lines that look the same in a lit street and a dark alley. Modern streaks are shaped by fall speed and wind, lit by the sun and the map's light, fade naturally up close and in the distance, and stop at roofs.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium in rain.</p>\n<ul><li><code>r_rainStreaks 0</code> — 1 modern streaks.</li><li><code>r_rainStreakOpacity 1</code>, <code>r_rainStreakWidth 1</code>, <code>r_rainStreakLength 1</code> — opacity and size multipliers.</li><li><code>r_rainStreakLighting 1</code> — 0 fixed brightness, as originally; 1 lit by the sun and the map.</li><li><code>r_rainStreakProfiles 1</code> — use optional Columbia CAVE profiles for resolved modern streaks. Set to 0 to switch to the analytical profile at runtime.</li><li><code>r_rainDynamicLighting 1</code> — dynamic lights (sabers, blasters) on drops and splashes: <strong>0</strong> none, <strong>1</strong> the strongest nearby light, <strong>2</strong> several nearby lights.</li><li><code>r_rainDynamicMaxLights 4</code> — lights per drop in mode 2, 1–8.</li></ul>\n<p><strong>Compare:</strong> <code>r_rainStreaksCompare 2</code> — the original rain lines. No split screen: each rain chunk is drawn as lines or as streaks, with its own blending.</p>\n<h4>Debug</h4>\n<ul><li><code>r_rainStreakDebug 1..5</code> — coverage, distance fade, lighting, roof contact, variation.</li><li><code>r_rainDynamicDebug 1..3</code> — static light only, dynamic light only, number of lights used.</li></ul>\n<h3 class=\"sub\">Full rainstorm on Vjun and t1_rail</h3>\n<p>Both sides show the same heavy rain with the same camera, exposure, scene lights and matched particle steps. The left shows the streaks alone. The right adds wet surfaces, puddles and runoff, surface impacts, low spray mist and rain haze. Nearby streaks stay distinct, then gradually give way to the distant haze.</p>\n<p>On Vjun, watch the lit ramp and the entrance beyond it. On <code>t1_rail</code>, use the closest roof seams and the successive cars to judge depth.</p>\n<p>To try the effect on either map, put <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/samples/full-rainstorm.cfg\" target=\"_blank\" rel=\"noopener\">full-rainstorm.cfg</a> in your game or mod directory, run <code>exec full-rainstorm.cfg</code> and <code>vid_restart</code>, then use <code>r_we heavyrain</code> on the loaded map. The recordings use fixed test lights and reduce the map's original fog density on both sides.</p>\n<p>The train shot uses a splash radius of 10 world units, a 420 ms lifetime, 1.28 opacity and 1.4 metal response to make the roof impacts readable at this scale.</p>\n<h3 class=\"sub\">Columbia rain streak profiles</h3>\n<p>The optional pack adds highlights that change with the viewing angle and the direction of the sun and dominant local light. Each particle keeps its oscillation variant as it falls. Short streaks smoothly return to the analytical profile. The analytical profile is also the fallback when the pack is absent.</p>\n<p>Download <code>databases.zip</code> from the <a href=\"https://www.cs.columbia.edu/CAVE/databases/rain_streak_db/rain_streak.php\" target=\"_blank\" rel=\"noopener\">Columbia CAVE Rain Streak Database</a> and build a local pack with Python and Pillow.</p>\n<pre><code>python tools/rend2/build_rain_streak_profiles.py databases.zip z_rend2_columbia_rain.pk3</code></pre>\n<p>Place the PK3 in your game or mod directory and restart the game. Enable <code>r_rainStreaks 1</code> to use modern streaks. The importer uses the original intensity coefficients and integrates the 16-bit images across their width. Rend2 handles the transverse pixel filter and the scene's light intensity.</p>\n<h4>In motion</h4>\n<p>Each 3.2-second comparison uses the same camera, point light and moving drops on both sides. The left side uses the analytical profile and the right side uses Columbia. Each pair captures one state of the rain simulation, then the rain advances between pairs. The lower panel amplifies the absolute pixel difference 48 times on Vjun and 12 times on <code>t1_rail</code> to make small highlights visible.</p>\n<h4>Vjun and t1_rail under a local light</h4>\n<p>These cropped frames keep the camera, particles, exposure and scene lighting fixed. Streak size and opacity use their defaults. The left frames use the analytical profile with dynamic rain lighting off. The right frames use Columbia profiles and enable the local light's contribution to the rain. The test light illuminates the scene in both frames.</p>\n<h4>Profile only, enlarged</h4>\n<p>The test light contributes to rain in both close-ups. The comparison switches <code>r_rainStreakProfiles</code> from 0 to 1. Compare the two bright vertical streaks left of the entrance on Vjun, and the bright segments near the lower tips of the long diagonal streaks on the train roof.</p>"
   }
  ],
  "media": [
   {
    "type": "video",
    "src": "assets/media/gallery/weather/rainstorm-vjun.mp4",
    "poster": "assets/media/gallery/weather/rainstorm-vjun-poster.webp",
    "lead": true,
    "caption": "Vjun landing pad. Watch the splashes and reflections on the ramp while the distant entrance fades in the rain. Both sides use the same camera and lights."
   },
   {
    "type": "video",
    "src": "assets/media/gallery/weather/rainstorm-t1-rail.mp4",
    "poster": "assets/media/gallery/weather/rainstorm-t1-rail-poster.webp",
    "lead": true,
    "caption": "Train roofs on t1_rail. Watch the wet metal and near impacts while successive cars recede into the rain haze. Both sides use the same camera and lights."
   },
   {
    "type": "video",
    "src": "assets/media/gallery/weather/columbia-vjun-motion.mp4",
    "poster": "assets/media/gallery/weather/columbia-vjun-motion-poster.webp",
    "caption": "Vjun entrance ramp (vjun1) in motion. The same moving drops under the same light, with the analytical profile on the left and Columbia on the right. The lower panel amplifies the pixel difference."
   },
   {
    "type": "video",
    "src": "assets/media/gallery/weather/columbia-t1-rail-motion.mp4",
    "poster": "assets/media/gallery/weather/columbia-t1-rail-motion-poster.webp",
    "caption": "Train roof (t1_rail) in motion. The same moving drops under the same light, with the analytical profile on the left and Columbia on the right. The lower panel amplifies the pixel difference."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-vjun-local-before.webp",
    "caption": "Before: Vjun entrance ramp (vjun1). Analytical streaks with dynamic rain lighting off."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-vjun-local-after.webp",
    "caption": "After: Vjun entrance ramp (vjun1). Columbia streaks with dynamic rain lighting on. The scene's test light stays fixed in both frames."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-t1-rail-local-before.webp",
    "caption": "Before: Train roof (t1_rail). Analytical streaks with dynamic rain lighting off."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-t1-rail-local-after.webp",
    "caption": "After: Train roof (t1_rail). Columbia streaks with dynamic rain lighting on. The scene's test light stays fixed in both frames."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-vjun-profile-before.webp",
    "caption": "Before: Vjun entrance ramp (vjun1), enlarged. Analytical profile with rain lighting on."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-vjun-profile-after.webp",
    "caption": "After: Vjun entrance ramp (vjun1), enlarged. Columbia profile with the same rain lighting. Look at the two vertical streaks left of the entrance."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-t1-rail-profile-before.webp",
    "caption": "Before: Train roof (t1_rail), enlarged. Analytical profile with rain lighting on."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/columbia-t1-rail-profile-after.webp",
    "caption": "After: Train roof (t1_rail), enlarged. Columbia profile with the same rain lighting. Look near the lower tips of the long diagonal streaks."
   }
  ]
 },
 "weather/rain-haze": {
  "group": "Weather · Rain",
  "title": "Rain haze",
  "cvar": "r_rainVolume",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rain haze",
    "html": "<p>Heavy rain hides the distance: courtyards fade into grey, and lamps glow through the downpour. This adds that haze where rain falls; covered interiors stay clear instead of getting a screen-wide grey tint. Needs <code>r_volumetricFog 2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_rainVolume 0</code> — 1 on.</li><li><code>r_rainVolumeStrength 0.00018</code> — haze density in normal rain.</li><li><code>r_rainVolumeHeavyMultiplier 4</code> — extra density in heavy rain.</li><li><code>r_rainVolumeGroundStrength 0</code> — splash mist close to the ground in heavy rain; 0 off.</li><li><code>r_rainVolumeGroundHeight 96</code> — height of that mist layer.</li><li><code>r_rainVolumeMaxDistance 6000</code> — how far the haze reaches.</li><li><code>r_rainVolumeAnisotropy 0.72</code> — how strongly rain glows when you look toward a light.</li></ul>\n<p><strong>Compare:</strong> <code>r_rainVolumeCompare</code> — 1 split screen, 2 off.</p>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 71..74</code> — rain density, weather exposure, unshadowed light, final rain haze.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-haze-before.jpg",
    "caption": "Before: Rain without volumetric rain haze (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-haze-after.jpg",
    "caption": "After: Heavy-rain haze across the canyon (vjun1)"
   }
  ]
 },
 "weather/distant-rain": {
  "group": "Weather · Rain",
  "title": "Distant rain",
  "cvar": "r_rainLOD",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Distant rain",
    "html": "<p>Nearby rain is drawn as individual drops; farther away the drops thin out and the <a href=\"#f/weather/rain-haze\">rain haze</a> takes over. This removes the wall of tiny distant lines and the cost of drawing them. Without rain haze, the ordinary streaks stay.</p>\n<ul><li><code>r_rainLOD 0</code> — 1 on.</li></ul>\n<p><strong>Compare:</strong> <code>r_rainLODCompare 2</code> — full density at every distance. No split screen: the drops are thinned for the whole view.</p>\n<ul><li><code>r_rainLODNear 1200</code> — full drop density up to this distance.</li><li><code>r_rainLODMid 3600</code> — drops are gone beyond this distance.</li><li><code>r_rainLODDensityFloor 0.25</code> — lowest drop density between the two.</li><li><code>r_rainLODFarVolumeCoupling 1</code> — 1 rain haze fades in as drops fade out; 0 haze at every distance (the earlier behaviour).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_rainLODDebug 1</code> — distance bands: green near, yellow middle, blue far.</li><li><code>r_speeds 100</code> — print the current rain distance state and weather counts.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/distant-rain-before.jpg",
    "caption": "Before: Uniform rain density and haze (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/distant-rain-after.jpg",
    "caption": "After: Distance thinning with near-haze coupling (vjun1)"
   }
  ]
 },
 "weather/rain-splashes": {
  "group": "Weather · Rain",
  "title": "Rain splashes",
  "cvar": "r_rainSplashes",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rain splashes",
    "html": "<p>Small splashes where drops hit the ground, roofs and puddles.</p>\n<p class=\"cost\"><strong>Cost:</strong> light; medium in very heavy rain.</p>\n<ul><li><code>r_rainSplashes 0</code> — 1 on.</li><li><code>r_rainSplashSize 6</code>, <code>r_rainSplashLifetime 350</code>, <code>r_rainSplashOpacity 0.5</code> — radius, lifetime in ms, opacity.</li><li><code>r_rainSplashSurfaceResponse 0</code> <em>(restart)</em> — 1: splashes depend on the surface: metal, soil, plants, puddles and real water each react differently.</li><li><code>r_rainSplashHardDryStrength 1</code>, <code>r_rainSplashHardWetStrength 1</code>, <code>r_rainSplashMetalStrength 1</code>, <code>r_rainSplashSoilStrength 1</code>, <code>r_rainSplashVegetationStrength 1</code>, <code>r_rainSplashPuddleStrength 1</code>, <code>r_rainSplashWaterStrength 1</code> — splash strength per surface type.</li></ul>\n<p><strong>Compare:</strong> <code>r_rainSplashesCompare</code> — 1 split screen (no splashes left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>The GPU follows the falling drops and detects where they cross the weather map's surface; each crossing spawns a short-lived splash.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_rainSplashDebug 1..3</code> — impact points, crossing test, drop paths.</li><li><code>r_rainSplashSurfaceDebug 1</code> — surface-type map.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-rain-splashes.md\" target=\"_blank\" rel=\"noopener\">rend2-rain-splashes.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-splashes-before.jpg",
    "caption": "Before: Rain splashes disabled (t1_rail)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-splashes-after.jpg",
    "caption": "After: Small impact splashes on the metal roof (t1_rail) Splash size 12, opacity 1; the animation uses live time."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-splashes-comparison.gif",
    "caption": "Animated comparison: before left, after right (t1_rail)"
   }
  ]
 },
 "weather/water-on-the-camera-lens": {
  "group": "Weather · Rain",
  "title": "Water on the camera lens",
  "cvar": "r_rainLens",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Water on the camera lens",
    "html": "<p>Beads, running drops and a wet film on the screen when you stand in rain or come out of water. Under cover the water keeps running down and dries instead of vanishing. Needs <code>r_hdr 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light while wet; nothing when dry.</p>\n<ul><li><code>r_rainLens 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_rainLensQuality 1</code> <em>(restart)</em> — 0–2: resolution, number of drops, blur quality.</li><li><code>r_rainLensFilmModel 0</code> — <strong>0</strong> long-lived beads and drops. <strong>1</strong> mostly a draining film with short-lived small drops.</li><li><code>r_rainLensDensity 1.0</code> — how much rain reaches the lens.</li><li><code>r_rainLensDropSize 1.0</code> — drop size (not the amount of water).</li><li><code>r_rainLensRefraction 1.0</code> — how strongly drops bend the image.</li><li><code>r_rainLensBlur 1.0</code> — drop blur.</li><li><code>r_rainLensFilm 1.0</code> — visibility of the film and trails.</li><li><code>r_rainLensReflection 1.0</code> — reflections and glints of the sun and lights in drops; 0 bending only.</li><li><code>r_rainLensInertia 0</code> — water lags behind sharp camera movement.</li><li><code>r_rainLensPeripheralBias 1.0</code> — keep big drops and flows away from the screen center.</li></ul>\n<p><strong>Compare:</strong> <code>r_rainLensCompare</code> — 1 split screen (dry lens left), 2 a dry lens (the water keeps running, so it is there when you switch back).</p>\n<p>Film model (<code>r_rainLensFilmModel 1</code>):</p>\n<ul><li><code>r_rainLensEmergeTime 1.0</code>, <code>r_rainLensEmergeWater 1.0</code> — how long the lens drains and how much water stays after leaving water.</li><li><code>r_rainLensFilmMicro 1.0</code> — fine distortion in the film.</li><li><code>r_rainLensImpactSplat 0</code> — slanted drops splat and smear along their direction; 0 off.</li><li><code>r_rainLensMist 0.04</code> — mist reaching the lens when not facing the rain.</li></ul>\n<p class=\"mod\"><strong>Mod authors:</strong> add <code>LensWaterEmitters</code> to <code>cubemaps/&lt;map&gt;/env.json</code> or an EFX <code>lensWater</code> primitive to wet the lens near a waterfall or spray. Scripts can call <code>r_we lenswater splash 1</code>.</p>\n<div class=\"how\"><h3>How it works</h3><p>A small simulation of drops and film produces a distortion map, and the final image is bent, blurred and given reflections through it.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_rainLensDebug 1..3</code>, <code>5..9</code> — blur weight, normal, offset, drops, film, sticking, transient state, control panel. Forces the effect on. (The old before/after split 4 is <code>r_rainLensCompare 1</code>.)</li><li><code>rainlens_event splash|spray|emerge</code>, <code>rainlens_profile light|rain|heavy|acid|auto</code>, <code>rainlens_clear</code>, <code>rainlens_stats</code> — test commands.</li><li><code>r_rainLensFieldHeight</code>, <code>r_rainLensAgentLimit</code>, <code>r_rainLensPinning</code>, <code>r_rainLensMerge</code>, <code>r_rainLensFilmDecay</code>, <code>r_rainLensWetDecay</code>, <code>r_rainLensHeavyFlow</code> — tuning of resolution, drop budget, sticking, merging, drying and flows.</li><li><code>r_rainLensPBO</code>, <code>r_rainLensMipBlur</code> — compare upload and blur methods for profiling.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-rain-lens.md\" target=\"_blank\" rel=\"noopener\">rend2-rain-lens.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/water-on-the-camera-lens-before.jpg",
    "caption": "Before: Dry lens (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/water-on-the-camera-lens-after.jpg",
    "caption": "After: Splash droplets refracting the engine and sky (vjun1) Triggered with rainlens_event splash 1; drop size 1.5, peripheral bias 0.5."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/water-on-the-camera-lens-comparison.gif",
    "caption": "Animated comparison: before left, after right (vjun1)"
   }
  ]
 },
 "weather/acid-rain": {
  "group": "Weather · Rain",
  "title": "Acid rain",
  "cvar": "r_acidRainVisuals",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Acid rain",
    "html": "<p>Gives acid rain one consistent sickly tint across streaks, haze, puddles, runoff, wet surfaces and lens water, instead of each using its own color. Only affects looks, not damage.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_acidRainVisuals 0</code> — 1 on.</li><li><code>r_acidRainTint \"0.78 1.00 0.62\"</code> — the tint.</li><li><code>r_acidRainStrength 1</code> — its strength.</li></ul>\n<p><strong>Compare:</strong> <code>r_acidRainCompare 2</code> — each effect's own color. No split screen: the tint is chosen once per frame for all rain effects.</p>\n<h4>Debug</h4>\n<ul><li><code>r_precipitationInfo</code> — print the current precipitation type, intensity and what uses it.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-acid-rain-profile.md\" target=\"_blank\" rel=\"noopener\">rend2-acid-rain-profile.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/acid-rain-before.jpg",
    "caption": "Before: Separate rain-effect colors (t1_rail)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/acid-rain-after.jpg",
    "caption": "After: Unified acid-rain optical tint (t1_rail)"
   }
  ]
 },
 "weather/continuous-rain-wetness": {
  "group": "Weather · Wet world",
  "title": "Continuous rain wetness",
  "cvar": "r_weatherWetnessFilm",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Continuous rain wetness",
    "html": "<p>Set <code>r_weatherWetnessFilm 1</code> and run <code>vid_restart</code> to enable the continuous rain response in Rend2. It defaults to 0. It uses the existing rain occlusion map on world surfaces, props and NPCs. Fully exposed surfaces reach the maximum configured wetness while it rains. Under cover, surfaces stay dry. This mode uses a continuous film and bypasses procedural puddles, runoff and the persistent wetness field.</p>\n<p><code>r_weatherWetnessStrength</code> scales the whole response from absorption to film. <code>weatherResponse</code> still controls whether each shader or stage accepts wetness. <code>weatherPorosity &lt;0–1&gt;</code> optionally controls darkening at either scope. The stage value overrides the shader value. The automatic response uses the material's dry roughness and class.</p>\n<p><code>r_weatherWetnessCompare 1</code> compares dry and wet shading side by side. Use 2 for dry and 0 for film. <code>r_weatherSurfaceDebug 1</code>, <code>2</code>, <code>3</code>, and <code>20</code> show rain exposure, wetness, effective roughness, and the final shading normal.</p>\n<p><strong>Close-ups on Vjun.</strong> The landing-pad floor catches the amber lamps as rain forms a film across the panels. A stationary rectangular test light brings out the change in the stormtrooper’s helmet and breastplate highlights. Each dry/wet pair keeps the same camera, lights, exposure and active rain. The only setting changed within a pair is <code>r_weatherWetnessCompare</code> (2 for dry, 0 for wet).</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/continuous-rain-floor-before.jpg",
    "caption": "Floor, dry"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/continuous-rain-floor-after.jpg",
    "caption": "Floor, wet: the film catches the landing-pad lights"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/continuous-rain-npc-before.jpg",
    "caption": "Stormtrooper armor, dry"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/continuous-rain-npc-after.jpg",
    "caption": "Stormtrooper armor, wet: the same test light on the water film"
   }
  ]
 },
 "weather/wet-surfaces": {
  "group": "Weather · Wet world",
  "title": "Wet surfaces",
  "cvar": "r_weatherWetness",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Wet surfaces",
    "html": "<p>Rain-exposed surfaces darken and become glossy: armor and metal gain sharp reflections, stone darkens, fabric mostly just darkens. Areas under roofs stay dry. Each surface reacts according to its <a href=\"#f/materials/automatic-materials-from-stock-textures-auto-pbr\">material class</a>, so it works best with <code>r_autoPBR 2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_weatherWetness 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_weatherWetnessStrength 1</code> — overall wetness, 0–1.</li><li><code>r_weatherWetnessEntityFacing 0.85</code> — wetness of the vertical sides of characters and props.</li></ul>\n<p><strong>Compare:</strong> <code>r_weatherWetnessCompare</code> — 1 split screen (dry left, puddles and runoff too), 2 dry.</p>\n<div class=\"how\"><h3>How it works</h3><p>The weather map tells how exposed each point is; the material class decides how much wetness darkens it, smooths it and flattens fine bumps.</p></div>\n<ul><li><code>r_weatherWetnessRoughness 1</code>, <code>r_weatherWetnessDarkening 1</code>, <code>r_weatherWetnessNormal 1</code> — scale the per-class smoothing, darkening and bump flattening.</li><li><code>r_weatherWetnessBias 2</code> — tolerance of the roof test; raise it if exposed edges stay dry.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_weatherSurfaceDebug 1..3</code> — exposure, wetness, roughness (the old dry/wet split 4 is <code>r_weatherWetnessCompare 1</code>).</li><li><code>r_weatherSurfaceDebug 16</code>, <code>21</code> — detected material class, surface normal.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-weather-material.md\" target=\"_blank\" rel=\"noopener\">rend2-weather-material.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/wet-surfaces-before.jpg",
    "caption": "Before: Dry metal, weather wetness disabled (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/wet-surfaces-after.jpg",
    "caption": "After: Rain-darkened wet metal (vjun1)"
   }
  ]
 },
 "weather/wet-after-the-rain": {
  "group": "Weather · Wet world",
  "title": "Wet after the rain",
  "cvar": "r_weatherWetnessPersistence",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Wet after the rain",
    "html": "<p>Surfaces get wet gradually when rain starts and dry slowly after it stops, instead of switching instantly. Steep surfaces dry faster. Needs <code>r_weatherWetness 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_weatherWetnessPersistence 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_weatherWetnessAccumulationRate 0.20</code> — how fast surfaces get wet.</li><li><code>r_weatherWetnessDryRate 0.02</code> — how fast they dry; 0.02 is about 50 seconds.</li><li><code>r_weatherWetnessSteepDryScale 2</code> — steep surfaces dry this much faster.</li><li><code>r_weatherWetnessAcidAccumulationScale 1</code>, <code>r_weatherWetnessAcidDryScale 1</code> — the same rates in acid rain.</li></ul>\n<p><strong>Compare:</strong> <code>r_weatherWetnessPersistenceCompare 2</code> — wetness that follows the rain at once (the stored water keeps being simulated). No split screen: without the stored water the shader can't tell drying ground from dry ground.</p>\n<div class=\"how\"><h3>How it works</h3><p>A world-space texture over the level stores how much water each spot holds; rain adds to it and time removes it.</p></div>\n<ul><li><code>r_weatherWetnessResolution 256</code> <em>(restart)</em> — resolution of that texture (64–1024).</li><li><code>r_weatherWetnessUpdateHz 10</code> — updates per second.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_weatherWetnessPersistenceDebug 1</code> — stored water.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-weather-wetness-persistence.md\" target=\"_blank\" rel=\"noopener\">rend2-weather-wetness-persistence.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/wet-after-the-rain-before.jpg",
    "caption": "Before: Surfaces dry immediately when rain stops (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/wet-after-the-rain-after.jpg",
    "caption": "After: Stored wetness remains after rain stops (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/wet-after-the-rain-comparison.gif",
    "caption": "Animated comparison: before left, after right (vjun1)"
   }
  ]
 },
 "weather/puddles": {
  "group": "Weather · Wet world",
  "title": "Puddles",
  "cvar": "r_weatherPuddles",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Puddles",
    "html": "<p>Glossy puddles form on flat exposed floors and ground, with no map changes. On textures with a height map (texture packs), water fills cracks and low spots first. Needs <code>r_weatherWetness 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_weatherPuddles 0</code> — 1 on.</li><li><code>r_weatherPuddleCoverage 0.35</code> — share of flat exposed ground covered.</li><li><code>r_weatherPuddleScale 192</code> — size of the puddle pattern.</li><li><code>r_weatherPuddleEdgeModel 0</code> — 1: realistic edges, going from dry ground through a dark damp fringe and a thin film to standing water.</li><li><code>r_weatherPuddleUseHeightMap 1</code> — follow texture height maps where available.</li></ul>\n<p><strong>Compare:</strong> <code>r_weatherPuddlesCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>A world-space noise pattern, limited to flat (<code>r_weatherPuddleSlope</code>) and rain-exposed surfaces, decides where water stands. With a height map, a virtual water level fills the relief from the bottom.</p></div>\n<ul><li><code>r_weatherPuddleRoughness 0.04</code> — smoothness of standing water.</li><li><code>r_weatherPuddleSlope \"0.90 0.98\"</code> — how flat a surface must be (surface normal Z where puddles begin and reach full size).</li><li><code>r_weatherPuddleHeightSoftness 0.08</code> — sharpness of the water line in relief.</li><li><code>r_weatherPuddleWaterLevelBias 0</code> — above 0 floods more of the relief, below 0 only the deepest cracks.</li><li><code>r_weatherPuddleFringeDarkening 0.18</code>, <code>r_weatherPuddleFilmRoughness 0.18</code> — edge model: darkening of the damp fringe, smoothness of the thin film.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_weatherSurfaceDebug 5..15</code> — slope, noise, exposure, mask, roughness, eligibility, height, low/high areas, pattern layers, final mask.</li><li><code>r_weatherSurfaceDebug 33..36</code> — edge model: zones (grey dry, brown damp, cyan film, blue water), roughness, darkening, normal.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/puddles-before.jpg",
    "caption": "Before: Wet surface without puddles (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/puddles-after.jpg",
    "caption": "After: Puddles reflecting the ship and landing gear (vjun1)"
   }
  ]
 },
 "weather/rain-rings-in-puddles": {
  "group": "Weather · Wet world",
  "title": "Rain rings in puddles",
  "cvar": "r_weatherPuddleRipples",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rain rings in puddles",
    "html": "<p>Raindrops make spreading rings in puddles that distort reflections. Needs <a href=\"#f/weather/puddles\">puddles</a>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_weatherPuddleRipples 0</code> — <strong>0</strong> off. <strong>1</strong> a repeating pattern of rings. <strong>2</strong> rings where drops actually land. <strong>3</strong> real rings nearby, pattern farther away.</li></ul>\n<p><strong>Compare:</strong> <code>r_weatherPuddleRipplesCompare</code> — 1 split screen (still puddles left), 2 off.</p>\n<ul><li><code>r_weatherPuddleRippleStrength 0.35</code> — how much rings bend reflections.</li><li><code>r_weatherPuddleRippleScale 20</code> — ring size.</li><li><code>r_weatherPuddleRippleRate 1.1</code> — rings per second (mode 1).</li><li><code>r_weatherPuddleRippleDistance 1500</code> — modes 2–3: how far real rings are drawn.</li></ul>\n<div class=\"how\"><h3>How it works</h3><p>In modes 2 and 3 every rain impact pushes a small water-height field, which spreads and settles like waves.</p></div>\n<ul><li><code>r_weatherPuddleRippleImpulse 0.45</code> — push per drop.</li><li><code>r_weatherPuddleRipplePropagation 10</code> — wave speed.</li><li><code>r_weatherPuddleRippleDamping 2.5</code> — how fast waves die out.</li><li><code>r_weatherPuddleRippleFieldScale 1</code> — area covered by the field.</li><li><code>r_weatherPuddleRippleResolution 256</code> <em>(restart)</em> — field resolution (64–1024).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_weatherSurfaceDebug 17..20</code> — ring height, normal offset, masking, final normal.</li><li><code>r_weatherPuddleRippleDebug 1..4</code> — impacts, height, velocity, final normal.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-puddle-ripples.md\" target=\"_blank\" rel=\"noopener\">rend2-puddle-ripples.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-rings-in-puddles-before.jpg",
    "caption": "Before: Still puddle reflections (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-rings-in-puddles-after.jpg",
    "caption": "After: Rain-ring pattern bending the reflections (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/rain-rings-in-puddles-comparison.gif",
    "caption": "Animated comparison: before left, after right (vjun1)"
   }
  ]
 },
 "weather/water-running-down-walls": {
  "group": "Weather · Wet world",
  "title": "Water running down walls",
  "cvar": "r_weatherRunoff",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Water running down walls",
    "html": "<p>Thin streams of water run down exposed slopes and walls in the direction of gravity. Needs <code>r_weatherWetness 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_weatherRunoff 0</code> — 1 on.</li><li><code>r_weatherRunoffStrength 1</code> — visibility of the streaks.</li><li><code>r_weatherRunoffSpeed 24</code> — flow speed.</li><li><code>r_weatherRunoffScale 48</code> — streak size.</li><li><code>r_weatherRunoffEntities 0</code> — 1: also on characters, props and moving objects.</li><li><code>r_weatherRunoffTrailPersistence 0</code> — seconds that trails stay dark and glossy after the water passes; needs <a href=\"#f/weather/wet-after-the-rain\">wet after the rain</a>.</li></ul>\n<p><strong>Compare:</strong> <code>r_weatherRunoffCompare</code> — 1 split screen, 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>Gravity projected onto each surface gives the flow direction; an animated pattern of thin streaks moves along it and changes color and gloss. Walls check for rain a little in front of them.</p></div>\n<ul><li><code>r_weatherRunoffProbe 1.5</code> — that distance; 0 off.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_weatherSurfaceDebug 22..26</code> — slope class, gravity direction, mask, flow, roughness.</li><li><code>r_weatherRunoffTrailDebug 1..2</code> — stored trails, final trail mask.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-weather-runoff.md\" target=\"_blank\" rel=\"noopener\">rend2-weather-runoff.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/weather/water-running-down-walls-before.jpg",
    "caption": "Before: Wet railing with runoff bypassed. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/water-running-down-walls-after.jpg",
    "caption": "After: Water trails brighten the metal facing. Follow the foreground railing and the vertical trim across the gap. Runoff strength 3, scale 28."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/weather/water-running-down-walls-comparison.gif",
    "caption": "Runoff with equal shader-time steps. Before at left, after at right."
   }
  ]
 },
 "weather/weather-on-specific-materials-mod-authors": {
  "group": "Weather · Wet world",
  "title": "Weather on specific materials",
  "cvar": "",
  "rend2": "",
  "mod": true,
  "sections": [
   {
    "title": "Weather on specific materials",
    "html": "<p>Keep a roof wet but free of puddles, a cloth dry of standing water, or an indoor shader completely dry. Without an override every material reacts automatically.</p>\n<p>Add <code>weatherResponse &lt;wetness&gt; [&lt;puddle&gt; [&lt;runoff&gt;]]</code> to a shader or stage, values 0–4, 1 normal:</p>\n<pre><code>weatherResponse 1.3 1 0.3</code></pre>\n<p>A single <code>weatherResponse 0</code> disables all three.</p>\n<h4>Debug</h4>\n<ul><li><code>r_weatherSurfaceDebug 27..31</code> — on/off, wetness, puddle and runoff scale, why a surface is excluded.</li><li><code>r_weatherMaterialList</code> — print the drawn shaders with an override or automatic exclusion.</li></ul>"
   }
  ],
  "media": []
 },
 "water/modern-water": {
  "group": "Water · Surface",
  "title": "Modern water",
  "cvar": "r_waterSurface",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Modern water",
    "html": "<p>Stock water is a scrolling texture with a fixed tint. Modern water reflects its surroundings, bends the view of the bottom, is clear where shallow and darker where deep, and gets the brighter reflections at grazing angles that real water has. Stock water and slime are found automatically; nothing has to be edited.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; high reflection quality can make it heavy.</p>\n<ul><li><code>r_waterSurface 0</code> <em>(restart)</em> — 1 on; 0 restores the original water.</li><li><code>r_waterSurfaceSSR 1</code> — weight of on-screen reflections over cubemap reflections; 0 cubemap only. Independent of <code>r_ssr</code>.</li><li><code>r_waterSurfaceRoughness 0.06</code> — smaller gives sharper highlights and reflections.</li><li><code>r_waterSurfaceAbsorption 1</code> — how fast water gets darker with depth (shared with <a href=\"#f/water/underwater-fog\">underwater fog</a>).</li><li><code>r_waterBodyOptics 0</code> <em>(restart)</em> — 1: local water reflection captures and depth-dependent scattering by suspended matter and advected bubbles; shallows stay clearer and waterfall receiving pools become cloudier. See <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-body-optics.md\" target=\"_blank\" rel=\"noopener\">body optics</a> for costs and limits.</li><li><code>r_waterSurfaceReflection 1</code>, <code>r_waterSurfaceRefraction 1</code> — strength of reflection and of bending; 1 physically correct.</li><li><code>r_waterSurfaceNormal 1</code> — strength of small ripples; 0 removes them.</li><li><code>r_waterSurfaceExperimental 0</code> — 1: also treat surfaces with water-like shader names (<code>pool</code>, <code>lake</code>, <code>river</code>…) as water, for maps where detection misses some.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterSurfaceCompare</code> — 1 split screen (the original water shaders left; waterfalls split with it), 2 the original water.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> water-body and <code>Liquids</code> rules in <code>cubemaps/&lt;map&gt;/env.json</code> choose which surfaces form one body and its look and motion; see the design notes.</p>\n<div class=\"how\"><h3>How it works</h3><p>At map load water surfaces are found from map contents and grouped into bodies. When drawn, reflection (on-screen tracing, falling back to cubemaps) is mixed with refraction by the viewing angle (Fresnel); the depth image behind the water gives its thickness and so how much light it absorbs.</p></div>\n<ul><li><code>r_waterSurfaceIOR 1.333</code> — refractive index of the liquid.</li><li><code>r_waterSurfaceDepthScale 1</code> — scale of the measured water thickness.</li><li><code>r_waterSurfaceDepthReject 1</code> — refraction never shows objects in front of the water.</li><li><code>r_waterSSROptimize 7</code> — reflection speed-ups, add bits: <strong>1</strong> coarser geometry in the reflection pre-pass, <strong>2</strong> skip hidden water, <strong>4</strong> simpler pre-pass shader. 0 turns them off for comparison.</li><li><code>r_waterSSRWaveReprojection 0</code> <em>(restart)</em> — 1: use exact previous-frame wave geometry for frame-averaged reflections.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterSurfaceDebug 1..8</code>, <code>10</code>, <code>11</code> — classification, normals, reflection, depth, refraction, roughness (the old split 9 is <code>r_waterSurfaceCompare 1</code>).</li><li><code>r_waterMotionDebug 1..10</code> — water motion and history validity.</li><li><code>r_waterInfo</code> — list modern-water surfaces. <code>r_waterBodies</code> — bodies and profiles. <code>r_waterOverride</code> — inspect or override classification (run without arguments for syntax).</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-bodies.md\" target=\"_blank\" rel=\"noopener\">rend2-water-bodies.md</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-surface.md\" target=\"_blank\" rel=\"noopener\">rend2-water-surface.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/modern-water-before.jpg",
    "caption": "Before: Original scrolling water (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/modern-water-after.jpg",
    "caption": "After: Modern water surface (yavin1b)"
   }
  ]
 },
 "water/waves": {
  "group": "Water · Surface",
  "title": "Waves",
  "cvar": "r_waterWaves",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Waves",
    "html": "<p>Coherent waves roll across the water instead of a scrolling texture. Wind can turn and strengthen them outdoors, and shallow water moves less than deep pools. Without <a href=\"#f/water/wave-geometry\">wave geometry</a> the waves change lighting only; the surface itself stays flat.</p>\n<p class=\"cost\"><strong>Cost:</strong> light; medium with wave geometry.</p>\n<ul><li><code>r_waterWaves 0</code> — 1 on.</li><li><code>r_waterWaveAmplitude 1</code>, <code>r_waterWaveLength 1</code>, <code>r_waterWaveSpeed 1</code> — wave height, length and speed.</li><li><code>r_waterWind 0</code> — 1: outdoor waves follow the wind.</li><li><code>r_waterWaveQuality 1</code> — 0, 1, 2: 2, 4 or 8 wave layers.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterWavesCompare</code> — 1 split screen (the original surface left; with wave geometry the shape still moves on both sides), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>A few analytic wave trains are summed to give height and slope. Dispersion makes long waves faster than short ones and all waves slower in shallow water; wind changes are crossfaded.</p></div>\n<ul><li><code>r_waterWaveDispersion 1</code> — <strong>0</strong> all waves the same speed, <strong>1</strong> speed depends on wavelength and depth, <strong>2</strong> physically calibrated (still water only).</li><li><code>r_waterWaveGravity 313.6</code> — gravity for mode 2, in units/s².</li><li><code>r_waterWaveShallow 1</code> — damp waves in shallow bodies.</li><li><code>r_waterWaveMicro 1</code> — fine slope detail, on top of <code>r_waterSurfaceNormal</code>.</li><li><code>r_waterWindScale 1</code> — strength of the wind response.</li><li><code>r_waterWindTransition 4</code> — seconds to blend into a new wind.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterWaveDebug 1..7</code>, <code>9</code>, <code>10</code> — height, normals, profile, depth mask, displacement, multiplier, legacy deform (the old split 8 is <code>r_waterWavesCompare 1</code>).</li><li><code>r_waterWaveTime -1</code> — freeze waves at a time in seconds; -1 running.</li><li><code>r_waterWindDebug 1..4</code> — wind, current and target direction, blend.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-waves.md\" target=\"_blank\" rel=\"noopener\">rend2-water-waves.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/waves-before.jpg",
    "caption": "Before: Coherent waves disabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/waves-after.jpg",
    "caption": "After: Coherent waves enabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/waves-comparison.gif",
    "caption": "Animated comparison: before left, after right (t3_hevil)"
   }
  ]
 },
 "water/wave-geometry": {
  "group": "Water · Surface",
  "title": "Wave geometry",
  "cvar": "r_waterGeometry",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Wave geometry",
    "html": "<p>Lets waves actually move the water surface, so its outline rises and falls against shores and objects, and the camera crossing the surface follows the moving waterline. Needs modern water.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; dense geometry can be heavy.</p>\n<ul><li><code>r_waterGeometry 0</code> <em>(restart)</em> — 1: split water into a fine mesh.</li><li><code>r_waterTessellation 0</code> <em>(restart)</em> — 1: let the GPU add detail near the camera and less far away (OpenGL 4.3). Faster and finer than the fixed mesh alone.</li><li><code>r_waterTessPixels 48</code> — tessellation: target edge length on screen; smaller is denser and slower.</li><li><code>r_waterGeometryEdge 64</code> <em>(restart)</em> — fixed mesh: longest edge in world units.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterGeometryCompare 2</code> — a flat surface (the mesh stays, the waves don't move it). No split screen: the mesh moves for the whole view.</p>\n<div class=\"how\"><h3>How it works</h3><p>The water is subdivided within vertex budgets, and each vertex is moved by the wave height. Waves shorter than the mesh stay in shading only. The waterline uses a small tolerance band so the screen doesn't flicker between above and below water.</p></div>\n<ul><li><code>r_waterGeometryBodyVerts 250000</code>, <code>r_waterGeometryMapVerts 1000000</code> <em>(restart)</em> — vertex budgets per body and per map.</li><li><code>r_waterTessMax 16</code> <em>(restart)</em> — maximum tessellation level (8, 16, 32); the base mesh is that much coarser.</li><li><code>r_waterTessLodDistance 192</code> — distance with the finest detail.</li><li><code>r_waterTessMinEdge 0</code> — shortest edge in world units; 0 lets <code>r_waterTessMax</code> decide.</li><li><code>r_waterlineHysteresis 1.5</code> — the waterline tolerance band.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterGeometryDebug 1</code> — geometry view. <code>r_waterGeometryInfo</code> — meshes and budgets.</li><li><code>r_waterTessForce &lt;level&gt;</code> — force one tessellation level everywhere; 0 by distance.</li><li><code>r_waterlineDebug 1..2</code> — waterline state, and its height graph.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-geometry.md\" target=\"_blank\" rel=\"noopener\">rend2-water-geometry.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/wave-geometry-before.jpg",
    "caption": "Before: Flat surface mesh (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/wave-geometry-after.jpg",
    "caption": "After: Displaced wave mesh (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/wave-geometry-comparison.gif",
    "caption": "Animated comparison: before left, after right (t3_hevil)"
   }
  ]
 },
 "water/flowing-water": {
  "group": "Water · Surface",
  "title": "Flowing water",
  "cvar": "r_waterFlow",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Flowing water",
    "html": "<p>Rivers and streams move along their channel, carrying ripples and foam with them. With the flow field, water slows near banks and turns along walls; with impact, it piles up and foams where it runs into a wall. Needs modern water.</p>\n<p class=\"cost\"><strong>Cost:</strong> light; medium with the field and wall impact.</p>\n<ul><li><code>r_waterFlow 0</code> — 1: flowing water on streams the renderer recognizes.</li><li><code>r_waterFlowField 0</code> <em>(restart)</em> — 1: compute flow around banks and obstacles at map load.</li><li><code>r_waterFlowImpact 0</code> <em>(restart)</em> — 1: water piles up, sloshes, foams and wets walls it runs into. Needs the flow field.</li><li><code>r_waterFlowSpeed 1</code> — flow speed.</li><li><code>r_waterFlowDetail 1</code> — how strongly small detail is carried by the flow.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterFlowCompare 2</code> — still water. No split screen: the flow moves the waves, foam and ripples of a whole body.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> set flow direction and speed in the water-body data when the automatic guess is wrong; <code>r_waterFlowOverride</code> helps while testing.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each body gets a flow direction, or a flow map computed at load, that moves its surface detail, ripples and foam. Wall impact adds local disturbance and wetness; it is not a full fluid simulation.</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_waterFlowDebug 1..7</code> — direction, speed, confidence, carried detail, field speed, wall impact, distance to shore.</li><li><code>r_waterFlowOverride</code> — inspect or set flow per body.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-flow.md\" target=\"_blank\" rel=\"noopener\">rend2-water-flow.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/flowing-water-before.jpg",
    "caption": "Before: Water waves with directional flow bypassed. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/flowing-water-after.jpg",
    "caption": "After: Directional flow carries surface detail along the channel. Look along the stone bank and the small bright patches on the surface. Flow speed and detail are both 2."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/flowing-water-comparison.gif",
    "caption": "Water at equal shader-time steps. Before at left, after at right."
   }
  ]
 },
 "water/foam": {
  "group": "Water · Surface",
  "title": "Foam",
  "cvar": "r_waterFoamField",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Foam",
    "html": "<p>White foam where water meets objects, along shores, behind wakes and under waterfalls. It drifts with the flow and fades over time. Needs modern water.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium.</p>\n<ul><li><code>r_waterFoamField 0</code> <em>(restart)</em> — 1: foam that persists and moves.</li><li><code>r_waterIntersectionFoam 0</code> — 1: a foam ring where objects stand in shallow water.</li><li><code>r_waterFoamDecay 0.55</code> — how fast foam fades.</li><li><code>r_waterFoamShoreline 1</code>, <code>r_waterFoamWaterfall 1</code>, <code>r_waterFoamImpact 1</code>, <code>r_waterFoamIntersection 1</code>, <code>r_waterFoamSteepness 0</code> — foam from shores, waterfalls, splashes and wakes, objects, steep waves; 0 turns a source off.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterFoamCompare</code> — 1 split screen (no foam left), 2 off; both kinds of foam.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each body has a small foam texture: sources add foam, flow moves it, and it decays. Objects are found where their depth meets the water surface.</p></div>\n<ul><li><code>r_waterFoamResolution 128</code> <em>(restart)</em> — foam texture size.</li><li><code>r_waterFoamAdvection 1</code>, <code>r_waterFoamDiffusion 0.12</code> — drift with the flow, spreading.</li><li><code>r_waterIntersectionFoamStrength 1</code>, <code>r_waterIntersectionFoamWidth 8</code>, <code>r_waterIntersectionFoamPersistence 1.5</code> — object foam strength, width and fade time.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterFoamDebug 1..3</code> — amount, velocity, sources.</li><li><code>r_waterIntersectionFoamDebug 1</code> — raw object mask. <code>r_waterIntersectionVerify</code> — check object detection.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-intersection-foam.md\" target=\"_blank\" rel=\"noopener\">rend2-water-intersection-foam.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/foam-before.jpg",
    "caption": "Before: Foam disabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/foam-after.jpg",
    "caption": "After: Persistent foam field enabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/foam-comparison.gif",
    "caption": "Animated comparison: before left, after right (t3_hevil)"
   }
  ]
 },
 "water/shorelines": {
  "group": "Water · Surface",
  "title": "Shorelines",
  "cvar": "r_waterShoreline",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Shorelines",
    "html": "<p>With wave geometry, the water edge moves up and down the shore. This softens the hard line where water meets ground, calms waves near rigid banks, and leaves a wet band that dries as the water pulls back. Needs <code>r_waterGeometry 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_waterShoreline 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_waterShoreWetStrength 0.8</code>, <code>r_waterShoreWetPersistence 8</code> — wet band strength and drying time in seconds.</li><li><code>r_waterShoreFoam 1</code> — shore foam (needs the foam field).</li><li><code>r_waterShoreAttenuation 96</code> — distance over which waves recover from a bank.</li><li><code>r_waterShoreContactSoftness 6</code> — width of the soft water edge.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterShorelineCompare 2</code> — a hard edge and no wet band. No split screen: the shoreline also lowers the waves of the surface mesh.</p>\n<h4>Debug</h4>\n<ul><li><code>r_waterShoreDebug 1..9</code> — depth, shore distance, wave reduction, contact, wet edges, foam.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-shoreline.md\" target=\"_blank\" rel=\"noopener\">rend2-water-shoreline.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/shorelines-before.jpg",
    "caption": "Before: Hard water edge and no wet band (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/shorelines-after.jpg",
    "caption": "After: Soft shoreline and wet band (t3_hevil)"
   }
  ]
 },
 "water/ripples-from-movement-and-impacts": {
  "group": "Water · Interaction",
  "title": "Ripples from movement and impacts",
  "cvar": "r_waterInteraction",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Ripples from movement and impacts",
    "html": "<p>Shots, falling objects and characters send real ripples across a pool, which spread, reflect from edges and fade. Needs modern water.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium, within memory budgets.</p>\n<ul><li><code>r_waterInteraction 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_waterInteractionStrength 1</code> — strength of all disturbances.</li><li><code>r_waterInteractionQuality 1</code> <em>(restart)</em> — detail: 0 coarse, 1 medium, 2 fine.</li><li><code>r_waterBathymetry 0</code> <em>(restart)</em> — 1: measure the depth under each body, so that with <code>r_waterInteractionVariableDepth 1</code> ripples slow down in shallow water as real waves do.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterInteractionCompare</code> — 1 split screen (no ripples or rain rings on the water left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each body gets a small grid of water height and vertical speed that is simulated every frame.</p></div>\n<ul><li><code>r_waterInteractionSpeed 1</code>, <code>r_waterInteractionDamping 1</code> — spread speed and damping.</li><li><code>r_waterInteractionMaxBodies 8</code>, <code>r_waterInteractionMaxTexels 524288</code>, <code>r_waterInteractionMemoryMB 16</code> <em>(restart)</em> — budgets.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterInteractionDebug 1..9</code> — domain, mask, height, velocity, slope, sources, foam, sleep, mapping.</li><li><code>r_waterInteractionInfo</code> — fields and budgets. <code>r_waterBathymetryDebug 1</code> — depth-measurement audit.</li><li><code>r_waterImpulse [strength] [radius]</code> — poke the water you are aiming at.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-interaction.md\" target=\"_blank\" rel=\"noopener\">rend2-water-interaction.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/ripples-from-movement-and-impacts-before.jpg",
    "caption": "Before: Interaction ripples disabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/ripples-from-movement-and-impacts-after.jpg",
    "caption": "After: Ripples bending the underwater floor (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/ripples-from-movement-and-impacts-comparison.gif",
    "caption": "Animated comparison: before left, after right (t3_hevil)"
   }
  ]
 },
 "water/splashes-wakes-and-rain-on-water": {
  "group": "Water · Interaction",
  "title": "Splashes, wakes and rain on water",
  "cvar": "r_waterSplashes",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Splashes, wakes and rain on water",
    "html": "<p>Jumping in or climbing out throws spray, shots raise splashes, characters leave wakes, and rain dimples pools. Wakes and rain need <a href=\"#f/water/ripples-from-movement-and-impacts\">ripples</a> (<code>r_waterInteraction 1</code>) to show.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium while active.</p>\n<ul><li><code>r_waterSplashes 0</code> — 1: entry, exit and projectile splashes.</li><li><code>r_waterSplashStrength 1</code>, <code>r_waterSplashQuality 1</code> — strength and particle quality (0–2).</li><li><code>r_waterSplashProjectiles 1</code> — splashes from shots and thrown sabers.</li><li><code>r_waterSplashFoam 1</code> — foam left by splashes.</li><li><code>r_waterWakes 1</code> — wakes behind moving characters.</li><li><code>r_waterWakeStrength 1</code> — wake strength.</li><li><code>r_waterRainRipples 1</code> — rain on real water bodies.</li><li><code>r_waterRainRippleQuality 1</code> <em>(restart)</em> — 0, 1, 2.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterSplashesCompare 2</code> — no spray, as with <code>r_waterSplashes 0</code>. No split screen: a splash is spawned in the world, not on one side. <code>r_waterInteractionCompare</code> covers the wakes and rain rings.</p>\n<div class=\"how\"><h3>How it works</h3><p>Game events push impulses into the body's ripple grid and spawn spray particles. Rain adds a statistical sample of its impacts plus fine disturbance.</p></div>\n<ul><li><code>r_waterWakeMinSpeed 35</code>, <code>r_waterWakeFoamSpeed 260</code> — speed where wakes start and where wake foam is full.</li><li><code>r_waterWakeMaxEntities 16</code> — characters making wakes per frame.</li><li><code>r_waterRainRippleDensity 0.22</code> — share of rain drops turned into individual ripples.</li><li><code>r_waterRainRippleImpulse 0.55</code>, <code>r_waterRainRippleMicro 1</code> — their strength and the fine rain roughness.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterSplashDebug 1</code>, <code>r_waterWakeDebug 1</code> — show and print events.</li><li><code>r_waterRainRippleDebug 1..4</code> — impact mask, source, field, energy.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-physical-water-splashes.md\" target=\"_blank\" rel=\"noopener\">rend2-physical-water-splashes.md</a>.</p>"
   }
  ],
  "media": []
 },
 "water/underwater-fog": {
  "group": "Water · Underwater",
  "title": "Underwater fog",
  "cvar": "r_volumetricWater",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Underwater fog",
    "html": "<p>Underwater the original game tints the whole screen one color. With this, water, slime and lava are real fog inside <a href=\"#f/fog/volumetric-fog\">volumetric fog</a>: objects fade with their actual distance through the liquid, red light disappears first, sunlight dims with depth, and a moving light pattern (caustics) plays on the bottom. Needs <code>r_volumetricFog 2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium.</p>\n<ul><li><code>r_volumetricWater 0</code> <em>(restart)</em> — which liquids, add: <strong>1</strong> water, <strong>2</strong> slime, <strong>4</strong> lava. 7 for all.</li><li><code>r_volumetricWaterExtinction 0.0014</code> — how fast water hides distant objects.</li><li><code>r_volumetricWaterAlbedo \"0.10 0.45 0.75\"</code> — color of light scattered by water.</li><li><code>r_volumetricWaterColor</code> — relative absorption of red, green and blue; by default red goes first.</li><li><code>r_volumetricWaterCaustics 0.35</code> — strength of the <a href=\"#f/water/underwater-light-patterns-caustics\">caustic pattern</a> from the sun.</li><li><code>cg_underwaterTint 1</code> — the original full-screen tint; skipped automatically for liquids drawn as fog.</li></ul>\n<p><strong>Compare:</strong> <code>r_volumetricWaterCompare 2</code> — the original screen tint. No split screen: the game draws that tint over the whole screen.</p>\n<div class=\"how\"><h3>How it works</h3><p>Liquid brushes add absorption and scattering to the fog cells inside them. Sun and dynamic light lose strength with the distance they travel through the liquid.</p></div>\n<ul><li><code>r_volumetricWaterAnisotropy 0.75</code> — how strongly water glows toward the light.</li><li><code>r_volumetricWaterSunPath 1</code> — dim sun and dynamic light by the path through the liquid.</li><li><code>r_volumetricWaterSurfaces 1</code> <em>(restart)</em> — also dim sunlight and add caustics on underwater surfaces.</li><li><code>r_volumetricWaterCausticScale 160</code>, <code>r_volumetricWaterCausticSpeed 0.06</code>, <code>r_volumetricWaterCausticFocus 48</code> — caustic size, drift speed, depth of full contrast.</li><li><code>r_volumetricSlimeExtinction 0.005</code>, <code>r_volumetricSlimeAlbedo \"0.25 0.7 0.2\"</code>, <code>r_volumetricSlimeColor \"1.6 0.5 0.9\"</code>, <code>r_volumetricSlimeAnisotropy 0.4</code> — the same for slime.</li><li><code>r_volumetricLavaExtinction 0.02</code>, <code>r_volumetricLavaAlbedo \"0.6 0.15 0.02\"</code>, <code>r_volumetricLavaColor \"0.6 1.2 1.2\"</code>, <code>r_volumetricLavaAnisotropy 0.3</code> — the same for lava (no glow).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_volumetricFogDebug 59..70</code> — liquid density, brushes, camera membership, boundaries, transparency, underwater sun, path length, scattering.</li><li><code>r_liquids</code> — list liquid brushes and profiles.</li><li><code>r_volumetricWaterActive</code> — set by the renderer: which liquids are drawn as fog on this map (read by the game).</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-volumetric-fog.md#underwater-medium-r_volumetricwater\" target=\"_blank\" rel=\"noopener\">rend2-volumetric-fog.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-fog-before.jpg",
    "caption": "Before: Original full-screen water tint (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-fog-after.jpg",
    "caption": "After: Distance-based underwater fog (t3_hevil)"
   }
  ]
 },
 "water/looking-up-from-underwater": {
  "group": "Water · Underwater",
  "title": "Looking up from underwater",
  "cvar": "r_waterSnell",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Looking up from underwater",
    "html": "<p>From below, the world above is visible only through a bright circle overhead (Snell's window); at flatter angles the surface turns into a mirror reflecting the underwater scene. Needs modern water.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium.</p>\n<ul><li><code>r_waterSnell 0</code> — 1 on.</li><li><code>r_waterSnellOptics 0</code> <em>(restart)</em> — <strong>0</strong> basic, <strong>1</strong> sunlight passes through the surface, <strong>2</strong> also the atmosphere along the path above.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterSnellCompare 2</code> — the plain surface from below. No split screen: Snell's window is a water program of its own.</p>\n<div class=\"how\"><h3>How it works</h3><p>Light bends when crossing the water surface (Snell's law); beyond a critical angle it can't leave and reflects back (total internal reflection).</p></div>\n<h4>Debug</h4>\n<ul><li><code>r_waterSnellDebug 1..6</code> — crossing direction, internal reflection, reflection strength, ray direction, source.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-realism-followup.md\" target=\"_blank\" rel=\"noopener\">rend2-water-realism-followup.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/looking-up-from-underwater-before.jpg",
    "caption": "Before: Plain underside of the surface (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/looking-up-from-underwater-after.jpg",
    "caption": "After: Critical-angle reflection and Snell window (t3_hevil)"
   }
  ]
 },
 "water/underwater-light-patterns-caustics": {
  "group": "Water · Underwater",
  "title": "Underwater light patterns (caustics)",
  "cvar": "r_waterCausticsMode",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Underwater light patterns (caustics)",
    "html": "<p>Rippling bright lines on the bottom of pools, made by waves focusing sunlight. Mode 1 uses a generic pattern; mode 2 derives it from the actual waves above. Needs <a href=\"#f/water/underwater-fog\">underwater fog</a> with <code>r_volumetricWaterSurfaces 1</code>; mode 2 also modern water.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; more light sources cost more.</p>\n<ul><li><code>r_waterCausticsMode 0</code> — <strong>0</strong> off, <strong>1</strong> generic pattern, <strong>2</strong> from the real water surface.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterCausticsCompare</code> — 1 split screen (no caustics left, on surfaces and in the fog), 2 off.</p>\n<ul><li><code>r_waterCausticsLightMask 1</code> <em>(restart)</em> — light sources, add: <strong>1</strong> sun, <strong>2</strong> dynamic lights, <strong>4</strong> baked light.</li><li><code>r_waterCausticsQuality 1</code> — mode 2 detail: 0, 1, 2.</li></ul>\n<div class=\"how\"><h3>How it works</h3><p>A curved water surface bends sunlight into bright lines and dark gaps. Mode 2 estimates that from the wave slopes above each underwater point.</p></div>\n<ul><li><code>r_waterCausticsSlope 1</code> — influence of wave slope.</li><li><code>r_waterCausticsFilter 1</code> — blur deeper patterns.</li><li><code>r_waterCausticsMaxDepth 2048</code> — depth where caustics fade out.</li><li><code>r_waterCausticsLocalMaxLights 1</code> — dynamic lights per point.</li><li><code>r_waterCausticsBakedMode 0</code> — baked light: <strong>0</strong> none, <strong>1</strong> from the surface, <strong>2</strong> generic pattern.</li><li><code>r_waterCausticsBakedStrength 0.35</code> — strength on baked light.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterCausticsDebug 1..7</code> — slope, refracted ray, focus, result, projection, attenuation, interaction.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-surface-caustics.md\" target=\"_blank\" rel=\"noopener\">rend2-surface-caustics.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-light-patterns-caustics-before.jpg",
    "caption": "Before: Caustics disabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-light-patterns-caustics-after.jpg",
    "caption": "After: Caustic light patterns across the pool floor (t3_hevil)"
   }
  ]
 },
 "water/underwater-specks-and-bubbles": {
  "group": "Water · Underwater",
  "title": "Underwater specks and bubbles",
  "cvar": "r_waterParticles",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Underwater specks and bubbles",
    "html": "<p>Drifting specks and tiny rising bubbles around the camera underwater, so clear and murky water feel different. Decorative only.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_waterParticles 0</code> — 1 on.</li><li><code>r_waterParticlesProfile 0</code> — <strong>0</strong> automatic (from the map, else clean), <strong>1</strong> clean, <strong>2</strong> murky, <strong>3</strong> dirty, <strong>-1</strong> none.</li><li><code>r_waterParticlesDensity 1</code>, <code>r_waterParticlesSize 1</code>, <code>r_waterParticlesSpeed 1</code> — amount, size, drift and rise speed.</li><li><code>r_waterParticlesBubbles -1</code> — share of bubbles 0–1; -1 from the profile.</li><li><code>r_waterParticlesDistance 160</code> — radius of the particle cloud around the camera.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterParticlesCompare</code> — 1 split screen, 2 off.</p>\n<h4>Debug</h4>\n<ul><li><code>r_waterParticlesDebug 1..3</code> — placement, without fog in front, statistics.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-water-particles.md\" target=\"_blank\" rel=\"noopener\">rend2-water-particles.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-specks-and-bubbles-before.jpg",
    "caption": "Before: Underwater particles disabled (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-specks-and-bubbles-after.jpg",
    "caption": "After: Drifting specks and bubbles, dirty-water profile (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/underwater-specks-and-bubbles-comparison.gif",
    "caption": "Animated comparison: before left, after right (t3_hevil)"
   }
  ]
 },
 "water/waterfalls-and-rapids": {
  "group": "Water · Waterfalls",
  "title": "Waterfalls and rapids",
  "cvar": "r_waterfall",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Waterfalls and rapids",
    "html": "<p>Falling water breaks up into streaks, turns white where it is aerated, throws mist at the base and churns the pool it falls into. Rapids carry white water downstream. Supported stock waterfalls are recognized automatically; others keep their original look. Needs modern water.</p>\n<p>Tall spillways now keep a continuous, irregular foam apron from the falling sheet into the receiving pool, lit from the map's baked lighting. Shore motion and impact foam also follow the moving water surface more closely.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium to heavy with all layers on.</p>\n<ul><li><code>r_waterfall 0</code> <em>(restart)</em> — 1 modern waterfall sheets.</li><li><code>r_waterfallMist 0</code> — 1 spray and mist at the base (best with volumetric fog).</li><li><code>r_waterfallImpact 0</code> — 1 ripples, turbulence and foam where it lands (needs ripples or the foam field).</li><li><code>r_waterWhitewater 0</code> <em>(restart)</em> — 1 white water in rapids and turbulent streams.</li><li><code>r_waterfallQuality 1</code> — 0–2.</li><li><code>r_waterfallEnvironmentReflection 0</code> — 1: local waterfall reflections with <code>r_cubeMapping 1</code>; enable before map load so the probes can be captured. This is separate from ordinary water's <code>r_waterBodyOptics</code>.</li></ul>\n<p><strong>Compare:</strong> <code>r_waterfallCompare 2</code> — the original waterfall shaders (split screen: <code>r_waterSurfaceCompare 1</code>, which splits waterfalls and water together). <code>r_waterWhitewaterCompare</code> — 1 split screen, 2 off.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> <code>Waterfalls</code> data in <code>cubemaps/&lt;map&gt;/env.json</code> selects sheets and places mist and impact points.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each waterfall gets a profile (small, medium, heavy) that drives its breakup, spray and pool disturbance. White water is carried by the flow and decays.</p></div>\n<ul><li><code>r_waterfallSmallStrength 1</code>, <code>r_waterfallMediumStrength 1</code>, <code>r_waterfallHeavyStrength 1</code> — strength per profile.</li><li><code>r_waterfallWhitewater 1</code>, <code>r_waterfallRefraction 1</code> — aeration brightness, sheet refraction.</li><li><code>r_waterfallGeometry 1</code> <em>(restart)</em> — finer waterfall mesh (visual only).</li><li><code>r_waterfallMistBalance 0.65</code> — 0 spray particles only, 1 full fog mist.</li><li><code>r_waterfallMistDensity 1</code>, <code>r_waterfallMistRadius 1</code> — mist density and size.</li><li><code>r_waterfallMistLens 0</code> — 1: nearby spray wets the <a href=\"#f/weather/water-on-the-camera-lens\">camera lens</a>.</li><li><code>r_waterfallImpactImpulse 1</code>, <code>r_waterfallImpactTurbulence 1</code>, <code>r_waterfallImpactFoam 1</code>, <code>r_waterfallImpactRadius 1</code> — pool push, turbulence, foam, area.</li><li><code>r_waterWhitewaterStrength 1</code>, <code>r_waterWhitewaterThreshold 0.45</code>, <code>r_waterWhitewaterDecay 1.1</code>, <code>r_waterWhitewaterFoam 0.35</code> — white water look, how much turbulence starts it, fade speed, foam left behind.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_waterfallDebug 1..12</code> — classification, flow, motion, refraction, foam, spray, impacts, wireframe.</li><li><code>r_waterfallMistDebug 1</code>, <code>r_waterfallImpactDebug 1</code> — mist emitters, impact areas.</li><li><code>r_waterWhitewaterDebug 1..4</code> — flow, turbulence, white water, foam sources.</li><li><code>r_waterfalls</code> — list waterfall sheets.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-waterfalls.md\" target=\"_blank\" rel=\"noopener\">rend2-waterfalls.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/waterfalls-and-rapids-before.jpg",
    "caption": "Before: Original scrolling waterfall sheets (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/waterfalls-and-rapids-after.jpg",
    "caption": "After: Modern aerated sheets and impact apron (t3_hevil)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/waterfalls-and-rapids-comparison.gif",
    "caption": "Animated comparison: before left, after right (t3_hevil)"
   }
  ]
 },
 "water/river-foam-and-waves-at-rocky-banks": {
  "group": "Water · Waterfalls",
  "title": "River foam and waves at rocky banks",
  "cvar": "r_waterSolidBanks",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "River foam and waves at rocky banks",
    "html": "<p>Waves from the southern waterfall on <code>yavin1b</code> travel down the channel. At a rocky bank, part of a wave reflects and part of its motion dissipates. Foam forms where the falling water hits the pool and where waves break, then follows the current around rocks.</p>\n<ul><li><code>r_waterFlux 1</code> enables wave-aligned foam and waterfall aeration. Values from 0 to 1 control the strength.</li><li><code>r_waterSolidBanks 1</code> includes static rock and bank geometry in the wave, foam and current grids. Run <code>vid_restart</code> and reload the map after changing it.</li><li>Enable <code>r_waterSurface</code>, <code>r_waterInteraction</code>, <code>r_waterFoamField</code>, <code>r_waterFlow</code>, <code>r_waterFlowField</code>, <code>r_waterFlowImpact</code>, <code>r_waterfall</code> and <code>r_waterfallImpact</code> for the complete effect. Both new settings default to 0.</li></ul>\n<p>The bank mask is built at map load. Moving objects can disturb the water through the interaction system. Rock wakes are approximated with stationary circulation in the current field.</p>\n<p>The waterfall and downstream clips show the rendered effect. The wave-height comparison uses the same single impulse on both sides. Red shows crests and blue shows troughs.</p>\n<p>Technical notes and settings are in the <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/42124f10a/docs/rend2-water-flux.md\" target=\"_blank\" rel=\"noopener\">river foam reference</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/water/river-foam-waterfall.webp",
    "caption": "The southern waterfall on yavin1b. Foam spreads from the plunge pool."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/river-foam-downstream.webp",
    "caption": "Farther down yavin1b. Foam follows the current between rocks."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/water/river-wave-reflection-comparison.webp",
    "caption": "The same test wave with the rock mask disabled (left) and enabled (right). Red shows crests and blue shows troughs."
   }
  ]
 },
 "foliage/fuller-grass": {
  "group": "Vegetation · Grass",
  "title": "Fuller grass",
  "cvar": "r_grassCardMode",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Fuller grass",
    "html": "<p>Original grass sprites always turn to face the camera, so they swivel as you walk and look thin from above. This draws each tuft as two or three fixed, crossing cards, so grass stays put and looks like a clump of blades from every angle.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium in dense grass (more geometry and overdraw).</p>\n<ul><li><code>r_grassCardMode 0</code> — <strong>0</strong> original camera-facing sprites, <strong>1</strong> two crossed cards, <strong>2</strong> three cards, <strong>3</strong> three near, two far.</li><li><code>r_grassCardWidth 1</code> — card width.</li><li><code>r_grassCardLodDist 600</code> — mode 3: distance where the third card fades out.</li></ul>\n<p><strong>Compare:</strong> <code>r_grassCardCompare 2</code> — the original sprites.</p>\n<h4>Debug</h4>\n<ul><li><code>r_grassCardDebug 1..6</code> — color by card or direction, force 1/2/3 cards, distance level.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/fuller-grass-before.jpg",
    "caption": "Before: Original camera-facing sprites (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/fuller-grass-after.jpg",
    "caption": "After: Fixed crossed grass cards (yavin1b)"
   }
  ]
 },
 "foliage/wind-through-grass": {
  "group": "Vegetation · Grass",
  "title": "Wind through grass",
  "cvar": "r_foliageWind",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Wind through grass",
    "html": "<p>Original grass sways each tuft in its own small circle, all in step. With this, gusts roll across a field: neighbouring grass leans together and waves of wind travel downwind. Works on stock grass.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_foliageWind 0</code> — 1 on.</li><li><code>r_foliageWindStrength 1</code> — sway strength.</li><li><code>r_foliageWindSpeed 1</code> — gust speed.</li><li><code>r_foliageWindDirection 30</code> — wind direction in degrees (0 = world +X). Plants use the same direction and speed.</li></ul>\n<p><strong>Compare:</strong> <code>r_foliageWindCompare 2</code> — the original sway.</p>\n<h4>Debug</h4>\n<ul><li><code>r_foliageWindDebug 1..4</code> — exaggerated motion, color by bend, freeze time, show large gusts.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-foliage-wind.md\" target=\"_blank\" rel=\"noopener\">rend2-foliage-wind.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/wind-through-grass-before.jpg",
    "caption": "Before: Original individual sway (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/wind-through-grass-after.jpg",
    "caption": "After: Shared wind and gusts, default strength (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/wind-through-grass-comparison.gif",
    "caption": "Animated comparison: before left, after right (yavin1b)"
   }
  ]
 },
 "foliage/sunlight-through-thin-leaves": {
  "group": "Vegetation · Plants",
  "title": "Sunlight through thin leaves",
  "cvar": "r_foliageTransmission",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Sunlight through thin leaves",
    "html": "<p>Grass blades, fern fronds and tree leaves transmit tinted light from either side. Sunlight and the softer light of the surroundings both contribute, so leaves inside a crown can receive light without turning into glowing objects. Leaf cards keep their authored smooth lighting normals as the camera moves, avoiding normal-sign seams at grazing views. This does not alter model geometry. Bark and ordinary opaque objects keep their own materials.</p>\n<ul><li><code>r_foliageTransmission 0</code> - <strong>0</strong> off (default), <strong>1</strong> corrected two-sided sun transmission. Saved; changes immediately.</li><li><code>r_foliageAmbientTransmission 0</code> - <strong>0</strong> off (default), <strong>1</strong> ambient light through leaves. Saved; changes immediately; independent of the sun mode.</li><li><code>r_foliageShadowTransmission 0</code> - <strong>0</strong> off (default), <strong>1</strong> optional filtered sun through the canopy. Saved; needs <code>r_sunShadowMode 1</code> and <strong><code>vid_restart</code></strong>.</li></ul>\n<p><strong>Recommended inexpensive setup:</strong> enable the first two settings. Add the third for filtered sunlight behind other leaves. Solid scenery still blocks it; this is a canopy approximation, not light transport through every individual leaf. Sunlight needs a map sun or <code>r_forceSun 1</code> and <code>r_sunlightMode 1</code> or <code>2</code>. Direct transmission takes precedence over the older <code>r_foliageSSS</code> approximation. Wind and plant interaction are independent.</p>\n<p class=\"cost\"><strong>Cost:</strong> direct and ambient modes add no geometry, render targets or blur passes. Ambient models use their existing grid/probe lighting; stock grass uses its baked irradiance estimate. The optional canopy mode adds three reduced-resolution shadow views and receiver lookups, so it has a higher cost. With ray traced sun, models reuse its visibility and grass retains ambient transmission only.</p>\n<p>Details, material maps and limits: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-foliage-transmission.md\" target=\"_blank\" rel=\"noopener\">foliage lighting</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-lighting-v3-grass-before.jpg",
    "caption": "Before: grass, leaf lighting off (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-lighting-v3-grass-after.jpg",
    "caption": "After: grass, two-sided leaf lighting with ambient and filtered sun (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-lighting-v3-ferns-before.jpg",
    "caption": "Before: ferns, leaf lighting off (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-lighting-v3-ferns-after.jpg",
    "caption": "After: ferns, two-sided leaf lighting with ambient and filtered sun (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-lighting-v3-trees-before.jpg",
    "caption": "Before: trees, leaf lighting off (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-lighting-v3-trees-after.jpg",
    "caption": "After: trees, two-sided leaf lighting with ambient and filtered sun (yavin1b)"
   }
  ]
 },
 "foliage/light-through-leaves-and-grass": {
  "group": "Vegetation · Plants",
  "title": "Light through leaves and grass",
  "cvar": "r_foliageSSS",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Light through leaves and grass",
    "html": "<p>For sunlight independent of baked brightness, use <a href=\"#f/foliage/sunlight-through-thin-leaves\">Sunlight through thin leaves</a>.</p>\n<p>Leaves can transmit a little light instead of appearing like solid, opaque cards. SSS softens their diffuse lighting and adds a tinted glow when light is behind the leaf. Works on grass sprites, fern fronds and recognized tree leaves; trunks and bark keep their original shading.</p>\n<ul><li><code>r_foliageSSS 0</code> — <strong>0</strong> off (default), <strong>1</strong> on. Saved setting; changes immediately.</li><li>Works independently of wind and plant interaction. Models are recognized by the conservative vegetation classifier automatically; <code>r_autoFoliage 2</code> also admits its broader leaf-card classification.</li></ul>\n<p class=\"cost\"><strong>Cost:</strong> light; a local thin-leaf approximation with no extra render targets or blur passes. Grass uses its existing baked illumination. Model SSS uses per-pixel lighting; fast vertex lighting and LTC area-light integrals keep their existing response.</p>\n<p><strong>Sunny stock-map test:</strong> enable <code>r_forceSun 1</code> before comparing. Keep the sun and exposure identical in both views. Transmission now also works on baked-lit ferns in the default <code>r_sunlightMode 1</code>.</p>\n<p>Design notes and limitations: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-foliage-sss.md\" target=\"_blank\" rel=\"noopener\">rend2-foliage-sss.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-sss-sun-grass-before.jpg",
    "caption": "Before: Grass, sun on, SSS off (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-sss-sun-grass-after.jpg",
    "caption": "After: Grass, sun on, SSS on (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-sss-sun-ferns-before.jpg",
    "caption": "Before: Fern leaves, sun on, SSS off (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-sss-sun-ferns-after.jpg",
    "caption": "After: Fern leaves, sun on, SSS on (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-sss-sun-trees-before.jpg",
    "caption": "Before: Tree leaves, sun on, SSS off (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/foliage-sss-sun-trees-after.jpg",
    "caption": "After: Tree leaves, sun on, SSS on (yavin1b)"
   }
  ]
 },
 "foliage/leaf-flutter": {
  "group": "Vegetation · Plants",
  "title": "Leaf flutter",
  "cvar": "r_leafFlutter",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Leaf flutter",
    "html": "<p>Leaves and vines on plant models tremble slightly in the air while trunks and branches stay still. Needs <code>r_autoFoliage 1</code> or <code>2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_leafFlutter 0</code> — 1 on.</li><li><code>r_leafFlutterStrength 1</code> — amplitude; 1 is about 1.5 units.</li><li><code>r_leafFlutterSpeed 1</code> — speed.</li><li><code>r_leafFlutterNormal 0.25</code> — let lighting flicker with the motion; 0 motion only.</li></ul>\n<p><strong>Compare:</strong> <code>r_leafFlutterCompare 2</code> — still leaves.</p>\n<h4>Debug</h4>\n<ul><li><code>r_leafFlutterDebug &lt;bits&gt;</code> — 1 exaggerate, 2 freeze, 4 highlight fluttering surfaces, 8 color by displacement.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-leaf-flutter.md\" target=\"_blank\" rel=\"noopener\">rend2-leaf-flutter.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/leaf-flutter-before.jpg",
    "caption": "Before: Leaf flutter disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/leaf-flutter-after.jpg",
    "caption": "After: Leaf flutter at default strength (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/leaf-flutter-comparison.gif",
    "caption": "Animated comparison: before left, after right (yavin1b)"
   }
  ]
 },
 "foliage/ferns-and-fronds": {
  "group": "Vegetation · Plants",
  "title": "Ferns and fronds",
  "cvar": "r_plantWind",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Ferns and fronds",
    "html": "<p>Ferns and similar plants bend frond by frond in the wind and swing back naturally after being pushed, instead of moving as one rigid model. Needs <code>r_autoFoliage 1</code> or <code>2</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium (CPU) near many plants.</p>\n<ul><li><code>r_plantWind 0</code> — 1 wind on fronds.</li><li><code>r_plantWindStrength 1</code> — wind strength, 0–4.</li><li><code>r_plantStiffness 1</code> — higher is stiffer, with a faster swing.</li></ul>\n<p><strong>Compare:</strong> <code>r_plantWindCompare 2</code> — no wind on fronds.</p>\n<div class=\"how\"><h3>How it works</h3><p>Each recognized plant gets a short chain of segments per frond, simulated on the CPU like a springy rod and used to bend the model and its shadow. Near plants get a full simulation, farther ones a coarse one, distant ones stay still.</p></div>\n<ul><li><code>r_plantSimDistance 1500</code> — full simulation within this distance.</li><li><code>r_plantWindDistance 3000</code> — beyond this, plants don't move.</li><li><code>r_plantSimMaxPlants 96</code> — plants simulated per frame (touched plants always are).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_plantDebug &lt;bits&gt;</code> — 1 frond lines, 2 color by segment, 4 by bone, 8 by contact side, 16 print cost, 32 saber cut steps.</li><li><code>r_plantSimInfo</code> — list simulated plants, cut plants and fallen pieces.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/ferns-and-fronds-before.jpg",
    "caption": "Before: Frond wind disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/ferns-and-fronds-after.jpg",
    "caption": "After: Frond wind at its default strength (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/ferns-and-fronds-comparison.gif",
    "caption": "Animated comparison: before left, after right (yavin1b)"
   }
  ]
 },
 "foliage/walking-through-vegetation": {
  "group": "Vegetation · Interaction",
  "title": "Walking through vegetation",
  "cvar": "r_foliageInteraction",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Walking through vegetation",
    "html": "<p>Grass and ferns bend where your body or an NPC touches them and spring back after you pass. Grass you stood on stays a little flattened for a few seconds. Plants need <code>r_autoFoliage</code>; grass works as is.</p>\n<p class=\"cost\"><strong>Cost:</strong> light to medium in dense nearby vegetation.</p>\n<ul><li><code>r_foliageInteraction 0</code> — 1 on.</li><li><code>r_foliageInteractionStrength 1</code> — how far stems bend; 1 is about 45° at full contact.</li><li><code>r_foliageInteractionNPCs 1</code> — 0 only you, 1 also nearby NPCs and players.</li><li><code>r_grassTrample 0.25</code> — how much bend trampled grass keeps; 0 none.</li><li><code>r_grassTrampleRecovery 6</code> — seconds for trampled grass to stand up.</li></ul>\n<p><strong>Compare:</strong> <code>r_foliageInteractionCompare 2</code> — plants that don't react.</p>\n<div class=\"how\"><h3>How it works</h3><p>The game sends simple capsule shapes for nearby characters. Plants push their frond chains away from them. Grass uses a small texture around the player that stores how far each spot is bent and lets it spring back; near grass is split into curved blades so it can bend smoothly.</p></div>\n<ul><li><code>r_foliageInteractionRadius 1</code> — size of the character shapes.</li><li><code>r_foliageInteractionMaxInteractors 8</code> — characters per frame, you first.</li><li><code>r_grassBendSegments 4</code> — segments per nearby grass blade; 1 flat cards.</li><li><code>r_grassBendLodDist 800</code> — distance where curved blades become flat cards.</li><li><code>r_foliageBendFieldSize 256</code> <em>(restart)</em> — grass bend texture resolution (64, 128, 256).</li><li><code>r_foliageBendFieldExtent 1024</code> — area it covers around you.</li><li><code>r_foliageBendFieldStrength 1</code> — grass bend strength; 0 grass doesn't react.</li><li><code>r_foliageBendFieldRecoveryTime 0.8</code> — seconds for grass to come back.</li><li><code>r_foliageBendFieldDamping 0.6</code> — 1 no overshoot, lower more sway.</li><li><code>r_foliageBendFieldImpulse 1</code> — extra drag when running through.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_foliageInteractionDebug &lt;bits&gt;</code> — 1 shapes, 2 exaggerate, 4 interaction only, 8 contact heat, 16 freeze, 32 player only.</li><li><code>r_foliageBendFieldDebug &lt;bits&gt;</code> — 1 bend overlay, 2 covered area, 4 freeze, 8 exaggerate.</li><li><code>r_foliageBendFieldClear</code> — reset grass.</li><li><code>r_foliageInteractionList</code> — characters sent, grass state, active Force waves.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-foliage-interaction.md\" target=\"_blank\" rel=\"noopener\">rend2-foliage-interaction.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/walking-through-vegetation-before.jpg",
    "caption": "Before: Character contact disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/walking-through-vegetation-after.jpg",
    "caption": "After: Fronds bending away from the character (yavin1b)"
   }
  ]
 },
 "foliage/force-push-and-pull": {
  "group": "Vegetation · Interaction",
  "title": "Force push and pull",
  "cvar": "r_foliageForceWaves",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Force push and pull",
    "html": "<p>A Force push or pull, by you or an NPC, sweeps a wave through plants, grass and leaves in front of the caster: away for push, toward for pull, then they settle. Plants behind the caster or out of reach don't move. Needs <code>r_foliageInteraction 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_foliageForceWaves 0</code> — 1 on.</li></ul>\n<p><strong>Compare:</strong> <code>r_foliageForceWavesCompare 2</code> — plants ignore the Force.</p>\n<ul><li><code>r_foliageForceWaveStrength 1</code> — strength, 0–4.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_foliageInteractionDebug 1</code> — wave front and reach: orange push, magenta pull.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/force-push-and-pull-before.jpg",
    "caption": "Before: Force push with plant response disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/force-push-and-pull-after.jpg",
    "caption": "After: Force push with plant response enabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/force-push-and-pull-comparison.gif",
    "caption": "Animated comparison: before left, after right (yavin1b)"
   }
  ]
 },
 "foliage/cutting-plants-with-a-saber": {
  "group": "Vegetation · Interaction",
  "title": "Cutting plants with a saber",
  "cvar": "r_foliageSaberCut",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Cutting plants with a saber",
    "html": "<p>Attacking with a saber cuts fern fronds and plant cards it sweeps through. A partial cut stays attached; a severed piece falls, lies on the ground and sinks away. A blade simply resting in a plant doesn't cut. Cuts last until the map changes. Needs moving plants (<code>r_autoFoliage</code> with <code>r_plantWind 1</code> or <code>r_foliageInteraction 1</code>).</p>\n<p class=\"cost\"><strong>Cost:</strong> medium while cutting, limited by the piece count.</p>\n<ul><li><code>r_foliageSaberCut 0</code> — 1 on.</li></ul>\n<p><strong>Compare:</strong> <code>r_foliageSaberCutCompare 2</code> — no new cuts (cut plants stay cut until <code>r_foliageSaberCutReset</code>).</p>\n<ul><li><code>r_foliageSaberCutPieces 48</code> — fallen pieces at once; 0 makes cut parts vanish.</li><li><code>r_foliageSaberCutPieceTime 20</code> — seconds a piece lies on the ground.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_foliageSaberCutReset</code> — restore all cut plants.</li><li><code>r_foliageSaberCutTest [height] [partial]</code> — cut the nearest plant; height is a fraction, default 0.5.</li><li><code>r_plantDebug 32</code> — recent blade sweeps; red ones cut.</li></ul>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/cutting-plants-with-a-saber-before.jpg",
    "caption": "Before: The same attacks with plant cuts disabled (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/cutting-plants-with-a-saber-after.jpg",
    "caption": "After: Cut fronds and fallen pieces (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/cutting-plants-with-a-saber-comparison.gif",
    "caption": "Animated comparison: before left, after right (yavin1b)"
   }
  ]
 },
 "post-processing/tone-mapping": {
  "group": "Image and camera",
  "title": "Tone mapping",
  "cvar": "r_toneMapMode",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Tone mapping",
    "html": "<p>The renderer computes light far brighter than a monitor can show: sky, lamps, saber blades. The tone mapper squeezes that range onto your screen and decides how contrasty the image looks and what happens to very bright colors. Pick the look you like; every curve costs the same. Needs <code>r_hdr 1</code> and <code>r_toneMap 1</code>.</p>\n<ul><li><code>r_toneMapMode 0</code> — <strong>0</strong> Rend2's original filmic curve. <strong>1</strong> ACES, the film look of many modern games: stronger contrast; very bright colored lights can shift hue. <strong>2</strong> AgX-like: gentler contrast; bright colored lights fade to white without changing hue.</li></ul>\n<p><strong>Compare:</strong> <code>r_toneMapCompare</code> — 1 split screen (original curve left, <code>r_toneMapMode</code> right), 2 original curve, 3 three strips: original / ACES / AgX.</p>\n<h4>Debug</h4>\n<ul><li><code>r_toneMapDebug 1..3</code> — raw HDR image, image after exposure, exposure in false color.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-tonemapping.md\" target=\"_blank\" rel=\"noopener\">rend2-tonemapping.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/tone-mapping-before.jpg",
    "caption": "Before: Original Rend2 filmic curve (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/tone-mapping-after.jpg",
    "caption": "After: ACES fitted curve (yavin1b)"
   }
  ]
 },
 "post-processing/brightness-and-exposure": {
  "group": "Image and camera",
  "title": "Brightness and exposure",
  "cvar": "r_autoExposure",
  "rend2": "Rend2's automatic exposure; this build adds the physical camera.",
  "mod": false,
  "sections": [
   {
    "title": "Brightness and exposure",
    "html": "<p>Rend2's original auto exposure is on by default. HDR tone mapping needs <code>r_hdr 1</code> and <code>r_toneMap 1</code>. For smoother indoor and outdoor transitions, see <a href=\"#f/post-processing/gameplay-auto-exposure\">Gameplay auto exposure</a>.</p>\n<ul><li><code>r_autoExposure 1</code> — in camera mode 0, 0 uses fixed brightness and 1 adapts to the scene.</li><li><code>r_exposureCompensation 0</code> — the simplest brightness control, in stops: <code>1</code> is twice as bright, <code>-1</code> half. Works in every mode below.</li></ul>\n<h3 class=\"sub\">Physical camera (optional)</h3>\n<p>Instead of the original adaptation you can use real camera settings, mostly useful for screenshots and fixed shots.</p>\n<ul><li><code>r_cameraMode 0</code> — <strong>0</strong> original exposure (above). <strong>1</strong> manual camera: brightness comes from ISO, aperture and shutter time. <strong>2</strong> automatic camera: meters the scene and adapts within the limits below.</li><li><code>r_cameraISO 100</code>, <code>r_cameraAperture 16</code>, <code>r_cameraShutterSeconds 0.008</code> — mode 1. Higher ISO, a smaller f-number or a longer shutter make the image brighter. The aperture does not blur anything: there is no depth of field yet.</li><li><code>r_cameraAutoEVMin -6</code> — mode 2: the darkest scene it fully adapts to. Raise it to keep dark areas dark.</li><li><code>r_cameraAutoEVMax 20</code> — mode 2: the brightest scene it fully adapts to. Lower it to keep bright areas bright.</li><li><code>r_motionBlurPhysicalShutter 0</code> — 1: in modes 1–2, <a href=\"#f/post-processing/motion-blur\">motion blur</a> length follows <code>r_cameraShutterSeconds</code> instead of the shutter angle.</li></ul>\n<p><strong>Compare:</strong> <code>r_cameraCompare 2</code> — the original exposure. No split screen: the scene is metered once for the whole view.</p>\n<div class=\"how\"><h3>How it works</h3><p>Manual mode converts ISO, aperture and shutter into an exposure value (EV100), as a light meter would. Automatic mode measures the average scene brightness and moves toward it, clamped to the EV range. Exposure compensation is applied on top.</p></div>\n<ul><li><code>r_cameraExposure 0</code> — mode 0 only: a fixed gain in stops.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_cameraDebug 1</code> — print the camera and meter state once per second.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-physical-camera.md\" target=\"_blank\" rel=\"noopener\">rend2-physical-camera.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/brightness-and-exposure-before.jpg",
    "caption": "Before: Exposure compensation 0 (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/brightness-and-exposure-after.jpg",
    "caption": "After: Exposure compensation +1.5 (vjun1)"
   }
  ]
 },
 "post-processing/gameplay-auto-exposure": {
  "group": "Image and camera",
  "title": "Gameplay auto exposure",
  "cvar": "r_gameplayAutoExposure",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Gameplay auto exposure",
    "html": "<p>Entering a dark passage can take a moment to get used to. Stepping back into bright light reduces exposure faster, so the sky and other broad highlights recover their detail. Small lights and nearly black areas have less influence on the meter.</p>\n<ul><li><code>r_gameplayAutoExposure 0</code> — <strong>0</strong> original meter (default), <strong>1</strong> gameplay meter. Changes immediately. Needs <code>r_hdr 1</code> and <code>r_toneMap 1</code>.</li><li><code>r_gameplayAutoExposureBoost 1</code> — allow up to one extra stop in dark scenes in legacy mode on maps using the default bounds. Range 0–2 stops. Map-authored bounds and debug overrides still take priority.</li><li><code>r_gameplayAutoExposureHeadroom 3</code> — limit the exposure requested by a broad bright area. The value is expressed in stops above the metered gray.</li></ul>\n<p>To try it with the usual camera, use <code>r_cameraMode 0</code>, <code>r_autoExposure 1</code> and <code>r_gameplayAutoExposure 1</code>. Physical auto mode 2 can use the same meter within its EV100 limits. Physical manual exposure and the HUD keep their existing behavior.</p>\n<p>In the train carriage, the door area was about 1.9 times as bright in the final linearized image, with almost the same HDR input. On the roof, about 0.8% of pixels reached the display clipping threshold with the gameplay meter, compared with 49.7% when the old exposure range was extended for debugging. These SP captures use matching camera poses and diagnostic previews with the original baked lighting disabled.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/gameplay-auto-exposure-carriage-before.jpg",
    "caption": "Before: Original auto exposure in the train carriage (t1_rail 100)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/gameplay-auto-exposure-carriage-after.jpg",
    "caption": "After: Gameplay auto exposure in the carriage. See the door at the far end."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/gameplay-auto-exposure-roof-before.jpg",
    "caption": "Before: Extended legacy debug range on the train roof (t1_rail 017)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/gameplay-auto-exposure-roof-after.jpg",
    "caption": "After: Gameplay auto exposure retains the sky tones on the roof."
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/gameplay-auto-exposure-rift-before.jpg",
    "caption": "Before: Original auto exposure on the rift stairs (t3_rift 149)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/gameplay-auto-exposure-rift-after.jpg",
    "caption": "After: Gameplay auto exposure gives the stair edges more definition."
   }
  ]
 },
 "post-processing/bloom": {
  "group": "Image and camera",
  "title": "Bloom",
  "cvar": "r_bloom",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Bloom",
    "html": "<p>A soft halo around sabers, lamps and glowing panels. The original JKA \"dynamic glow\" blurs only surfaces whose shader is marked as glowing, with the same strength whatever their brightness. HDR bloom works from actual brightness: a brighter light glows more, and the halo is wider and smoother.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_bloom -1</code> — <strong>-1</strong> original dynamic glow (switched by the original <code>r_dynamicGlow</code>). <strong>0</strong> off. <strong>1</strong> HDR bloom; needs <code>r_hdr 1</code> and <code>r_toneMap 1</code>.</li></ul>\n<p>HDR bloom (<code>r_bloom 1</code>):</p>\n<ul><li><code>r_bloomIntensity 0.15</code> — strength of the halo.</li><li><code>r_bloomScatter 0.7</code> — how wide it spreads.</li><li><code>r_bloomSceneIntensity 0</code> — by default only glowing materials bloom. Raise it to let any very bright pixel bloom too: sun glints, bright sky, lit fog.</li></ul>\n<p>Original glow (<code>r_bloom -1</code>):</p>\n<ul><li><code>r_dynamicGlowBloom 0.0</code> — also let bright parts of the scene glow, not only glow-marked surfaces.</li></ul>\n<p><strong>Compare:</strong> <code>r_bloomCompare</code> — 1 split screen (original glow left, HDR bloom right), 2 the original glow. The original glow is what <code>r_dynamicGlow</code> sets; with <code>r_dynamicGlow 0</code> the original side has none.</p>\n<div class=\"how\"><h3>How it works</h3><p>HDR bloom takes the image before tone mapping, blurs progressively smaller copies of its bright parts and adds them back. Glowing materials always contribute; other pixels contribute only above a brightness threshold, scaled by <code>r_bloomSceneIntensity</code>.</p></div>\n<ul><li><code>r_bloomThreshold 2.0</code> — brightness where scene bloom starts.</li><li><code>r_bloomKnee 0.5</code> — how softly it fades in around the threshold.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-bloom.md\" target=\"_blank\" rel=\"noopener\">rend2-bloom.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/bloom-before.jpg",
    "caption": "Before: Bright panel edges with HDR bloom bypassed. "
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/bloom-after.jpg",
    "caption": "After: A soft halo around the lit panel edges. Compare the halo immediately outside the purple strips. HDR bloom intensity is 0.32."
   }
  ]
 },
 "post-processing/color-grading": {
  "group": "Image and camera",
  "title": "Color grading",
  "cvar": "r_colorGrading",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Color grading",
    "html": "<p>Applies a color filter to the whole image — warmer, colder, faded, more contrast — from a LUT file (<code>.cube</code>), the format photo and video editors export. Stock maps have no LUT, so nothing changes until you provide one. Needs <code>r_hdr 1</code> and <code>r_toneMap 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_colorGrading 0</code> — 1 on; does nothing without a LUT.</li><li><code>r_colorGradingLUT \"\"</code> — a <code>.cube</code> file in the game data, for example <code>luts/warm.cube</code> in <code>base/</code> or a pk3. Empty uses the map's own LUT if it has one; <code>*identity</code> is neutral.</li><li><code>r_colorGradingIntensity 1</code> — 0 original colors … 1 the full LUT.</li></ul>\n<p><strong>Compare:</strong> <code>r_colorGradingCompare</code> — 1 split screen (ungraded left), 2 ungraded.</p>\n<p class=\"mod\"><strong>Mod authors:</strong> put <code>maps/&lt;map&gt;.cube</code> next to the <code>.bsp</code>; it loads with the map unless the player sets <code>r_colorGradingLUT</code>.</p>\n<div class=\"how\"><h3>How it works</h3><p>A 3D LUT is a table that gives an output color for every input color. The renderer looks up each pixel of the final image in it and blends the result with the original by <code>r_colorGradingIntensity</code>.</p></div>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/color-grading-before.jpg",
    "caption": "Before: No color grading (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/color-grading-after.jpg",
    "caption": "After: Example warm LUT (yavin1b)"
   }
  ]
 },
 "post-processing/motion-blur": {
  "group": "Image and camera",
  "title": "Motion blur",
  "cvar": "r_motionBlur",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Motion blur",
    "html": "<p>Fast camera turns and moving characters or sabers leave short streaks, like film. The HUD and menus stay sharp. The original game has no motion blur. Needs <code>r_hdr 1</code>.</p>\n<p class=\"cost\"><strong>Cost:</strong> medium; grows with resolution and sample count.</p>\n<ul><li><code>r_motionBlur 0</code> <em>(restart)</em> — 1 on.</li><li><code>r_motionBlurShutterAngle 180</code> — streak length. 180° blurs half a frame of motion (the film standard); 360 is longer, 90 shorter.</li><li><code>r_motionBlurReferenceFps 60</code> — the frame rate the shutter angle refers to, so the blur looks the same at 60 and 144 fps. 0 uses your real frame time: blur gets shorter as fps rises.</li><li><code>r_motionBlurMaxPixels 32</code> — longest streak, in pixels at 1080p.</li><li><code>r_motionBlurQuality 1</code> — 0 low, 1 medium, 2 high. Higher removes graininess in long streaks.</li><li><code>r_motionBlurViewModelScale 0.5</code> — blur on your own hands, weapon and saber in first person.</li></ul>\n<p><strong>Compare:</strong> <code>r_motionBlurCompare</code> — 1 split screen (sharp left), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>Every pixel stores how far its surface moved since the last frame. The blur samples along that movement. A camera cut or teleport would produce a huge false streak, so a jump bigger than the limits below resets the history instead.</p></div>\n<ul><li><code>r_motionBlurSamples 0</code> — exact samples per pixel; 0 takes them from the quality.</li><li><code>r_motionBlurCutDistance 256</code>, <code>r_motionBlurCutAngle 75</code> — camera movement (units) or rotation (degrees) in one frame treated as a cut.</li><li><code>r_motionBlurShutterScale 1</code>, <code>r_motionBlurReset 0</code> — set by the game (longer exposure during Force Speed, reset after cuts). Don't change them.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_motionBlurDebug 1..5</code> — velocity, camera velocity, object velocity, sample count, blur contribution.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-motion-blur.md\" target=\"_blank\" rel=\"noopener\">rend2-motion-blur.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/motion-blur-before.jpg",
    "caption": "Before: Sharp camera pan (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/motion-blur-after.jpg",
    "caption": "After: Camera motion blur, 180-degree shutter (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/motion-blur-comparison.gif",
    "caption": "Animated comparison: before left, after right (vjun1)"
   }
  ]
 },
 "post-processing/anti-aliasing-smaa": {
  "group": "Image and camera",
  "title": "Anti-aliasing (SMAA)",
  "cvar": "r_smaa",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Anti-aliasing (SMAA)",
    "html": "<p>Smooths jagged geometry edges.</p>\n<p class=\"cost\"><strong>Cost:</strong> light.</p>\n<ul><li><code>r_smaa 0</code> <em>(restart)</em> — <strong>1</strong> SMAA 1x. <strong>2</strong> SMAA T2x: also smooths over two frames, with a slight camera jitter.</li><li><code>r_smaaQuality 2</code> <em>(restart)</em> — 0 low, 1 medium, 2 high, 3 ultra.</li></ul>\n<p><strong>Compare:</strong> <code>r_smaaCompare</code> — 1 split screen (no anti-aliasing left; <code>r_smaa 1</code> only, T2x jitters the whole view), 2 off.</p>\n<div class=\"how\"><h3>How it works</h3><p>SMAA finds edges in the finished image and blends pixels along them. It does not fix shimmering of very thin moving details, such as distant fences or grass.</p></div>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/anti-aliasing-smaa-before.jpg",
    "caption": "Before: SMAA disabled (vjun1)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/anti-aliasing-smaa-after.jpg",
    "caption": "After: SMAA, quality 3 (vjun1)"
   }
  ]
 },
 "post-processing/distortion-color-fringes": {
  "group": "Image and camera",
  "title": "Distortion color fringes",
  "cvar": "r_refractionChromaticAberration",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Distortion color fringes",
    "html": "<p>Screen-distortion effects (Force push, some weapon shots, refractive shaders) split red, green and blue slightly, like a cheap lens. Rend2 always drew fixed fringes; this makes them adjustable.</p>\n<ul><li><code>r_refractionChromaticAberration -1</code> — <strong>-1</strong> Rend2's original fixed fringes. <strong>0</strong> none. Above 0 the fringe width (0.05 subtle).</li></ul>\n<p><strong>Compare:</strong> <code>r_refractionChromaticAberrationCompare 2</code> — Rend2's original fringes. No split screen: the refraction is computed per vertex.</p>"
   }
  ],
  "media": []
 },
 "post-processing/linear-lighting-experimental": {
  "group": "Image and camera",
  "title": "Linear lighting (experimental)",
  "cvar": "r_linearLighting",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Linear lighting (experimental)",
    "html": "<p>Every stock map stores its lighting in screen color values, and the game mixes textures and light in those values. Linear lighting converts everything to real light amounts first, as on HDR-lit maps. Overlapping lights, dynamic lights on lightmapped walls and soft gradients add up more naturally, but stock maps can look noticeably different.</p>\n<p>Known side effects: sabers, blaster bolts, explosions and other effects drawn by game code look brighter and paler; the original dynamic glow gets weaker; 3D models in menus look darker.</p>\n<ul><li><code>r_linearLighting 0</code> <em>(restart)</em> — 1 on. Needs <code>r_hdr 1</code>, <code>r_toneMap 1</code> and <code>r_overBrightBits 0</code>; otherwise it is ignored.</li></ul>\n<p>No compare cvar: lightmaps and textures are converted when they load, so only <code>vid_restart</code> switches it.</p>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-tonemapping.md#linear-lighting-r_linearlighting-experimental\" target=\"_blank\" rel=\"noopener\">rend2-tonemapping.md</a>.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/linear-lighting-experimental-before.jpg",
    "caption": "Before: Stock display-encoded lighting (t2_rogue)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/post-processing/linear-lighting-experimental-after.jpg",
    "caption": "After: Experimental linear-light rendering (t2_rogue) Three fixed test point lights. HDR, tone mapping and overbright 0; SSR bypassed. Other comparison settings remain unchanged."
   }
  ]
 },
 "under-the-hood/material-classification": {
  "group": "Under the hood · Recognition systems",
  "title": "Material classification",
  "cvar": "r_materialClassification",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Material classification",
    "html": "<p>The renderer can identify rock, masonry, metal, wood, fabric and other surface types from shader tags, authored material maps and conservative name hints. This is metadata: classification alone does not change the picture or replace Auto PBR. It lets <a href=\"#f/materials/fine-material-detail\">fine material detail</a> and <a href=\"#f/materials/stone-joints-and-relief\">stone joints</a> choose a suitable pattern. Uncertain surfaces stay unknown.</p>\n<ul><li><code>r_materialClassification 0</code> <em>(restart)</em> — 1 classify materials.</li></ul>\n<p class=\"mod\"><strong>Mod authors:</strong> <code>surfaceMaterial &lt;type&gt;</code> at shader scope overrides inference, including <code>surfaceMaterial unknown</code>. It is separate from the lit-stage <code>materialType hair|eye</code> keyword.</p>\n<h4>Debug</h4>\n<ul><li><code>r_materialClassificationDebug 1</code> — colors by surface type.</li><li><code>r_materialClassificationDump</code> — list the result and its evidence.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-material-classification.md\" target=\"_blank\" rel=\"noopener\">rend2-material-classification.md</a>.</p>"
   }
  ],
  "media": []
 },
 "under-the-hood/recognizing-stock-plants": {
  "group": "Under the hood · Recognition systems",
  "title": "Recognizing stock plants",
  "cvar": "r_autoFoliage",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Recognizing stock plants",
    "html": "<p>Stock plant models aren't marked as plants, so the renderer guesses from their names and structure which parts are leaves, fronds or stems. On its own this changes nothing visible, but <a href=\"#f/foliage/leaf-flutter\">leaf flutter</a>, <a href=\"#f/foliage/ferns-and-fronds\">frond motion</a>, <a href=\"#f/foliage/walking-through-vegetation\">walking through plants</a> and <a href=\"#f/foliage/cutting-plants-with-a-saber\">saber cuts</a> need it.</p>\n<ul><li><code>r_autoFoliage 0</code> — <strong>0</strong> off, <strong>1</strong> only safe matches, <strong>2</strong> also uncertain ones (experimental; may move things that shouldn't).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_autoFoliageDebug 1</code>, <code>2</code> — color recognized surfaces; 2 also uncertain candidates.</li><li><code>r_autoFoliageDebug 3</code> - show shading normals of recognized foliage (use <code>r_autoFoliage 1</code> or <code>2</code>).</li><li><code>r_autoFoliageList [filter]</code> — print recognized plants and their frond skeletons.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-auto-grass.md\" target=\"_blank\" rel=\"noopener\">rend2-auto-grass.md</a>.</p>"
   }
  ],
  "media": []
 },
 "under-the-hood/distant-offscreen-bodies": {
  "group": "Under the hood · Culling",
  "title": "Distant offscreen bodies",
  "cvar": "r_characterCull",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Distant offscreen bodies",
    "html": "<p><code>r_characterCull 1</code> skips distant offscreen NPC bodies and their shadows before renderer bone/lighting work. Gameplay, projectiles, Force powers and thrown sabers continue normally. <code>r_characterCullDistance 256</code> keeps nearby bodies; large/elevated bodies get more range, flying enemies and AT-ST are exempt. Cinematics and portal/mirror scenes retain the full path. Set <code>r_characterCull 0</code> for exact legacy behavior. This is an approximation for distant shadows; see <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-character-render-culling.md\" target=\"_blank\" rel=\"noopener\">policy and validation</a>.</p>\n<p><strong>Compare:</strong> <code>r_characterCullCompare 2</code> — draw every body, for a quick speed or shadow check. No split screen: it changes what is drawn, not how it looks.</p>\n<h4>Debug</h4>\n<ul><li><code>r_characterCullStats 1</code> — culling counts; 2 per-body details.</li></ul>"
   }
  ],
  "media": []
 },
 "under-the-hood/sky-portal-speed-up": {
  "group": "Under the hood · Culling",
  "title": "Sky portal speed-up",
  "cvar": "r_skyPortalCull",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Sky portal speed-up",
    "html": "<p>On maps with a sky portal (a separate scene shown through the sky), the portal scene is shaded only where the main view leaves the sky visible. The image is unchanged.</p>\n<ul><li><code>r_skyPortalCull 1</code> — shade only the visible part of the portal view; 0 disables the optimization. It conservatively falls back when <code>r_sunShadowMode</code> and <code>r_sunShadowAlphaCasters</code> are both enabled, preserving the background of non-opaque alpha casters. Models with forced entity transparency or distortion also retain the full skyportal background.</li></ul>\n<p><strong>Compare:</strong> <code>r_skyPortalCullCompare 2</code> — shade the whole portal view, to measure the saving.</p>"
   }
  ],
  "media": []
 },
 "under-the-hood/rain-culling": {
  "group": "Under the hood · Culling",
  "title": "Rain culling",
  "cvar": "r_weatherCull",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rain culling",
    "html": "<p>Rain is drawn in chunks around the camera; chunks outside the view can be skipped. The rain looks the same.</p>\n<ul><li><code>r_weatherCull 0</code> — 1 skip the chunks outside the view.</li></ul>\n<p><strong>Compare:</strong> <code>r_weatherCullCompare 2</code> — draw every chunk, to measure the saving.</p>\n<h4>Debug</h4>\n<ul><li><code>r_weatherDebugChunks 1</code> — show chunk bounds; 2 also prints them.</li></ul>"
   }
  ],
  "media": []
 },
 "under-the-hood/rendering-fast-paths": {
  "group": "Under the hood · Culling",
  "title": "Rendering fast paths",
  "cvar": "r_worldSurfaceList",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Rendering fast paths",
    "html": "<p>These reduce submission or shading work. They are already enabled for fresh settings; older saved values are kept. Use 0 on an individual switch to return to its reference path. Supported materials and hardware use the faster path; other draws fall back automatically. The benefit depends on the scene and is not a promise of higher FPS everywhere.</p>\n<ul><li><code>r_depthPrepassFast 1</code> — use lighter depth-only programs when the camera prepass needs no motion vectors.</li><li><code>r_worldSurfaceList 1</code> — submit visible BSP surfaces from a compact ordered list instead of scanning the whole array. Mode 2 checks membership against the reference.</li><li><code>r_modelOcclusion 1</code> — skip eligible opaque Ghoul2 surface draws hidden by the current frame's depth. Nearby bodies and uncertain bounds keep drawing; queries never wait for the GPU. Mode 2 keeps the queries without rejecting draws.</li><li><code>r_surfaceSpritesCompute 2</code> — GPU culling and per-plant detail for supported grass. Mode 1 keeps the original whole-surface detail; 0 uses direct submission. Needs modern OpenGL; blended and special stages retain direct draws. Distant bend/card detail can change in mode 2.</li><li><code>r_md3Instancing 1</code> — group compatible repeated rigid MD3 props into instance draws, keeping each prop's own lighting. Animated, translucent and other unsupported models retain individual draws. Needs modern OpenGL.</li><li><code>r_lightallSpecialize 1</code> — lazily use a simpler material program when that draw receives no local light. Baked light, sun, materials and emission are retained. Switch it live; a failed compile uses the original program.</li></ul>\n<p>Sun-cache mode 1, point-shadow traversal/layered submission and guarded skyportal culling are also enabled; see <a href=\"#topic-lighting\">Shadows</a> and <a href=\"#topic-fog\">Sky</a>. Forward+, both point-shadow caches, water tessellation and experimental sun-cache modes 2/3 remain opt-in.</p>\n<h4>Debug</h4>\n<ul><li><code>r_modelOcclusionDebug 1</code> — query coverage and confirmed skipped draws.</li><li><code>r_depthPrepassVerify 1</code> — compare the two prepass program families (slow).</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-optimization-defaults.md\" target=\"_blank\" rel=\"noopener\">optimization defaults</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-enabled-batching-defaults.md\" target=\"_blank\" rel=\"noopener\">enabled batching defaults</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-lightall-specialization.md\" target=\"_blank\" rel=\"noopener\">lightall specialization</a>.</p>"
   }
  ],
  "media": []
 },
 "under-the-hood/shader-compilation": {
  "group": "Under the hood · Loading and shaders",
  "title": "Shader compilation",
  "cvar": "r_shaderProgramCache",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Shader compilation",
    "html": "<p>Rend2 builds hundreds of shader programs for the video driver. Compiling them all at startup is slow, so this build compiles them on first use, in parallel helper processes, and saves the results on disk for the next start.</p>\n<ul><li><code>r_shaderProgramCache 0</code> <em>(restart)</em> — 1: save compiled programs in <code>glslcache/</code>; later starts and <code>vid_restart</code> skip compiling. Needs driver support; otherwise programs are just compiled.</li><li><code>r_shaderProgramCacheMaxMB 512</code> — cache size limit; least-recently-used programs go first.</li><li><code>r_shaderProgramLazy 0</code> <em>(restart)</em> — 1: compile a program when a map or effect first needs it instead of all at startup. The first appearance of a new effect can hitch briefly until it is cached.</li><li><code>r_shaderCompileProcesses 0</code> — helper processes for compiling: -1 automatic (half the CPU threads, at most 8), 0 compile inside the game.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>glslusage</code> — print which shader variants are used.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-shader-cache.md\" target=\"_blank\" rel=\"noopener\">rend2-shader-cache.md</a>.</p>"
   }
  ],
  "media": []
 },
 "under-the-hood/map-loading": {
  "group": "Under the hood · Loading and shaders",
  "title": "Map loading",
  "cvar": "r_loadPrefetch",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Map loading",
    "html": "<p>Textures are decoded ahead of time on worker threads, prepared material textures are cached on disk, and several slow load steps are skipped or deferred.</p>\n<ul><li><code>r_loadPrefetch 0</code> — 1: decode the textures a map will need on worker threads while it loads.</li><li><code>r_loadPrefetchMB 512</code> — memory for those textures.</li><li><code>r_loadThreads 0</code> — worker threads: -1 automatic, 0 none.</li><li><code>r_materialDDCObjects 0</code> — 1: cache prepared textures of characters, objects and other models on disk.</li><li><code>r_materialDDCWorld 0</code> — 1: also cache the map's own surface textures.</li><li><code>r_uploadPBO 0</code> — 1: upload textures through a staging buffer.</li><li><code>r_genNormalMapsLazy 0</code> — experimental: with <code>r_genNormalMaps 1</code>, generate normal maps only for surfaces that are actually lit by them.</li><li><code>fs_looseImageIndex 0</code> — Windows, 1: remember which loose image files (outside pk3s) don't exist, so they aren't searched for again.</li><li><code>com_touchMemoryOnLoad 1</code> — SP: 0 skips the step that walks through all game memory at the end of loading (1 is what the original game does).</li><li><code>ui_lazyMenuAssets 0</code> — 1: load menu art only when a menu needs it.</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_loadProfile 1</code> — print nested load timings from engine, renderer and game; nested times overlap, don't add them up.</li><li><code>r_imageChecksums 1</code>, <code>imagechecksums</code> — write a hash of every loaded texture to <code>imagechecksums/&lt;map&gt;.txt</code>, to compare loads.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-map-load.md\" target=\"_blank\" rel=\"noopener\">rend2-map-load.md</a>, <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-material-ddc.md\" target=\"_blank\" rel=\"noopener\">rend2-material-ddc.md</a>.</p>"
   }
  ],
  "media": []
 },
 "under-the-hood/modern-opengl": {
  "group": "Under the hood · OpenGL",
  "title": "Modern OpenGL",
  "cvar": "r_gl43",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Modern OpenGL",
    "html": "<p>On cards with OpenGL 4.3 some work moves to compute shaders: building light lists for <a href=\"#f/lighting/many-dynamic-lights-forward\">Forward+</a> and <a href=\"#f/fog/volumetric-fog\">volumetric fog</a>, and <a href=\"#f/water/wave-geometry\">water tessellation</a>. Features stay the same; older cards fall back automatically.</p>\n<ul><li><code>r_gl43 1</code> <em>(restart)</em> — use the OpenGL 4.3 paths where the card has them; 0 forces the legacy policy. Context/capability failures retain the existing fallback.</li><li><code>r_forwardPlusCompute 1</code> — build Forward+ light lists on the GPU; 0 on the CPU.</li><li><code>r_volumetricFogLightCompute 1</code> — build volumetric fog light lists on the GPU.</li><li><code>r_volumetricFogLightTile 8</code> — fog cells per side of a light tile (4, 8, 16).</li></ul>\n<h4>Debug</h4>\n<ul><li><code>r_forwardPlusVerify</code>, <code>r_vfogLightVerify</code> — compare GPU and CPU light lists.</li><li><code>r_vfogLightStats</code> — fog light-list sizes and cost.</li></ul>\n<p class=\"notes\">Design notes: <a href=\"https://github.com/keyten/Jedi-Knight-2026/blob/rend2-unified-wip/docs/rend2-opengl43.md\" target=\"_blank\" rel=\"noopener\">rend2-opengl43.md</a>.</p>"
   }
  ],
  "media": []
 },
 "force/telekinesis": {
  "group": "Force powers",
  "title": "Telekinesis",
  "cvar": "setForceTelekinesis 3",
  "sections": [
   {
    "title": "Telekinesis",
    "html": "<p>Grabs an NPC or an object and lets you move it in space, like Grip in The Force Unleashed. Unlike Force Grip it does no damage to the NPC.</p>\n<ul><li>If you release the NPC or object while moving it, it is thrown in that direction.</li><li>Works together with Push and Pull.</li><li>Physical objects added with <code>add_object</code> can be moved as well.</li><li>You can't move while holding something: the movement keys move the held target.</li></ul>\n<h4>Command</h4>\n<ul><li><code>setForceTelekinesis 3</code></li></ul>"
   }
  ],
  "media": []
 },
 "force/soar": {
  "group": "Force powers",
  "title": "Soar",
  "cvar": "setForceSoar 3",
  "sections": [
   {
    "title": "Soar",
    "html": "<p>Gives more aerial movement, but needs some practice.</p>\n<ul><li>You can stick to a wall, not only push off it.</li><li>Wall runs and wall flips can be started when you touch a wall in mid-air.</li><li>A second jump becomes available after touching a wall (wall runs and wall flips).</li><li>You can hang in the air for a few attacks before landing.</li></ul>\n<h4>Command</h4>\n<ul><li><code>setForceSoar 3</code></li></ul>"
   }
  ],
  "media": []
 },
 "force/deflect": {
  "group": "Force powers",
  "title": "Deflect",
  "cvar": "setforcedeflect 3",
  "sections": [
   {
    "title": "Deflect",
    "html": "<p>Protects you from blaster fire without a saber, in the way Kylo Ren stops a bolt in Episode IX.</p>\n<ul><li>Level 1: freezes a blaster bolt; it disappears afterwards.</li><li>Level 2: you can also move while holding it.</li><li>Level 3: sends the bolt back at the enemy.</li></ul>\n<h4>Command</h4>\n<ul><li><code>setforcedeflect 3</code></li></ul>"
   }
  ],
  "media": []
 },
 "force/chain-lightning": {
  "group": "Force powers",
  "title": "Chain Lightning",
  "cvar": "setForceChainLightning 3",
  "sections": [
   {
    "title": "Chain Lightning",
    "html": "<p>Lightning that holds one NPC for two seconds and passes to the next one after one second. It is also triggered by Force Grip 4 + Lightning, but can be used as a separate power.</p>\n<ul><li>Level 1: up to 2 NPCs.</li><li>Level 2: up to 5 NPCs.</li><li>Level 3: no limit.</li></ul>\n<h4>Commands</h4>\n<ul><li><code>setForceChainLightning 3</code></li><li><code>bind J +force_chain_lightning</code></li></ul>"
   }
  ],
  "media": []
 },
 "foliage/adaptive-fern-tessellation": {
  "group": "Vegetation · Plants",
  "title": "Adaptive fern tessellation",
  "cvar": "r_foliageSubdivision",
  "rend2": "",
  "mod": false,
  "sections": [
   {
    "title": "Adaptive fern tessellation",
    "html": "<p>Rend2 subdivides curved edges on the stock Yavin fern family when it loads the map or a static MD3. The new vertices smooth the frond bends while preserving the UV layout. Individual leaflets still use the original alpha mask.</p>\n<p>Set <code>r_foliageSubdivision</code> to <code>0</code> (default) for the original mesh or <code>1</code>–<code>3</code> for up to that many adaptive passes. The setting is saved and takes effect after <code>vid_restart</code>. Start with <code>2</code>. On <code>yavin1b</code>, two passes increased the meshes from 98 to 1,472 triangles and from 84 to 801 triangles. Frame-time impact has yet to be measured.</p>"
   }
  ],
  "media": [
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/adaptive-fern-tessellation-before.png",
    "caption": "Before: original fern mesh (yavin1b)"
   },
   {
    "type": "image",
    "src": "assets/media/gallery/foliage/adaptive-fern-tessellation-after.png",
    "caption": "After: two adaptive passes (yavin1b)"
   }
  ]
 }
};
