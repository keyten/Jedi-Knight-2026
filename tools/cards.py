"""Card text and media for the site.

The graphics cards follow docs/rendering-features/<page>.md: one card per `##`
section, and the modal shows that section as written in the docs. Here each
card only gets its one-line summary and the cvar shown on the card (None for
features without a switch). Sections not listed here are not shown; build.py
reports them so new docs don't go unnoticed.

`MEDIA` holds screenshots and videos per card id (`<page>/<section anchor>`):

    MEDIA = {
    'water/river-foam-and-waves-at-rocky-banks': [
        {'type': 'image', 'src': 'assets/media/gallery/water/river-foam-waterfall.webp', 'caption': 'The southern waterfall on yavin1b. Foam spreads from the plunge pool.'},
        {'type': 'image', 'src': 'assets/media/gallery/water/river-foam-downstream.webp', 'caption': 'Farther down yavin1b. Foam follows the current between rocks.'},
        {'type': 'image', 'src': 'assets/media/gallery/water/river-wave-reflection-comparison.webp', 'caption': 'The same test wave with the rock mask disabled (left) and enabled (right). Red shows crests and blue shows troughs.'},
    ],

        "post-processing/tone-mapping": [
            {"type": "image", "src": "assets/media/tonemap/aces.jpg", "caption": "ACES"},
            {"type": "video", "src": "assets/media/tonemap/compare.mp4"},
            {"type": "youtube", "id": "VIDEO_ID"},
            {"type": "slot", "kind": "video", "caption": "Walking comparison (coming)"},
        ],
    }

Cards with no media show empty slots in the modal; a "slot" entry reserves one
empty slot (kind "image" or "video") next to real media.
"""

# Sections for players: (id, title, intro, [(subgroup, page, [(doc section, summary, cvar)])]).
# A card is the `##` section of docs/rendering-features/<page>.md; its id is
# "<page>/<anchor>". Sections and subgroups only decide where it is shown.
SECTIONS = [
    ("lighting", "Lighting, shadows and reflections",
     "Soft shading in corners, bounced light, lights with a real shape, realtime shadows and reflections. How characters themselves are lit is under <a href=\"#topic-characters\">Characters</a>.", [
        ("Shading and bounced light", "lighting", [
            ("Ambient occlusion (GTAO)", "Soft darkening in corners, joints and under objects, more accurate than the original SSAO.", "r_aoMode"),
            ("Bounced light (SSGI)", "Sabers, explosions and glowing surfaces light nearby surfaces with a weaker colored bounce.", "r_ssgi"),
        ]),
        ("Light sources", "lighting", [
            ("Many dynamic lights (Forward+)", "Up to 256 dynamic lights instead of 32, each pixel checking only the lights that reach it.", "r_forwardPlus"),
            ("Lamp-shaped lights (LTC)", "Rectangle and line lights; stock lamps are detected and give long highlights.", "r_ltcAreaLights"),
            ("Saber light along the blade", "Saber light comes from the whole blade instead of one point.", "r_ltcSaberAreaLights"),
            ("Glowing surfaces", "Stock lamps, screens and lava become light sources for bloom and bounced light.", "r_autoEmissive"),
            ("Material lights on characters and moving objects", "Glowing materials and lamps light moving models, with shadows from the nearest ones.", "r_emitterLightProbes"),
            ("Spot lights (mod authors)", "Cone lights from effects, with shadows and beams in fog.", "r_spotLights"),
            ("Projected patterns (mod authors)", "A spot light projects an image, such as a grate or colored glass, onto walls and fog.", "r_spotLightCookies"),
            ("Physical light units", "Light and emission in physical units, so authored lights and materials match.", "r_pbrPhysical"),
        ]),
        ("Shadows", "shadows", [
            ("Sun shadows", "Realtime sun shadows, sharp at contact and softer with distance, without crawling as the camera moves.", "r_forceSun"),
            ("Character sun shadows", "Characters and models get their own sharp shadow layer, combined with softer scenery shadows.", "r_sunShadowModelLayer"),
            ("Contact shadows", "Small sun shadows under feet and behind small props, where shadow maps are too coarse.", "r_contactShadows"),
            ("Dynamic light shadows", "Sabers, explosions and other dynamic lights cast realtime shadows.", "r_dlightMode"),
            ("Ray traced shadows", "Triangle-traced sun and dynamic-light shadows, with soft edges and shadow-map fallback coverage.", "r_sunShadowMode 2"),
        ]),
        ("Reflections", "reflections", [
            ("Screen-space reflections (SSR)", "Reflections of what is on screen, combined with cubemaps for the rest.", "r_ssr"),
            ("Rough reflections", "Reflections on rough floors stretch into streaks at shallow angles.", "r_ssrStochastic"),
            ("Fog in reflections", "Reflected objects are as hazy as when you look at them directly.", "r_ssrReflectedFog"),
        ]),
    ]),
    ("materials", "Materials and surfaces",
     "How surfaces reflect light, metal vs cloth vs plastic, and depth in flat textures.", [
        ("Materials", "materials", [
            ("Automatic materials from stock textures (Auto PBR)", "Guesses metal, leather, cloth, skin and other materials from stock texture names.", "r_autoPBR"),
            ("Shiny stock models (troopers, droids, weapons)", "Moves the old shiny effect of about 130 stock shaders to per-pixel lighting.", "r_autoPBRConvert"),
            ("Roughness variation", "Glossiness that varies across a texture instead of one value per surface.", "r_autoPBRRoughness"),
            ("Matte surfaces", "How rough matte surfaces such as cloth, plaster and stone catch light.", "r_diffuseBRDF"),
            ("Snow in low sun", "Soft directional scattering on snowy slopes when the sun is low.", "r_snowMaterial"),
            ("Stable highlights", "Less sparkle and crawling of highlights on fine normal-map detail.", "r_specularAA"),
        ]),
        ("Surface detail and relief", "materials", [
            ("Rounded map edges", "Small sharp map corners catch rounded highlights, without changing the geometry.", "r_bevelNormals"),
            ("Fine material detail", "Close surfaces gain pits, brushing, grain or weave chosen for their material.", "r_detailTextureSynthesis"),
            ("Stone joints and relief", "Recesses painted stone joints and adds shallow cracks, with optional close-range displacement.", "r_voronoiFracturing"),
            ("Relief detail (POM)", "Cracks, joints and grooves look recessed and shift correctly as you move.", "r_parallaxMapping"),
            ("Screen-space relief (SSDM)", "Height-mapped stone gains real depth and an uneven outer silhouette, with original texture detail.", "r_reliefMapping"),
            ("Glass optics", "Local room reflections, micro roughness and subtle defects for close-up glass.", "r_glassSurface"),
            ("Adaptive per-pixel displacement", "Smooth relief uses a short solve, with silhouette tracing at edges and difficult angles.", "r_reliefMapping 3"),
            ("Shadows inside relief", "Raised parts of a relief texture cast shadows into its grooves.", "r_pomSelfShadow"),
            ("Relief silhouettes", "Relief that changes the outline of a surface, not only its inside.", "r_pomSilhouette"),
        ]),
    ]),
    ("characters", "Characters",
     "How characters and NPCs are lit, their skin and hair, and how their bodies move.", [
        ("Look", "characters", [
            ("Light across the body", "Characters are lit at several points of the body or per pixel instead of one point.", "r_entityLightGrid"),
            ("Multiple lights on characters", "See a blue blade, warm panels and sunlight pick out different parts of the same suit of armor.", "r_characterLighting"),
            ("Armor detail in bright flashes", "Keep panel lines and seams visible during a close blaster shot or explosion.", "r_characterPointLimit"),
            ("Sun on characters", "Characters are lit from the real sun direction, matching their shadow on the ground.", "r_entitySunLight"),
            ("Ambient light from the surroundings", "Ambient light on characters differs by side, taken from nearby reflections.", "r_diffuseIBL"),
            ("Skin (subsurface scattering)", "Light scatters under the skin, softening faces and hands.", "r_skinSSS"),
            ("Hair and eyes", "Strand-shaped highlights on hair and a wet shine on eyes.", "r_materialModels"),
            ("Smoother cinematic characters", "Smooths nearby character outlines in scripted scenes; gameplay has a separate switch.", "r_phongTessellation"),
        ]),
        ("Movement", "characters", [
            ("Feet on the ground (foot IK)", "Feet stand on stairs and slopes: the hips drop, the knees bend and the feet tilt along the ground.", "r_footIK"),
            ("Joint volume (dual quaternion skinning)", "Bent knees, hips and twisted forearms keep their volume instead of pinching thin.", "r_g2DualQuat"),
            ("Softer ragdolls", "Ragdoll joints slow down near their limits instead of stopping dead.", "r_ragSoftLimits"),
            ("Softer animation (SP)", "Limbs ease in and rebound slightly at the end of their movement.", "r_animSoftLimits"),
        ]),
    ]),
    ("effects", "Effects and destruction",
     "Smoke, fire, sparks and explosions from game effects, and objects that break apart.", [
        ("Smoke", "effects", [
            ("Soft smoke contact", "Smoke fades into walls, floors and the near camera, with rounded billboard thickness.", "r_softParticles"),
            ("Smoke and glass ordering", "Smoke and glass are drawn in the right depth order instead of popping in front of each other.", "r_transparencySort"),
            ("Volumetric smoke", "Smoke from effects becomes real volume in the fog, lit and shadowed by it.", "r_volumetricParticles"),
            ("Smoke shadows from spotlights", "A smoke cloud softens the spotlight on the floor and walls behind it.", "r_smokeShadows"),
            ("Smoke shadows from the sun", "Sunlight through smoke casts a soft shadow on the scene.", "r_smokeSunShadows"),
            ("Animated explosion smoke and steam", "Curling smoke and steam scatter and dim light through real volume.", "r_fxFlipbook"),
            ('Dense volumetric steam', 'Dense scenes can keep all of their steam volumes past the old upload cap.', 'r_volumetricParticlesStorage'),
            ("Lit smoke sprites", "Ordinary smoke sprites take the light of the place they are in.", "r_particleLighting"),
        ]),
        ("Fire, sparks and explosions", "effects", [
            ("Light from sparks and fire", "Sparks, bolts, fire and flashes light the walls and floor around them.", "r_fxLights"),
            ("Heat haze", "Hot air above fire and explosions bends what is behind it; shock waves ripple the scene.", "r_fxDistortion"),
            ("Extra sparks and embers", "Impacts and explosions throw bouncing sparks and drifting embers.", "r_fxGpuParticles"),
            ("Fuller impacts and explosions", "Stock impacts and explosions get the sparks, dust, light and scorch marks they lack.", "r_fxLayering"),
            ("Motion-blurred sparks", "Fast sparks and debris stretch along their path of motion.", "r_fxMotionBlur"),
        ]),
        ('Stock FX upgrade', "effects", [
            ('Fire reacts to Force Push and Pull', 'The Force bends flames, scatters embers and can briefly snuff out a brazier.', 'fx_fireForce'),
            ('Stock fire, exhaust and explosions', 'Animated torch flames, exhaust puffs and layered explosions for the stock effects.', ''),
            ('Stock arcs, sparks, water and dust', 'Forked arcs, blue sparks, surface foam and animated dust.', ''),
            ('Material impacts and weapon effects', 'Material-specific impacts, cleaner saber trails and a Disruptor beam halo.', 'fx_stockMaterialImpacts'),
        ]),
        ('Authoring and rendering', "effects", [
            ('Authored particle motion and materials', 'Authored flow, lifetime curves, sprite animation and directional lighting.', 'fx_modernMotion'),
            ('Particle ribbon batching', 'Each compatible particle ribbon becomes one indexed draw.', 'r_fxTrailBatching'),
        ]),
        ("Destruction", "effects", [
            ("Breaking objects (fracture)", "Crates, rocks, barrels and glass break into pieces of their own shape that fall and settle.", "r_fracture"),
        ]),
    ]),
    ("fog", "Fog, sky and atmosphere",
     "Fog that fills the air with light, haze over long distances, a computed sky and 3D clouds. Most of it needs volumetric fog (<code>r_volumetricFog 2</code>).", [
        ("Fog and haze", "fog", [
            ("Volumetric fog", "Fog lit by the sun, lamps and sabers, with light beams and shadows in it.", "r_volumetricFog"),
            ("Ground haze", "Low mist near the ground that thins with height, on any map.", "r_volumetricFogHeight"),
            ("Uneven fog", "Breaks uniform fog into drifting patches and wisps.", "r_volumetricFogNoise"),
        ]),
        ("Light in fog", "fog", [
            ("Lamps lighting the fog", "Glowing ceiling panels and light strips illuminate the haze beneath them.", "r_volumetricAreaLights"),
            ("Material and moving lights in fog", "Animated signs, curved strips and glowing models illuminate the fog.", "r_volumetricModelLights"),
        ]),
        ("Dense fog and smoke", "fog", [
            ("Shadows inside thick fog", "Dense fog and smoke shade themselves: bright toward the light, dark behind.", "r_volumetricSelfShadow"),
            ("Light bouncing inside fog", "Steam and clouds stay bright inside, as light bounces within them.", "r_volumetricMultiScatter"),
            ("Colored fog absorption", "Fog absorbs colors unevenly, so it can tint what is behind it.", "r_volumetricFogRGBExtinction"),
            ("Glowing gas", "Fog and smoke that glow by themselves.", "r_volumetricEmission"),
        ]),
        ("Fog volumes", "fog", [
            ("Local fog volumes (mod authors)", "Pockets of steam, smoke or dusty air placed on a map without recompiling it.", None),
            ("Different kinds of fog (mod authors)", "Steam, dust and smoke each scatter light in their own way.", None),
        ]),
        ("Sky", "sky", [
            ("Diffuse skylight preview", "Check diffuse light from the visible sky one frame at a time on prepared unbaked maps.", "r_skyDiffuse"),
            ("Atmosphere", "Distant scenery fades into bluish air, and the sky can be computed from the sun.", "r_atmosphere"),
            ("Volumetric clouds", "3D clouds above the map, lit by the sun and drifting with the wind.", "r_clouds"),
        ]),
    ]),
    ("weather", "Weather",
     "Better-looking rain, surfaces that get wet, puddles, splashes and drops on the camera. Everything here only shows while it rains; try it anywhere with <code>r_we rain</code>.", [
        ("Rain", "weather", [
            ("Rain streaks", "Wind-shaped rain, with wide comparisons of wet surfaces, splashes and distance haze on Vjun and t1_rail.", "r_rainStreaks"),
            ("Rain haze", "Heavy rain hides the distance; lamps glow through it.", "r_rainVolume"),
            ("Distant rain", "Far rain hands over from single drops to haze.", "r_rainLOD"),
            ("Rain splashes", "Small splashes where drops hit the ground, roofs and puddles.", "r_rainSplashes"),
            ("Water on the camera lens", "Drops, trails and a wet film on the screen in rain or after leaving water.", "r_rainLens"),
            ("Acid rain", "One consistent tint for acid rain across streaks, haze, puddles and lens water.", "r_acidRainVisuals"),
        ]),
        ("Wet world", "weather", [
            ('Continuous rain wetness', 'Exposed floors and character armor pick up a continuous water film in rain.', 'r_weatherWetnessFilm'),
            ("Wet surfaces", "Rain-exposed surfaces darken and turn glossy, each material in its own way.", "r_weatherWetness"),
            ("Wet after the rain", "Surfaces get wet gradually and dry slowly after the rain stops.", "r_weatherWetnessPersistence"),
            ("Puddles", "Puddles form on flat exposed ground, without map changes.", "r_weatherPuddles"),
            ("Rain rings in puddles", "Raindrops make spreading rings in puddles.", "r_weatherPuddleRipples"),
            ("Water running down walls", "Thin streams run down exposed slopes and walls.", "r_weatherRunoff"),
            ("Weather on specific materials (mod authors)", "Per-shader control over wetness, puddles and runoff.", None),
        ]),
    ]),
    ("water", "Water",
     "Pools, rivers and waterfalls that reflect, move and react to you, and what you see underwater. Almost everything here needs modern water (<code>r_waterSurface 1</code>).", [
        ("Surface", "water", [
            ("Modern water", "Water with reflections, refraction and depth-dependent color instead of a scrolling texture.", "r_waterSurface"),
            ("Waves", "Coherent waves across the water that respond to wind.", "r_waterWaves"),
            ("Wave geometry", "Waves move the actual surface, against shores, objects and the camera.", "r_waterGeometry"),
            ("Flowing water", "Rivers and streams move along their channel, carrying ripples and foam.", "r_waterFlow"),
            ("Foam", "Foam along shores, around objects, behind wakes and under waterfalls.", "r_waterFoamField"),
            ("Shorelines", "The water edge moves up and down the shore and wets it.", "r_waterShoreline"),
        ]),
        ("Interaction", "water", [
            ("Ripples from movement and impacts", "Shots, objects and characters send ripples that spread and reflect from edges.", "r_waterInteraction"),
            ("Splashes, wakes and rain on water", "Spray when entering or leaving water, splashes from shots, wakes and rain dimples.", "r_waterSplashes"),
        ]),
        ("Underwater", "water", [
            ("Underwater fog", "Water, slime and lava as real fog: haze by distance, red light lost first, light patterns on the bottom.", "r_volumetricWater"),
            ("Looking up from underwater", "Snell's window overhead and a mirror-like surface at flatter angles.", "r_waterSnell"),
            ("Underwater light patterns (caustics)", "Rippling light lines on the bottom, from the same waves as the surface.", "r_waterCausticsMode"),
            ("Underwater specks and bubbles", "Drifting specks and small bubbles that make clear and murky water feel different.", "r_waterParticles"),
        ]),
        ("Waterfalls", "water", [
            ("Waterfalls and rapids", "Falling water with streaks, white aeration, mist and a churning pool.", "r_waterfall"),
            ('River foam and waves at rocky banks', 'Waterfall foam drifts downstream as waves rebound from rocks.', 'r_waterSolidBanks'),
        ]),
    ]),
    ("vegetation", "Vegetation",
     "Grass and plants that look fuller, sway in a shared breeze, bend when you walk through them, and react to the Force and to sabers.", [
        ("Grass", "foliage", [
            ("Fuller grass", "Grass as fixed crossed cards that don't swivel with the camera.", "r_grassCardMode"),
            ("Wind through grass", "A shared breeze moves grass in gusts instead of every tuft circling in step.", "r_foliageWind"),
        ]),
        ("Plants", "foliage", [
            ("Adaptive fern tessellation", "Smoother frond bends on the stock Yavin ferns.", "r_foliageSubdivision"),
            ("Sunlight through thin leaves", "Two-sided sun and ambient light through grass, ferns and tree leaves, with optional filtered sunlight inside the crown.", "r_foliageTransmission"),
            ("Light through leaves and grass", "Tinted light through grass, fern fronds and tree leaves; bark stays unchanged.", "r_foliageSSS"),
            ("Leaf flutter", "Leaves and vines tremble while trunks and branches stay still.", "r_leafFlutter"),
            ("Ferns and fronds", "Ferns bend frond by frond in the wind and swing back after being pushed.", "r_plantWind"),
        ]),
        ("Interaction", "foliage", [
            ("Walking through vegetation", "Grass and ferns bend where characters touch them and spring back.", "r_foliageInteraction"),
            ("Force push and pull", "Push and pull send a wave through plants, grass and leaves.", "r_foliageForceWaves"),
            ("Cutting plants with a saber", "Saber attacks cut fern fronds and plant cards.", "r_foliageSaberCut"),
        ]),
    ]),
    ("image", "Image and camera",
     "How the finished frame is turned into the picture on your screen: brightness, contrast, glow, color, blur and edge smoothing.", [
        ("Image and camera", "post-processing", [
            ("Tone mapping", "How the bright HDR image is fitted to the screen: original filmic, ACES or AgX-like.", "r_toneMapMode"),
            ("Brightness and exposure", "Automatic adaptation to dark and bright scenes, or a physical camera with ISO, aperture and shutter.", "r_autoExposure"),
            ("Gameplay auto exposure", "Lift dark passages gradually and recover bright outdoor detail faster.", "r_gameplayAutoExposure"),
            ("Bloom", "A halo around sabers, lamps and glowing panels that grows with their real brightness.", "r_bloom"),
            ("Color grading", "A color filter for the whole image from a <code>.cube</code> LUT, per map or chosen by the player.", "r_colorGrading"),
            ("Motion blur", "Short streaks behind fast camera turns and moving characters; the HUD stays sharp.", "r_motionBlur"),
            ("Anti-aliasing (SMAA)", "Smooths jagged geometry edges.", "r_smaa"),
            ("Distortion color fringes", "Force push and refractive effects split colors slightly at their edges.", "r_refractionChromaticAberration"),
            ("Linear lighting (experimental)", "Textures and light are mixed in real light amounts instead of screen color values.", "r_linearLighting"),
        ]),
    ]),
    ("hood", "Under the hood",
     "Changes you don't see in the picture: what the renderer recognizes, what it skips drawing, how fast it loads, and which OpenGL paths it uses.", [
        ("Recognition systems", "under-the-hood", [
            ("Material classification", "Identifies surface types that material detail and stone relief build on; alone it changes nothing.", "r_materialClassification"),
            ("Recognizing stock plants", "Finds leaves, fronds and stems in stock plant models for the vegetation features.", "r_autoFoliage"),
        ]),
        ("Culling", "under-the-hood", [
            ("Distant offscreen bodies", "Skips distant offscreen NPC bodies and shadows, keeping nearby and cinematic bodies.", "r_characterCull"),
            ("Sky portal speed-up", "Sky portal scenes are shaded only where the sky is actually visible.", "r_skyPortalCull"),
            ("Rain culling", "Rain chunks outside the view are skipped.", "r_weatherCull"),
            ("Rendering fast paths", "Faster submission and shading paths for map surfaces, models, grass and repeated props.", "r_worldSurfaceList"),
        ]),
        ("Loading and shaders", "under-the-hood", [
            ("Shader compilation", "Shader programs are cached on disk and built only when a level needs them.", "r_shaderProgramCache"),
            ("Map loading", "Textures are decoded ahead on worker threads, and slow load steps are cached or deferred.", "r_loadPrefetch"),
        ]),
        ("OpenGL", "under-the-hood", [
            ("Modern OpenGL", "On OpenGL 4.3, light lists and water tessellation move to compute shaders; older cards fall back.", "r_gl43"),
        ]),
    ]),
]

# Original Rend2 features (a "Rend2" badge): card id -> what this build adds.
REND2 = {
    "post-processing/brightness-and-exposure": "Rend2's automatic exposure; this build adds the physical camera.",
    "shadows/sun-shadows": "Rend2's sun shadows; this build adds the stable soft mode and r_forceSun on stock maps.",
    "shadows/dynamic-light-shadows": "Rend2's point-light shadows; this build adds caches and faster submission.",
    "materials/relief-detail-pom": "Rend2's parallax mapping; this build adds adaptive steps, fade, self-shadows and silhouettes.",
}

# Cards that only do something with authored content (a "For mod authors" badge).
MOD = {
    "lighting/spot-lights-mod-authors", "lighting/projected-patterns-mod-authors", "lighting/physical-light-units",
    "fog/local-fog-volumes-mod-authors", "fog/different-kinds-of-fog-mod-authors",
    "weather/weather-on-specific-materials-mod-authors",
}

# Doc sections deliberately left off the site.
SKIP = {"under-the-hood": ["Testing and internal flags"], "effects": ["Effects before and after"]}

MEDIA = {
    'post-processing/gameplay-auto-exposure': [
        {'type': 'image', 'src': 'assets/media/gallery/post-processing/gameplay-auto-exposure-carriage-before.jpg',
         'caption': 'Before: Original auto exposure in the train carriage (t1_rail 100)'},
        {'type': 'image', 'src': 'assets/media/gallery/post-processing/gameplay-auto-exposure-carriage-after.jpg',
         'caption': 'After: Gameplay auto exposure in the carriage. See the door at the far end.'},
        {'type': 'image', 'src': 'assets/media/gallery/post-processing/gameplay-auto-exposure-roof-before.jpg',
         'caption': 'Before: Extended legacy debug range on the train roof (t1_rail 017)'},
        {'type': 'image', 'src': 'assets/media/gallery/post-processing/gameplay-auto-exposure-roof-after.jpg',
         'caption': 'After: Gameplay auto exposure retains the sky tones on the roof.'},
        {'type': 'image', 'src': 'assets/media/gallery/post-processing/gameplay-auto-exposure-rift-before.jpg',
         'caption': 'Before: Original auto exposure on the rift stairs (t3_rift 149)'},
        {'type': 'image', 'src': 'assets/media/gallery/post-processing/gameplay-auto-exposure-rift-after.jpg',
         'caption': 'After: Gameplay auto exposure gives the stair edges more definition.'},
    ],
    "effects/smoke-shadows-from-spotlights": [
        {"type": "image", "src": "assets/media/gallery/effects/smoke-shadows-from-spotlights-before.png", "caption": "The fixed spotlight lights the wall and floor."},
        {"type": "image", "src": "assets/media/gallery/effects/smoke-shadows-from-spotlights-after.png", "caption": "Smoke outside the frame casts a soft spotlight shadow on both surfaces."},
    ],
    "effects/smoke-shadows-from-the-sun": [
        {"type": "image", "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-thermal-before.jpg", "caption": "Frozen thermal detonator smoke on the stock t3_hevil terrace, with smoke volume submission disabled."},
        {"type": "image", "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-thermal-after.jpg", "caption": "The same cloud casts a soft shadow on the stone tiles."},
        {"type": "image", "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-before.png", "caption": "The realtime sun lights the wall and floor."},
        {"type": "image", "src": "assets/media/gallery/effects/smoke-shadows-from-the-sun-after.png", "caption": "The same sunlight is dimmed by smoke outside the frame."},
    ],
    "effects/animated-explosion-smoke-and-steam": [
        {"type": "image", "src": "assets/media/gallery/effects/stock-rocket-smoke-before.jpg", "caption": "Before: Rocket smoke after the blast (Hoth3). Original effects."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-rocket-smoke-after.jpg", "caption": "After: Rocket smoke after the blast (Hoth3). Animated smoke and steam PK3."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-thermal-smoke-before.jpg", "caption": "Before: Thermal detonator smoke after the blast (Hoth3). Original effects."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-thermal-smoke-after.jpg", "caption": "After: Thermal detonator smoke after the blast (Hoth3). Animated smoke and steam PK3."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-pressurized-steam-before.jpg", "caption": "Before: Running pressurized steam emitter (Hoth3). Original effects."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-pressurized-steam-after.jpg", "caption": "After: Running pressurized steam emitter (Hoth3). Animated smoke and steam PK3."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-rocket-light-shaft-before.jpg", "caption": "Before: Rocket smoke (Hoth3). Lit sprites. Fixed test spotlight and background fog, media self-shadowing enabled."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-rocket-light-shaft-after.jpg", "caption": "After: Rocket smoke (Hoth3). Density and scattering from the same animated puffs. Fixed test spotlight and background fog, media self-shadowing enabled."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-thermal-light-shaft-before.jpg", "caption": "Before: Thermal detonator smoke (Hoth3). Lit sprites. Fixed test spotlight and background fog, media self-shadowing enabled."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-thermal-light-shaft-after.jpg", "caption": "After: Thermal detonator smoke (Hoth3). Density and scattering from the same animated puffs. Fixed test spotlight and background fog, media self-shadowing enabled."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-steam-light-shaft-before.jpg", "caption": "Before: Steam (Hoth3). Lit sprites. Fixed test spotlight and background fog, media self-shadowing enabled."},
        {"type": "image", "src": "assets/media/gallery/effects/stock-steam-light-shaft-after.jpg", "caption": "After: Steam (Hoth3). Density and scattering from the same animated puffs. Fixed test spotlight and background fog, media self-shadowing enabled."},
    ],
    'foliage/adaptive-fern-tessellation': [{'type': 'image', 'src': 'assets/media/gallery/foliage/adaptive-fern-tessellation-before.png', 'caption': 'Before: original fern mesh (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/adaptive-fern-tessellation-after.png', 'caption': 'After: two adaptive passes (yavin1b)'}],
    'foliage/sunlight-through-thin-leaves': [{'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-lighting-v3-grass-before.jpg', 'caption': 'Before: grass, leaf lighting off (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-lighting-v3-grass-after.jpg', 'caption': 'After: grass, two-sided leaf lighting with ambient and filtered sun (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-lighting-v3-ferns-before.jpg', 'caption': 'Before: ferns, leaf lighting off (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-lighting-v3-ferns-after.jpg', 'caption': 'After: ferns, two-sided leaf lighting with ambient and filtered sun (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-lighting-v3-trees-before.jpg', 'caption': 'Before: trees, leaf lighting off (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-lighting-v3-trees-after.jpg', 'caption': 'After: trees, two-sided leaf lighting with ambient and filtered sun (yavin1b)'}],
    'foliage/light-through-leaves-and-grass': [{'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-sss-sun-grass-before.jpg', 'caption': 'Before: Grass, sun on, SSS off (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-sss-sun-grass-after.jpg', 'caption': 'After: Grass, sun on, SSS on (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-sss-sun-ferns-before.jpg', 'caption': 'Before: Fern leaves, sun on, SSS off (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-sss-sun-ferns-after.jpg', 'caption': 'After: Fern leaves, sun on, SSS on (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-sss-sun-trees-before.jpg', 'caption': 'Before: Tree leaves, sun on, SSS off (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/foliage-sss-sun-trees-after.jpg', 'caption': 'After: Tree leaves, sun on, SSS on (yavin1b)'}],
    "lighting/material-lights-on-characters-and-moving-objects": [
        {"type": "image", "src": "assets/media/gallery/lighting/material-probes-character-before.jpg", "caption": "Before: original model lighting. Existing controlled t1_danger capture, fixed first-person camera, one stationary stormtrooper; fog, SSGI, IBL, sun and LTC surface lights disabled."},
        {"type": "image", "src": "assets/media/gallery/lighting/material-probes-character-after.jpg", "caption": "After: shader light through L1 SH receiver probes with geometry visibility. Same frozen scene; one source/shadow slot, model gain 4, r_emitterLightProbesCompare 2 to 0. Showcase settings, not defaults; before/repeat is pixel exact."},
        {"type": "image", "src": "assets/media/gallery/lighting/material-probes-character-no-shadow.jpg", "caption": "Diagnostic: the same additional SH light with geometry visibility disabled using r_emitterShadowsCompare 2. Reused validation image; no new capture for this publication."},
    ],
    'materials/relief-detail-pom': [{'type': 'image', 'src': 'assets/media/gallery/materials/relief-detail-pom-before.jpg', 'caption': 'Before: Normal mapping without POM (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/relief-detail-pom-after.jpg', 'caption': 'After: POM shifts the height-mapped tile surface (t3_hevil) Uses color and normal-height textures from assets8_pbr1. Silhouette and relief self-shadows bypassed; only POM changes.'}],
    'materials/matte-surfaces': [{'type': 'image', 'src': 'assets/media/gallery/materials/matte-surfaces-before.jpg', 'caption': 'Before: Lambert diffuse response (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/matte-surfaces-after.jpg', 'caption': 'After: Burley diffuse response at grazing angles (t3_hevil) Three stationary test point lights near the floor; sun disabled, exposure -1. assets8_pbr1 textures. Subtle response difference on the angled wall.'}],
    'effects/heat-haze': [{'type': 'image', 'src': 'assets/media/gallery/effects/heat-haze-before.jpg', 'caption': 'Before: Fire sprite without heat distortion (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/heat-haze-after.jpg', 'caption': 'After: Heat distortion bends the sprite and background (t2_rogue) Controlled stationary authored sprite using the stock fire2 shader. Distortion strength 4 for visibility; all additional FX layers, GPU particles and extracted lights bypassed. Camera and effect are frozen for the comparison.'}],
    'effects/extra-sparks-and-embers': [{'type': 'image', 'src': 'assets/media/gallery/effects/extra-sparks-and-embers-before.jpg', 'caption': 'Before: Stock thermal explosion only (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/extra-sparks-and-embers-after.jpg', 'caption': 'After: Secondary GPU sparks and embers (t2_rogue) Stock thermal/explosion effect spawned at distance 130. Secondary-particle density 4; additional FX layers, distortion and extracted sprite lights bypassed. Frozen at 35 frames after the event.'}],
    'effects/fuller-impacts-and-explosions': [{'type': 'image', 'src': 'assets/media/gallery/effects/fuller-impacts-and-explosions-before.jpg', 'caption': 'Before: Stock thermal explosion (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/fuller-impacts-and-explosions-after.jpg', 'caption': 'After: Missing effect layers added (t2_rogue) Two replays of stock thermal/explosion at distance 130, captured 10 frames after each trigger. Additional GPU detail and standalone distortion bypassed; the layering supplies its own missing layers. Effect randomness and timing can differ between the replays.'}],
    'effects/breaking-objects-fracture': [{'type': 'image', 'src': 'assets/media/gallery/effects/breaking-objects-fracture-stone.gif', 'caption': 'Stone: a desert rock breaks into 29 chunks, finer near the hit (ffa3)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/breaking-objects-fracture-wood.gif', 'caption': 'Wood: an Imperial crate splits into long splinters (ffa3)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/breaking-objects-fracture-metal.gif', 'caption': 'Metal: Imperial barrels tear into a few dented pieces (ffa3)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/breaking-objects-fracture-glass.gif', 'caption': 'Glass: a frosted pane cracks out from the hit into 46 shards (ffa3)'}],
    'effects/motion-blurred-sparks': [{'type': 'image', 'src': 'assets/media/gallery/effects/motion-blurred-sparks-before.jpg', 'caption': 'Before: Particle motion blur bypassed (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/motion-blurred-sparks-after.jpg', 'caption': 'After: Particle motion blur enabled (t2_rogue) Adjacent-frame stills; the animation compares both modes within each frame. Particle shutter 1, max 96 pixels, fixedtime 16, GPU density 4.'}, {'type': 'image', 'src': 'assets/media/gallery/effects/motion-blurred-sparks-comparison.gif', 'caption': 'Animated comparison: before left, after right (t2_rogue)'}],
    'post-processing/linear-lighting-experimental': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/linear-lighting-experimental-before.jpg', 'caption': 'Before: Stock display-encoded lighting (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/linear-lighting-experimental-after.jpg', 'caption': 'After: Experimental linear-light rendering (t2_rogue) Three fixed test point lights. HDR, tone mapping and overbright 0; SSR bypassed. Other comparison settings remain unchanged.'}],
    'effects/soft-smoke-contact': [{'type': 'image', 'src': 'assets/media/gallery/effects/soft-smoke-contact-before.jpg', 'caption': 'Before: Smoke sprite ends at a hard floor intersection (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/soft-smoke-contact-after.jpg', 'caption': 'After: Soft depth contact removes the hard intersection (t2_rogue) Controlled sprite: distance 118, radius 64. Legacy hard contact versus the enabled soft-particle preset; particle lighting and SSR bypassed.'}],
    'reflections/fog-in-reflections': [{'type': 'image', 'src': 'assets/media/gallery/reflections/fog-in-reflections-before.jpg', 'caption': 'Before: Reflected ray without fog integration (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/reflections/fog-in-reflections-after.jpg', 'caption': 'After: Fog integrated along the reflected ray (vjun1) Authored local fog over the ship; puddles 0.6 coverage / 0.04 roughness, exposure +1. Small stochastic SSR noise remains between captures.'}],
    'materials/shiny-stock-models-troopers-droids-weapons': [{'type': 'image', 'src': 'assets/media/gallery/materials/shiny-stock-models-troopers-droids-weapons-before.jpg', 'caption': 'Before: Legacy vertex-lit shiny shader (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/shiny-stock-models-troopers-droids-weapons-after.jpg', 'caption': 'After: Converted per-pixel material (t2_rogue) White test spotlight, FOV 40, exposure +1; SSR and SSGI bypassed. Inspect the helmet and shoulder highlights at full resolution.'}],
    'fog/shadows-inside-thick-fog': [{'type': 'image', 'src': 'assets/media/gallery/fog/shadows-inside-thick-fog-before.jpg', 'caption': 'Before: Unattenuated light through the fog (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/shadows-inside-thick-fog-after.jpg', 'caption': 'After: Dense fog blocks light inside itself (t3_hevil) Controlled local-fog fixture with three fixed test point lights. Self-shadow mode 2, three selected lights, 12 samples; multiple scattering bypassed.'}],
    'fog/light-bouncing-inside-fog': [{'type': 'image', 'src': 'assets/media/gallery/fog/light-bouncing-inside-fog-before.jpg', 'caption': 'Before: Self-shadowed fog with single scattering (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/light-bouncing-inside-fog-after.jpg', 'caption': 'After: Approximate multiple scattering brightens the cloud (t3_hevil) Controlled local-fog fixture with three fixed test point lights. Self-shadow mode 2 remains enabled; multiple-scattering mode 2.'}],
    'fog/colored-fog-absorption': [{'type': 'image', 'src': 'assets/media/gallery/fog/colored-fog-absorption-before.jpg', 'caption': 'Before: Scalar extinction (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/colored-fog-absorption-after.jpg', 'caption': 'After: Per-channel extinction changes the fog and background colors (t3_hevil) Controlled local-fog fixture with three fixed test point lights. RGB extinction enabled; authored relative extinction 3/0.5/0.5. Multiple scattering stays enabled.'}],
    'fog/glowing-gas': [{'type': 'image', 'src': 'assets/media/gallery/effects/glowing-gas-before.jpg', 'caption': 'Before: Local fog without emission (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/glowing-gas-after.jpg', 'caption': 'After: Warm light emitted inside the fog (t3_hevil) Authored local volume: emission 0.5/0.1/0.02, strength 1; sun and dynamic fog lighting disabled.'}],
    "characters/multiple-lights-on-characters": [
        {"type": "image", "src": "assets/media/gallery/characters/multiple-lights-on-characters-saber-before.png", "caption": "Original character lighting on t1_danger (mode 0)."},
        {"type": "image", "src": "assets/media/gallery/characters/multiple-lights-on-characters-saber-after.png", "caption": "Mode 1, mask 31. Compare the blue edge of the left arm and the warmer right side."},
        {"type": "image", "src": "assets/media/gallery/characters/multiple-lights-on-characters-sun-before.png", "caption": "Hoth with direct sun disabled on characters (mask 23)."},
        {"type": "image", "src": "assets/media/gallery/characters/multiple-lights-on-characters-sun-after.png", "caption": "Mask 31 restores highlights on the helmet, shoulder and thighs. Snow moves between captures."},
    ],
    "characters/armor-detail-in-bright-flashes": [
        {"type": "image", "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-blaster-before.png", "caption": "Blaster shot with the limit off. The back plate washes out."},
        {"type": "image", "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-blaster-after.png", "caption": "Limit 0.5. Red light still reaches the belt and shoulders. The bolt stays bright."},
        {"type": "image", "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-explosion-before.png", "caption": "Explosion with the limit off. Large areas of armor turn white."},
        {"type": "image", "src": "assets/media/gallery/characters/armor-detail-in-bright-flashes-explosion-after.png", "caption": "Limit 0.5. The plates remain distinct through the damage flash. Camera shake shifts the view slightly."},
    ],
    'characters/sun-on-characters': [{'type': 'image', 'src': 'assets/media/gallery/characters/sun-on-characters-before.jpg', 'caption': 'Before: Merged light-grid direction on the character (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/characters/sun-on-characters-after.jpg', 'caption': 'After: Calibrated sun direction and per-pixel sun visibility (t3_hevil) Subtle change on the upper body and face. Entity sun lighting enabled; grid mode 0, exposure +1.'}],
    'sky/atmosphere': [{'type': 'image', 'src': 'assets/media/gallery/sky/atmosphere-before.jpg', 'caption': 'Before: Original overcast skybox (hoth2)'}, {'type': 'image', 'src': 'assets/media/gallery/sky/atmosphere-after.jpg', 'caption': 'After: Computed atmosphere and aerial haze (hoth2) Snow disabled and map fog scale 0.03 in both images. Sky mode 2, aerial scale 16, sun intensity 8, exposure +1; clouds disabled.'}],
    'lighting/lamp-shaped-lights-ltc': [{'type': 'image', 'src': 'assets/media/gallery/lighting/lamp-shaped-lights-ltc-before.jpg', 'caption': 'Before: Authored rectangular area light disabled (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/lamp-shaped-lights-ltc-after.jpg', 'caption': 'After: Warm rectangular light illuminates the floor (t3_stamp) Authored two-sided rectangle, half size 80 x 12, intensity 12, static_full; static shadows disabled. Adds diffuse light over the stock lightmap.'}],
    'effects/lit-smoke-sprites': [{'type': 'image', 'src': 'assets/media/gallery/effects/lit-smoke-sprites-before.jpg', 'caption': 'Before: Smoke with its painted color (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/lit-smoke-sprites-after.jpg', 'caption': 'After: Smoke sampling the surrounding light field (t3_stamp) Controlled renderer sprite: distance 120, radius 36, count 1. Particle lighting mix 1, scale 1, floor 0.03. Fog grid enabled. Small background effect differences remain in the repeat control (mean 0.041/255), compared with a lighting change of 16.39/255.'}],
    'effects/volumetric-smoke': [{'type': 'image', 'src': 'assets/media/gallery/effects/volumetric-smoke-before.jpg', 'caption': 'Before: Smoke sprite without a fog-grid volume (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/volumetric-smoke-after.jpg', 'caption': 'After: Authored smoke scatters light in the fog grid (t3_stamp) Authored stationary fixture, not automatic stock classification: radius 48, alpha 0.15, extinction 0.03, albedo 0.7, volume radius scale 1.5, softness 0.7. Three stationary test point lights, spread 1. Fog sun scale 0 and baked scale 1. Sprite retained in both images.'}],
    'effects/light-from-sparks-and-fire': [{'type': 'image', 'src': 'assets/media/gallery/effects/light-from-sparks-and-fire-before.jpg', 'caption': 'Before: Fire sprite without an extracted light (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/effects/light-from-sparks-and-fire-after.jpg', 'caption': 'After: Fire lights nearby surfaces (t3_stamp) Authored stationary sprite with the stock fire2 shader, radius 24, color 1/0.25/0.05. Effect-light scale 28 (default 7), maximum 32, exposure +1. Area lights, SSGI and volumetric fog bypassed.'}],
    'weather/acid-rain': [{'type': 'image', 'src': 'assets/media/gallery/weather/acid-rain-before.jpg', 'caption': 'Before: Separate rain-effect colors (t1_rail)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/acid-rain-after.jpg', 'caption': 'After: Unified acid-rain optical tint (t1_rail)'}],
    'weather/rain-splashes': [{'type': 'image', 'src': 'assets/media/gallery/weather/rain-splashes-before.jpg', 'caption': 'Before: Rain splashes disabled (t1_rail)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/rain-splashes-after.jpg', 'caption': 'After: Small impact splashes on the metal roof (t1_rail) Splash size 12, opacity 1; the animation uses live time.'}, {'type': 'image', 'src': 'assets/media/gallery/weather/rain-splashes-comparison.gif', 'caption': 'Animated comparison: before left, after right (t1_rail)'}],
    'lighting/spot-lights-mod-authors': [{'type': 'image', 'src': 'assets/media/gallery/lighting/spot-lights-mod-authors-before.jpg', 'caption': 'Before: Test light rendered as a point light (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/spot-lights-mod-authors-after.jpg', 'caption': 'After: The same test light restricted to a cone (t2_rogue) Authored test spotlight, not a stock map light: range 512, outer/inner angles 32/22 degrees, white. Placed at the player camera before moving to this supported viewpoint.'}],
    'lighting/projected-patterns-mod-authors': [{'type': 'image', 'src': 'assets/media/gallery/lighting/projected-patterns-mod-authors-before.jpg', 'caption': 'Before: Plain spotlight (t2_rogue)'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/projected-patterns-mod-authors-after.jpg', 'caption': 'After: Four-pane window pattern projected onto the floor (t2_rogue) Authored demonstration, not a stock map effect. Range 512, outer/inner angles 30/24 degrees, white light, color cookie mode 2. The simple window mask is included in the capture fixtures.'}],
    'materials/stable-highlights': [{'type': 'image', 'src': 'assets/media/gallery/materials/stable-highlights-before.jpg', 'caption': 'Before: Original diffuse/specular energy split (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/stable-highlights-after.jpg', 'caption': 'After: Energy-conserving PBR response (t3_stamp) Energy-compensation example under a fixed white test spotlight.'}],
    'characters/smoother-cinematic-characters': [{'type': 'image', 'src': 'assets/media/gallery/characters/smoother-cinematic-characters-before.jpg', 'caption': 'Before: Original character triangles (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/characters/smoother-cinematic-characters-after.jpg', 'caption': 'After: Phong-smoothed head and shoulder silhouette (t3_stamp) Frozen, spawned Kyle; gameplay tessellation enabled, level 4, strength 0.5, FOV 50.'}],
    'materials/automatic-materials-from-stock-textures-auto-pbr': [{'type': 'image', 'src': 'assets/media/gallery/materials/automatic-materials-from-stock-textures-auto-pbr-before.jpg', 'caption': 'Before: Uniform non-metallic stock-material response (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/automatic-materials-from-stock-textures-auto-pbr-after.jpg', 'caption': 'After: Automatically classified metal response (t3_stamp) Stock textures under a camera-attached white test spotlight; exposure +1, FOV 60.'}],
    'lighting/many-dynamic-lights-forward': [{'type': 'image', 'src': 'assets/media/gallery/lighting/many-dynamic-lights-forward-before.jpg', 'caption': 'Before: Legacy path limited to 32 dynamic lights (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/many-dynamic-lights-forward-after.jpg', 'caption': 'After: Forward+ keeps the complete test-light set (t3_stamp) Controlled fixture: 64 stationary colored test lights, spread 512; exposure -1.'}],
    'lighting/bounced-light-ssgi': [{'type': 'image', 'src': 'assets/media/gallery/lighting/bounced-light-ssgi-before.jpg', 'caption': 'Before: Dynamic direct lighting without SSGI (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/bounced-light-ssgi-after.jpg', 'caption': 'After: Screen-space light bounced onto the adjacent floor (t3_stamp) Three test point lights; SSGI source 0, intensity 2, distance 128, thickness 4. The diagnostic below isolates indirect light.'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/bounced-light-ssgi-indirect-light.jpg', 'caption': 'Indirect diffuse light only (SSGI debug 6); lamp sprites remain visible.'}],
    'characters/skin-subsurface-scattering': [{'type': 'image', 'src': 'assets/media/gallery/characters/skin-subsurface-scattering-before.jpg', 'caption': 'Before: Skin scattering and transmission bypassed (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/characters/skin-subsurface-scattering-after.jpg', 'caption': 'After: Optional approximate backlight transmission enabled (t3_stamp) Three test point lights behind Kyle; skin mode 2 and optional transmission 1. Approximate transmission, not default diffusion alone.'}],
    'characters/feet-on-the-ground-foot-ik': [{'type': 'image', 'src': 'assets/media/gallery/characters/feet-on-the-ground-foot-ik-before.jpg', 'caption': 'Before: Feet as animated, hanging above the slope (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/characters/feet-on-the-ground-foot-ik-after.jpg', 'caption': 'After: Both feet on the slope, uphill knee bent (yavin1b) Frozen Kyle across a 27° slope; foot IK on, foot locking off; exposure +1, FOV 65.'}, {'type': 'slot', 'kind': 'video', 'caption': 'Video coming: feet held in place while walking (r_footIKLock)'}],
    'characters/joint-volume-dual-quaternion-skinning': [{'type': 'image', 'src': 'assets/media/gallery/characters/joint-volume-dual-quaternion-skinning-before.jpg', 'caption': 'Before: Original linear skinning: the bent thigh and hip pinch (t3_stamp)'}, {'type': 'image', 'src': 'assets/media/gallery/characters/joint-volume-dual-quaternion-skinning-after.jpg', 'caption': 'After: Optimized centers of rotation (r_g2DualQuat 2): the bent thigh, seat and kneeling leg keep their volume (t3_stamp) Kyle kneeling, one frozen pose switched live with r_g2DualQuatCompare; the boxy knee on the floor is the mesh. Exposure +2, FOV 50.'}],
    'weather/puddles': [{'type': 'image', 'src': 'assets/media/gallery/weather/puddles-before.jpg', 'caption': 'Before: Wet surface without puddles (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/puddles-after.jpg', 'caption': 'After: Puddles reflecting the ship and landing gear (vjun1)'}],
    'shadows/sun-shadows': [{'type': 'image', 'src': 'assets/media/gallery/shadows/sun-shadows-before.jpg', 'caption': 'Before: Stock baked lighting, realtime sun disabled (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/shadows/sun-shadows-after.jpg', 'caption': 'After: Realtime sunlight and landing-gear shadows (vjun1)'}],
    'weather/rain-haze': [{'type': 'image', 'src': 'assets/media/gallery/weather/rain-haze-before.jpg', 'caption': 'Before: Rain without volumetric rain haze (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/rain-haze-after.jpg', 'caption': 'After: Heavy-rain haze across the canyon (vjun1)'}],
    'weather/distant-rain': [{'type': 'image', 'src': 'assets/media/gallery/weather/distant-rain-before.jpg', 'caption': 'Before: Uniform rain density and haze (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/distant-rain-after.jpg', 'caption': 'After: Distance thinning with near-haze coupling (vjun1)'}],
    'weather/wet-after-the-rain': [{'type': 'image', 'src': 'assets/media/gallery/weather/wet-after-the-rain-before.jpg', 'caption': 'Before: Surfaces dry immediately when rain stops (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/wet-after-the-rain-after.jpg', 'caption': 'After: Stored wetness remains after rain stops (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/wet-after-the-rain-comparison.gif', 'caption': 'Animated comparison: before left, after right (vjun1)'}],
    'reflections/screen-space-reflections-ssr': [{'type': 'image', 'src': 'assets/media/gallery/reflections/screen-space-reflections-ssr-before.jpg', 'caption': 'Before: SSR disabled, fallback reflections retained (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/reflections/screen-space-reflections-ssr-after.jpg', 'caption': 'After: Screen-space reflection of the visible ship (vjun1)'}],
    'fog/local-fog-volumes-mod-authors': [{'type': 'image', 'src': 'assets/media/gallery/fog/local-fog-volumes-mod-authors-before.jpg', 'caption': 'Before: Local fog volume disabled (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/local-fog-volumes-mod-authors-after.jpg', 'caption': 'After: Soft ellipsoidal fog bank (vjun1) Authored demonstration volume, not stock map content.'}],
    'fog/different-kinds-of-fog-mod-authors': [{'type': 'image', 'src': 'assets/media/gallery/fog/different-kinds-of-fog-mod-authors-before.jpg', 'caption': 'Before: Both banks use the same neutral medium (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/different-kinds-of-fog-mod-authors-after.jpg', 'caption': 'After: Dark and pale media with separate scattering settings (vjun1) Authored demonstration media, not stock map content.'}],
    'fog/volumetric-fog': [{'type': 'image', 'src': 'assets/media/gallery/fog/volumetric-fog-before.jpg', 'caption': 'Before: Original surface fog (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/volumetric-fog-after.jpg', 'caption': 'After: Volumetric fog grid with sun lighting (vjun1)'}],
    'weather/water-on-the-camera-lens': [{'type': 'image', 'src': 'assets/media/gallery/weather/water-on-the-camera-lens-before.jpg', 'caption': 'Before: Dry lens (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/water-on-the-camera-lens-after.jpg', 'caption': 'After: Splash droplets refracting the engine and sky (vjun1) Triggered with rainlens_event splash 1; drop size 1.5, peripheral bias 0.5.'}, {'type': 'image', 'src': 'assets/media/gallery/weather/water-on-the-camera-lens-comparison.gif', 'caption': 'Animated comparison: before left, after right (vjun1)'}],
    'water/underwater-specks-and-bubbles': [{'type': 'image', 'src': 'assets/media/gallery/water/underwater-specks-and-bubbles-before.jpg', 'caption': 'Before: Underwater particles disabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/underwater-specks-and-bubbles-after.jpg', 'caption': 'After: Drifting specks and bubbles, dirty-water profile (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/underwater-specks-and-bubbles-comparison.gif', 'caption': 'Animated comparison: before left, after right (t3_hevil)'}],
    'water/ripples-from-movement-and-impacts': [{'type': 'image', 'src': 'assets/media/gallery/water/ripples-from-movement-and-impacts-before.jpg', 'caption': 'Before: Interaction ripples disabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/ripples-from-movement-and-impacts-after.jpg', 'caption': 'After: Ripples bending the underwater floor (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/ripples-from-movement-and-impacts-comparison.gif', 'caption': 'Animated comparison: before left, after right (t3_hevil)'}],
    'water/underwater-light-patterns-caustics': [{'type': 'image', 'src': 'assets/media/gallery/water/underwater-light-patterns-caustics-before.jpg', 'caption': 'Before: Caustics disabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/underwater-light-patterns-caustics-after.jpg', 'caption': 'After: Caustic light patterns across the pool floor (t3_hevil)'}],
    'post-processing/brightness-and-exposure': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/brightness-and-exposure-before.jpg', 'caption': 'Before: Exposure compensation 0 (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/brightness-and-exposure-after.jpg', 'caption': 'After: Exposure compensation +1.5 (vjun1)'}],
    'post-processing/anti-aliasing-smaa': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/anti-aliasing-smaa-before.jpg', 'caption': 'Before: SMAA disabled (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/anti-aliasing-smaa-after.jpg', 'caption': 'After: SMAA, quality 3 (vjun1)'}],
    'post-processing/motion-blur': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/motion-blur-before.jpg', 'caption': 'Before: Sharp camera pan (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/motion-blur-after.jpg', 'caption': 'After: Camera motion blur, 180-degree shutter (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/motion-blur-comparison.gif', 'caption': 'Animated comparison: before left, after right (vjun1)'}],
    'fog/uneven-fog': [{'type': 'image', 'src': 'assets/media/gallery/fog/uneven-fog-before.jpg', 'caption': 'Before: Uniform map fog (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/uneven-fog-after.jpg', 'caption': 'After: Spatial patches in the map fog (vjun1)'}],
    'weather/rain-rings-in-puddles': [{'type': 'image', 'src': 'assets/media/gallery/weather/rain-rings-in-puddles-before.jpg', 'caption': 'Before: Still puddle reflections (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/rain-rings-in-puddles-after.jpg', 'caption': 'After: Rain-ring pattern bending the reflections (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/rain-rings-in-puddles-comparison.gif', 'caption': 'Animated comparison: before left, after right (vjun1)'}],
    'weather/continuous-rain-wetness': [{'type': 'image', 'src': 'assets/media/gallery/weather/continuous-rain-floor-before.jpg', 'caption': 'Floor, dry'}, {'type': 'image', 'src': 'assets/media/gallery/weather/continuous-rain-floor-after.jpg', 'caption': 'Floor, wet: the film catches the landing-pad lights'}, {'type': 'image', 'src': 'assets/media/gallery/weather/continuous-rain-npc-before.jpg', 'caption': 'Stormtrooper armor, dry'}, {'type': 'image', 'src': 'assets/media/gallery/weather/continuous-rain-npc-after.jpg', 'caption': 'Stormtrooper armor, wet: the same test light on the water film'}],
    'weather/wet-surfaces': [{'type': 'image', 'src': 'assets/media/gallery/weather/wet-surfaces-before.jpg', 'caption': 'Before: Dry metal, weather wetness disabled (vjun1)'}, {'type': 'image', 'src': 'assets/media/gallery/weather/wet-surfaces-after.jpg', 'caption': 'After: Rain-darkened wet metal (vjun1)'}],
    'foliage/walking-through-vegetation': [{'type': 'image', 'src': 'assets/media/gallery/foliage/walking-through-vegetation-before.jpg', 'caption': 'Before: Character contact disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/walking-through-vegetation-after.jpg', 'caption': 'After: Fronds bending away from the character (yavin1b)'}],
    'foliage/leaf-flutter': [{'type': 'image', 'src': 'assets/media/gallery/foliage/leaf-flutter-before.jpg', 'caption': 'Before: Leaf flutter disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/leaf-flutter-after.jpg', 'caption': 'After: Leaf flutter at default strength (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/leaf-flutter-comparison.gif', 'caption': 'Animated comparison: before left, after right (yavin1b)'}],
    'foliage/cutting-plants-with-a-saber': [{'type': 'image', 'src': 'assets/media/gallery/foliage/cutting-plants-with-a-saber-before.jpg', 'caption': 'Before: The same attacks with plant cuts disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/cutting-plants-with-a-saber-after.jpg', 'caption': 'After: Cut fronds and fallen pieces (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/cutting-plants-with-a-saber-comparison.gif', 'caption': 'Animated comparison: before left, after right (yavin1b)'}],
    'water/waterfalls-and-rapids': [{'type': 'image', 'src': 'assets/media/gallery/water/waterfalls-and-rapids-before.jpg', 'caption': 'Before: Original scrolling waterfall sheets (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/waterfalls-and-rapids-after.jpg', 'caption': 'After: Modern aerated sheets and impact apron (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/waterfalls-and-rapids-comparison.gif', 'caption': 'Animated comparison: before left, after right (t3_hevil)'}],
    'water/foam': [{'type': 'image', 'src': 'assets/media/gallery/water/foam-before.jpg', 'caption': 'Before: Foam disabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/foam-after.jpg', 'caption': 'After: Persistent foam field enabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/foam-comparison.gif', 'caption': 'Animated comparison: before left, after right (t3_hevil)'}],
    'water/underwater-fog': [{'type': 'image', 'src': 'assets/media/gallery/water/underwater-fog-before.jpg', 'caption': 'Before: Original full-screen water tint (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/underwater-fog-after.jpg', 'caption': 'After: Distance-based underwater fog (t3_hevil)'}],
    'water/waves': [{'type': 'image', 'src': 'assets/media/gallery/water/waves-before.jpg', 'caption': 'Before: Coherent waves disabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/waves-after.jpg', 'caption': 'After: Coherent waves enabled (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/waves-comparison.gif', 'caption': 'Animated comparison: before left, after right (t3_hevil)'}],
    'water/wave-geometry': [{'type': 'image', 'src': 'assets/media/gallery/water/wave-geometry-before.jpg', 'caption': 'Before: Flat surface mesh (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/wave-geometry-after.jpg', 'caption': 'After: Displaced wave mesh (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/wave-geometry-comparison.gif', 'caption': 'Animated comparison: before left, after right (t3_hevil)'}],
    'water/shorelines': [{'type': 'image', 'src': 'assets/media/gallery/water/shorelines-before.jpg', 'caption': 'Before: Hard water edge and no wet band (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/shorelines-after.jpg', 'caption': 'After: Soft shoreline and wet band (t3_hevil)'}],
    'water/looking-up-from-underwater': [{'type': 'image', 'src': 'assets/media/gallery/water/looking-up-from-underwater-before.jpg', 'caption': 'Before: Plain underside of the surface (t3_hevil)'}, {'type': 'image', 'src': 'assets/media/gallery/water/looking-up-from-underwater-after.jpg', 'caption': 'After: Critical-angle reflection and Snell window (t3_hevil)'}],
    'post-processing/bloom': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/bloom-before.jpg', 'caption': 'Before: Original dynamic glow (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/bloom-after.jpg', 'caption': 'After: HDR bloom (yavin1b)'}],
    'water/modern-water': [{'type': 'image', 'src': 'assets/media/gallery/water/modern-water-before.jpg', 'caption': 'Before: Original scrolling water (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/water/modern-water-after.jpg', 'caption': 'After: Modern water surface (yavin1b)'}],
    'foliage/fuller-grass': [{'type': 'image', 'src': 'assets/media/gallery/foliage/fuller-grass-before.jpg', 'caption': 'Before: Original camera-facing sprites (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/fuller-grass-after.jpg', 'caption': 'After: Fixed crossed grass cards (yavin1b)'}],
    'foliage/wind-through-grass': [{'type': 'image', 'src': 'assets/media/gallery/foliage/wind-through-grass-before.jpg', 'caption': 'Before: Original individual sway (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/wind-through-grass-after.jpg', 'caption': 'After: Shared wind and gusts, default strength (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/wind-through-grass-comparison.gif', 'caption': 'Animated comparison: before left, after right (yavin1b)'}],
    'foliage/ferns-and-fronds': [{'type': 'image', 'src': 'assets/media/gallery/foliage/ferns-and-fronds-before.jpg', 'caption': 'Before: Frond wind disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/ferns-and-fronds-after.jpg', 'caption': 'After: Frond wind at its default strength (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/ferns-and-fronds-comparison.gif', 'caption': 'Animated comparison: before left, after right (yavin1b)'}],
    'foliage/force-push-and-pull': [{'type': 'image', 'src': 'assets/media/gallery/foliage/force-push-and-pull-before.jpg', 'caption': 'Before: Force push with plant response disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/force-push-and-pull-after.jpg', 'caption': 'After: Force push with plant response enabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/foliage/force-push-and-pull-comparison.gif', 'caption': 'Animated comparison: before left, after right (yavin1b)'}],
    'post-processing/color-grading': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/color-grading-before.jpg', 'caption': 'Before: No color grading (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/color-grading-after.jpg', 'caption': 'After: Example warm LUT (yavin1b)'}],
    'fog/ground-haze': [{'type': 'image', 'src': 'assets/media/gallery/fog/ground-haze-before.jpg', 'caption': 'Before: Height fog disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/fog/ground-haze-after.jpg', 'caption': 'After: Height fog enabled (yavin1b)'}],
    'lighting/ambient-occlusion-gtao': [{'type': 'image', 'src': 'assets/media/gallery/lighting/ambient-occlusion-gtao-before.jpg', 'caption': 'Before: Ambient occlusion disabled (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/lighting/ambient-occlusion-gtao-after.jpg', 'caption': 'After: GTAO enabled (yavin1b)'}],
    'post-processing/tone-mapping': [{'type': 'image', 'src': 'assets/media/gallery/post-processing/tone-mapping-before.jpg', 'caption': 'Before: Original Rend2 filmic curve (yavin1b)'}, {'type': 'image', 'src': 'assets/media/gallery/post-processing/tone-mapping-after.jpg', 'caption': 'After: ACES fitted curve (yavin1b)'}],
    'materials/fine-material-detail': [{'type': 'image', 'src': 'assets/media/gallery/materials/fine-material-detail-before.jpg', 'caption': 'Before: Synthesized detail off (t1_sour)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/fine-material-detail-after.jpg', 'caption': 'After: Synthesized detail on (t1_sour)'}],
    'effects/smoke-and-glass-ordering': [{'type': 'image', 'src': 'assets/media/particles/glass-before.png', 'caption': 'Before: late glass reflection over smoke (controlled fixture)'}, {'type': 'image', 'src': 'assets/media/particles/glass-after.png', 'caption': 'After: glass passes kept in their depth-ordered packet'}],
    'materials/rounded-map-edges': [{'type': 'image', 'src': 'assets/media/gallery/materials/rounded-map-edges-before.jpg', 'caption': 'Before: Sharp original shading (t1_fatal). Stock textures, Auto PBR 2, fixed white camera spotlight, Forward+; identical camera and lighting.'}, {'type': 'image', 'src': 'assets/media/gallery/materials/rounded-map-edges-after.jpg', 'caption': 'After: Cached rounded-edge normals, radius 4 and atlas scale 4 (t1_fatal). Stock textures, Auto PBR 2, fixed white camera spotlight, Forward+; identical camera and lighting.'}],
    'fog/lamps-lighting-the-fog': [{'type': 'image', 'src': 'assets/media/gallery/fog/lamps-lighting-the-fog-before.jpg', 'caption': 'Before: Extracted ceiling lamps do not light the fog (hoth3). Showcase: uniform haze opaque distance 3000, lamp intensity scale 16, baked fog light scale 0.25; exposure +1. Identical settings in both images.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/lamps-lighting-the-fog-after.jpg', 'caption': 'After: The same stock glow lamps illuminate the air below them (hoth3). Only r_volumetricAreaLightsCompare changes from 2 to 0; supported player camera, stock textures, cached lamp shadows.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/lamps-lighting-the-fog-stock-before.jpg', 'caption': 'Stock settings, before: Area-light scattering disabled (hoth3). Original map fog; no added haze, lamp scale 1 and baked fog light scale 1; exposure +1.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/lamps-lighting-the-fog-stock-after.jpg', 'caption': 'Stock settings, after: Area-light scattering enabled (hoth3). The same lamps add a subtler glow to the original map fog; identical camera, surfaces and exposure.'}],
    'materials/snow-in-low-sun': [
        {'type': 'image', 'src': 'assets/media/gallery/materials/snow-scattering-hoth2-before.png',
         'caption': 'Before: standard snow shading on a sunlit hoth2 slope, with fixed camera and exposure, reduced fog and a 10° sun.'},
        {'type': 'image', 'src': 'assets/media/gallery/materials/snow-scattering-hoth2-after.png',
         'caption': 'After: stronger snow scattering at the same exposure, on the same slope.'},
        {'type': 'image', 'src': 'assets/media/gallery/materials/snow-scattering-hoth2-difference.png',
         'caption': 'Absolute RGB difference amplified four times. The slider shows the original captured brightness.'},
    ],
    'materials/adaptive-per-pixel-displacement': [
        {'type': 'image', 'src': 'assets/media/gallery/materials/adaptive-displacement-before.jpg',
         'caption': 'SSDM on a height-mapped panel at a grazing angle.'},
        {'type': 'image', 'src': 'assets/media/gallery/materials/adaptive-displacement-after.jpg',
         'caption': 'Adaptive displacement with the same camera, lighting and material.'},
        {'type': 'image', 'src': 'assets/media/gallery/materials/adaptive-displacement-paths.jpg',
         'caption': 'Smooth relief path view: green is local reconstruction, cyan is a one-read cap hit, orange is the shell trace.'},
        {'type': 'image', 'src': 'assets/media/gallery/materials/adaptive-displacement-yavin2.jpg',
         'caption': 'Adaptive relief on the Yavin2 temple pier.'},
    ],
    'materials/screen-space-relief-ssdm': [{'type': 'image', 'src': 'assets/media/gallery/materials/screen-space-relief-ssdm-before.jpg', 'caption': 'Before: Normal mapping, no displacement (yavin2)'}, {'type': 'image', 'src': 'assets/media/gallery/materials/screen-space-relief-ssdm-after.jpg', 'caption': 'After: SSDM with external silhouettes (yavin2). Same height maps, lighting and camera; centered relief bias 0.5.'}, {'type': 'image', 'src': 'assets/media/gallery/materials/screen-space-relief-ssdm-silhouette-off.jpg', 'caption': 'Control: SSDM with external silhouettes disabled (yavin2). Compare with After to isolate the outline change.'}],
    'fog/material-and-moving-lights-in-fog': [{'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-animation-before.jpg', 'caption': 'Before: Animated shader: wave and scrolling UV, t1_danger; r_volumetricShaderAnimationCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-animation-after.jpg', 'caption': 'After: Animated shader: wave and scrolling UV, t1_danger; r_volumetricShaderAnimationCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-stages-before.jpg', 'caption': 'Before: Multiple glow stages, t2_rancor; r_volumetricShaderStagesCompare 2 → 0; fog-light scale 4, opaque distance 1600, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-stages-after.jpg', 'caption': 'After: Multiple glow stages, t2_rancor; r_volumetricShaderStagesCompare 2 → 0; fog-light scale 4, opaque distance 1600, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-compiler-before.jpg', 'caption': 'Before: Compiler surfacelight, t2_dpred; r_volumetricCompilerLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-compiler-after.jpg', 'caption': 'After: Compiler surfacelight, t2_dpred; r_volumetricCompilerLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-models-before.jpg', 'caption': 'Before: Emissive MD3 model, t2_dpred; r_volumetricModelLightsCompare 2 → 0; fog-light scale 4, opaque distance 800, g 0.85.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-models-after.jpg', 'caption': 'After: Emissive MD3 model, t2_dpred; r_volumetricModelLightsCompare 2 → 0; fog-light scale 4, opaque distance 800, g 0.85.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-brushes-before.jpg', 'caption': 'Before: Emissive brush door, t2_dpred; r_volumetricBrushLightsCompare 2 → 0; fog-light scale 4, opaque distance 200, g 0.85.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-brushes-after.jpg', 'caption': 'After: Emissive brush door, t2_dpred; r_volumetricBrushLightsCompare 2 → 0; fog-light scale 4, opaque distance 200, g 0.85.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-patches-before.jpg', 'caption': 'Before: Tessellated BSP patch, t2_rogue; r_volumetricPatchLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-patches-after.jpg', 'caption': 'After: Tessellated BSP patch, t2_rogue; r_volumetricPatchLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-additive-before.jpg', 'caption': 'Before: Unmarked additive stage, t1_danger; r_volumetricAdditiveLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}, {'type': 'image', 'src': 'assets/media/gallery/fog/material-fog-additive-after.jpg', 'caption': 'After: Unmarked additive stage, t1_danger; r_volumetricAdditiveLightsCompare 2 → 0; fog-light scale 1, opaque distance 800, g 0.7.'}],
}

FORCE = [
    dict(id="force/telekinesis", title="Telekinesis", color="blue", cvar="setForceTelekinesis 3",
         short="Hold an NPC or an object and move it in space, similar to Grip in The Force Unleashed but without damage. Releasing it while moving throws it. Movement keys move the held target.",
         doc="""Grabs an NPC or an object and lets you move it in space, like Grip in The Force Unleashed. Unlike Force Grip it does no damage to the NPC.

- If you release the NPC or object while moving it, it is thrown in that direction.
- Works together with Push and Pull.
- Physical objects added with `add_object` can be moved as well.
- You can't move while holding something: the movement keys move the held target.

**Command**
- `setForceTelekinesis 3`"""),
    dict(id="force/soar", title="Soar", color="green", cvar="setForceSoar 3",
         short="Stick to walls, start wall runs and flips in mid-air, jump again after touching a wall, and stay in the air for a few attacks.",
         doc="""Gives more aerial movement, but needs some practice.

- You can stick to a wall, not only push off it.
- Wall runs and wall flips can be started when you touch a wall in mid-air.
- A second jump becomes available after touching a wall (wall runs and wall flips).
- You can hang in the air for a few attacks before landing.

**Command**
- `setForceSoar 3`"""),
    dict(id="force/deflect", title="Deflect", color="amber", cvar="setforcedeflect 3",
         short="Stop blaster bolts without a saber. Level 1 freezes a bolt, level 2 lets you move while doing it, level 3 sends it back.",
         doc="""Protects you from blaster fire without a saber, in the way Kylo Ren stops a bolt in Episode IX.

- Level 1: freezes a blaster bolt; it disappears afterwards.
- Level 2: you can also move while holding it.
- Level 3: sends the bolt back at the enemy.

**Command**
- `setforcedeflect 3`"""),
    dict(id="force/chain-lightning", title="Chain Lightning", color="purple", cvar="setForceChainLightning 3",
         short="Lightning that passes from one NPC to the next: up to 2, 5 or any number of targets. Bind it with <code>+force_chain_lightning</code>.",
         doc="""Lightning that holds one NPC for two seconds and passes to the next one after one second. It is also triggered by Force Grip 4 + Lightning, but can be used as a separate power.

- Level 1: up to 2 NPCs.
- Level 2: up to 5 NPCs.
- Level 3: no limit.

**Commands**
- `setForceChainLightning 3`
- `bind J +force_chain_lightning`"""),
]

MEDIA['materials/glass-optics'] = [
 {'type':'image','src':'assets/media/gallery/materials/glass-byss-window-before.png','caption':'Before: intact stock Byss window, original material'},
 {'type':'image','src':'assets/media/gallery/materials/glass-byss-window-after.png','caption':'After: local room reflections and subtle micro roughness'},
 {'type':'image','src':'assets/media/gallery/materials/glass-byss-grazing-before.png','caption':'Before: the same Byss window at an angle'},
 {'type':'image','src':'assets/media/gallery/materials/glass-byss-grazing-after.png','caption':'After: reflected ceiling and fixtures at a grazing angle'},
 {'type':'image','src':'assets/media/gallery/materials/glass-byss-far-before.png','caption':'Before: the Byss window from farther away'},
 {'type':'image','src':'assets/media/gallery/materials/glass-byss-far-after.png','caption':'After: below coverage threshold, pixel-identical view'},
 {'type':'image','src':'assets/media/gallery/materials/glass-hoth3-near-before.png','caption':'Before: stock Hoth bacta tank, frozen simulation and FX'},
 {'type':'image','src':'assets/media/gallery/materials/glass-hoth3-near-after.png','caption':'After: curved glass, same frozen scene'},
 {'type':'image','src':'assets/media/gallery/materials/glass-hoth3-far-before.png','caption':'Before: Hoth bacta tank from farther away'},
 {'type':'image','src':'assets/media/gallery/materials/glass-hoth3-far-after.png','caption':'After: below coverage threshold, pixel-identical view'},
]


# In-game comparisons reviewed on 10 December 2026.
MEDIA.update({
    "sky/diffuse-skylight-preview": [
        {
            "type": "image",
            "src": "assets/media/gallery/sky/diffuse-skylight-preview-before.jpg",
            "caption": "Before — diffuse sky dome bypassed on the open t1_rail roof in SP. Both captures use the same camera, fixed exposure, local lights and zeroed BSP lighting. Direct sun is off."
        },
        {
            "type": "image",
            "src": "assets/media/gallery/sky/diffuse-skylight-preview-after.jpg",
            "caption": "After — diffuse light from the overcast sky reveals the roof's surface texture."
        },
    ],
    "sky/volumetric-clouds": [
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
    ],
    "shadows/character-sun-shadows": [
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
    ],
    "shadows/contact-shadows": [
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
    ],
    "shadows/dynamic-light-shadows": [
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
    ],
    "weather/rain-streaks": [
        {
            "type": "video",
            "src": "assets/media/gallery/weather/rainstorm-vjun.mp4",
            "poster": "assets/media/gallery/weather/rainstorm-vjun-poster.webp",
            "lead": True,
            "caption": "Vjun landing pad. Watch the splashes and reflections on the ramp while the distant entrance fades in the rain. Both sides use the same camera and lights."
        },
        {
            "type": "video",
            "src": "assets/media/gallery/weather/rainstorm-t1-rail.mp4",
            "poster": "assets/media/gallery/weather/rainstorm-t1-rail-poster.webp",
            "lead": True,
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
    ],
    "weather/water-running-down-walls": [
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
    ],
    "water/flowing-water": [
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
    ],
    "post-processing/bloom": [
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
    ],
    "materials/relief-silhouettes": [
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
})


# In-game character lighting comparisons reviewed on 10 December 2026.
MEDIA.update({
    "characters/light-across-the-body": [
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
    ],
    "characters/ambient-light-from-the-surroundings": [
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
})

MEDIA.update({
    "effects/authored-particle-motion-and-materials": [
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
    ],
    "effects/particle-ribbon-batching": [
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
    ],
    "effects/dense-volumetric-steam": [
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
    ],
    "effects/fire-reacts-to-force-push-and-pull": [
        {"type": "image", "src": "assets/media/gallery/effects/force-fire-push.jpg", "caption": "Force Push from an NPC bends the flame to the right."},
        {"type": "image", "src": "assets/media/gallery/effects/force-fire-pull.jpg", "caption": "Force Pull from the same NPC bends the flame to the left."},
        {"type": "image", "src": "assets/media/gallery/effects/force-fire-blowout.jpg", "caption": "A strong player Push snuffs out a brazier on kor1."},
        {"type": "image", "src": "assets/media/gallery/effects/force-fire-relight.jpg", "caption": "The same brazier after the flame and its dynamic light recover."},
    ],
    "effects/stock-fire-exhaust-and-explosions": [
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
    ],
    "effects/stock-arcs-sparks-water-and-dust": [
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
    ],
    "effects/material-impacts-and-weapon-effects": [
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
})
