# Make sure the user is not executing this script directly
if(NOT InOpenJK)
	message(FATAL_ERROR "Use the top-level cmake script!")
endif(NOT InOpenJK)

set(SPRend2IncludeDirectories
	"${SharedDir}"
	"${SharedDir}/rd-rend2"
	"${SPDir}"
	"${SPDir}/rd-rend2"
	"${GSLIncludeDirectory}"
	)

set(SPRend2Files
	"${SharedDir}/rd-rend2/iqm.h"
	"${SharedDir}/rd-rend2/glext.h"
	"${SharedDir}/rd-rend2/qgl.h"
	"${SharedDir}/rd-rend2/stb_image.h"
	"${SPDir}/rd-rend2/G2_API.cpp"
	"${SPDir}/rd-rend2/G2_bolts.cpp"
	"${SPDir}/rd-rend2/G2_bones.cpp"
	"${SharedDir}/rd-rend2/G2_gore_r2.cpp"
	"${SharedDir}/rd-rend2/G2_gore_r2.h"
	"${SPDir}/rd-rend2/G2_misc.cpp"
	"${SPDir}/rd-rend2/G2_surfaces.cpp"
	"${SharedDir}/rd-rend2/tr_allocator.cpp"
	"${SharedDir}/rd-rend2/tr_allocator.h"
	"${SharedDir}/rd-rend2/tr_animation.cpp"
	"${SharedDir}/rd-rend2/tr_ao.cpp"
	"${SharedDir}/rd-rend2/tr_compare.cpp"
	"${SharedDir}/rd-rend2/tr_compare.inc"
	"${SharedDir}/rd-rend2/tr_cvarhelp.cpp"
	"${SharedDir}/rd-rend2/tr_motionblur.cpp"
	"${SharedDir}/rd-rend2/tr_rainlens.cpp"
	"${SharedDir}/rd-rend2/tr_lenswater.cpp"
	"${SharedDir}/rd-rend2/tr_lenswater.h"
	"${SharedDir}/rd-rend2/tr_autopbr.cpp"
	"${SharedDir}/rd-rend2/tr_surface_material.h"
	"${SharedDir}/rd-rend2/tr_surface_material.cpp"
	"${SharedDir}/rd-rend2/tr_material_classification.cpp"
	"${SharedDir}/rd-rend2/tr_detail_texture.cpp"
	"${SharedDir}/rd-rend2/tr_bevel.cpp"
	"${SharedDir}/rd-rend2/tr_cachefile.cpp"
	"${SharedDir}/rd-rend2/tr_bevel.h"
	"${SharedDir}/rd-rend2/tr_bevel_bake.h"
	"${SharedDir}/rd-rend2/tr_bevel_cache.h"
	"${SharedDir}/rd-rend2/tr_foliage.cpp"
	"${SharedDir}/rd-rend2/tr_spritecull.cpp"
	"${SharedDir}/rd-rend2/tr_leafflutter.cpp"
	"${SharedDir}/rd-rend2/tr_foliageinteract.cpp"
	"${SharedDir}/rd-rend2/tr_foliagefield.cpp"
	"${SharedDir}/rd-rend2/tr_plantskel.cpp"
	"${SharedDir}/rd-rend2/tr_plantsim.cpp"
	"${SharedDir}/rd-rend2/tr_plantcut.cpp"
	"${SharedDir}/rd-rend2/tr_fracture.cpp"
	"${SharedDir}/rd-rend2/tr_fracture_geom.h"
	"${SharedDir}/rd-rend2/tr_plantcut_mesh.h"
	"${SharedDir}/rd-rend2/tr_fogvolume.cpp"
	"${SharedDir}/rd-rend2/tr_liquid.cpp"
	"${SharedDir}/rd-rend2/tr_lightfield.cpp"
	"${SharedDir}/rd-rend2/tr_lightfield.h"
	"${SharedDir}/rd-rend2/tr_lightfield_format.h"
	"${SharedDir}/rd-rend2/tr_watersurface.cpp"
	"${SharedDir}/rd-rend2/tr_waterparticles.cpp"
	"${SharedDir}/rd-rend2/tr_volparticle.cpp"
	"${SharedDir}/rd-rend2/tr_particles.cpp"
	"${SharedDir}/rd-rend2/tr_fxupgrades.cpp"
	"${SharedDir}/rd-rend2/tr_spotlight.cpp"
	"${SharedDir}/rd-rend2/tr_lightcookie.cpp"
	"${SharedDir}/rd-rend2/tr_forwardplus.cpp"
	"${SharedDir}/rd-rend2/lightscene.cpp"
	"${SharedDir}/rd-rend2/tr_lightscene.cpp"
	"${SharedDir}/rd-rend2/tr_arealights.cpp"
	"${SharedDir}/rd-rend2/tr_ltcshadow.cpp"
	"${SharedDir}/rd-rend2/tr_ltcscreen.cpp"
	"${SharedDir}/rd-rend2/tr_rtbvh.cpp"
	"${SharedDir}/rd-rend2/tr_rtbvh.h"
	"${SharedDir}/rd-rend2/tr_rtscene.cpp"
	"${SharedDir}/rd-rend2/tr_skydiffuse.cpp"
	"${SharedDir}/rd-rend2/tr_rtshadows.cpp"
	"${SharedDir}/rd-rend2/tr_rtshadows.h"
	"${SharedDir}/rd-rend2/tr_ltc_data.h"
	"${SharedDir}/rd-rend2/tr_screenspace.cpp"
	"${SharedDir}/rd-rend2/tr_ssgi.cpp"
	"${SharedDir}/rd-rend2/tr_skinsss.cpp"
	"${SharedDir}/rd-rend2/tr_pom_silhouette.cpp"
	"${SharedDir}/rd-rend2/tr_pom.cpp"
	"${SharedDir}/rd-rend2/tr_ssdm.cpp"
	"${SharedDir}/rd-rend2/tr_rockedge.cpp"
	"${SharedDir}/rd-rend2/tr_ssr.cpp"
	"${SharedDir}/rd-rend2/tr_bakedlighting.cpp"
	"${SharedDir}/rd-rend2/tr_bakedlighting.h"
	"${SharedDir}/rd-rend2/tr_volumetric.cpp"
	"${SharedDir}/rd-rend2/tr_atmosphere.cpp"
	"${SharedDir}/rd-rend2/tr_clouds.cpp"
	"${SharedDir}/rd-rend2/tr_lightrecon.cpp"
	"${SharedDir}/rd-rend2/tr_lightrecon.h"
	"${SharedDir}/rd-rend2/tr_lightrecon_cvars.inc"
	"${SharedDir}/rd-rend2/tr_lightrecon_register.inc"
	"${SharedDir}/rd-rend2/tr_md3_instance.cpp"
	"${SharedDir}/rd-rend2/tr_backend.cpp"
	"${SharedDir}/rd-rend2/tr_glslhelper.cpp"
	"${SharedDir}/rd-rend2/tr_glslhelper.h"
	"${SharedDir}/rd-rend2/glslc/glslc_protocol.h"
	"${SharedDir}/rd-rend2/tr_bsp.cpp"
	"${SharedDir}/rd-rend2/tr_cache.cpp"
	"${SharedDir}/rd-rend2/tr_cache.h"
	"${SharedDir}/rd-rend2/tr_phong_crease.h"
	"${SharedDir}/rd-rend2/tr_cmds.cpp"
	"${SharedDir}/rd-rend2/tr_colorgrading.cpp"
	"${SharedDir}/rd-rend2/tr_cube_lut.h"
	"${SharedDir}/rd-rend2/tr_curve.cpp"
	"${SharedDir}/rd-rend2/tr_debug.cpp"
	"${SharedDir}/rd-rend2/tr_decals.cpp"
	"${SPDir}/rd-rend2/tr_draw.cpp"
	"${SharedDir}/rd-rend2/tr_extensions.cpp"
	"${SharedDir}/rd-rend2/tr_emissive.cpp"
	"${SharedDir}/rd-rend2/tr_context.cpp"
	"${SharedDir}/rd-rend2/tr_extramath.cpp"
	"${SharedDir}/rd-rend2/tr_extramath.h"
	"${SharedDir}/rd-rend2/tr_extratypes.h"
	"${SharedDir}/rd-rend2/tr_fbo.cpp"
	"${SharedDir}/rd-rend2/tr_fbo.h"
	"${SharedDir}/rd-rend2/tr_flares.cpp"
	"${SharedDir}/rd-rend2/tr_ghoul2.cpp"
	"${SharedDir}/rd-rend2/tr_glsl.cpp"
	"${SharedDir}/rd-rend2/tr_glsl_parse.cpp"
	"${SharedDir}/rd-rend2/tr_image.cpp"
	"${SharedDir}/rd-rend2/tr_image_stb.cpp"
	"${SharedDir}/rd-rend2/tr_jobs.cpp"
	"${SharedDir}/rd-rend2/tr_prefetch.cpp"
	"${SPDir}/rd-rend2/tr_init.cpp"
	"${SharedDir}/rd-rend2/tr_light.cpp"
	"${SharedDir}/rd-rend2/tr_local.h"
	"${SharedDir}/rd-rend2/tr_loadprofile.h"
	"${SharedDir}/rd-rend2/tr_main.cpp"
	"${SharedDir}/rd-rend2/tr_marks.cpp"
	"${SharedDir}/rd-rend2/tr_mesh.cpp"
	"${SharedDir}/rd-rend2/tr_model.cpp"
	"${SharedDir}/rd-rend2/tr_model_iqm.cpp"
	"${SharedDir}/rd-rend2/tr_postprocess.cpp"
	"${SharedDir}/rd-rend2/tr_postprocess.h"
	"${SharedDir}/rd-rend2/tr_pbr_contract.cpp"
	"${SharedDir}/rd-rend2/tr_pbr_contract.h"
	"${SharedDir}/rd-rend2/tr_scene.cpp"
	"${SharedDir}/rd-rend2/tr_shade.cpp"
	"${SharedDir}/rd-rend2/tr_shade_calc.cpp"
	"${SharedDir}/rd-rend2/tr_shader.cpp"
	"${SharedDir}/rd-rend2/tr_shadows.cpp"
	"${SharedDir}/rd-rend2/tr_skin.cpp"
	"${SharedDir}/rd-rend2/tr_sky.cpp"
	"${SharedDir}/rd-rend2/tr_smaa.h"
	"${SharedDir}/rd-rend2/tr_subs.cpp"
	"${SharedDir}/rd-rend2/tr_surface.cpp"
	"${SharedDir}/rd-rend2/tr_tangentspace.cpp"
	"${SharedDir}/rd-rend2/tr_vbo.cpp"
	"${SharedDir}/rd-rend2/tr_world.cpp"
	"${SharedDir}/rd-rend2/tr_weather.cpp"
	"${SharedDir}/rd-rend2/tr_weather.h")
source_group("renderer" FILES ${SPRend2Files})

file(GLOB SPRend2GLSLFiles "${SharedDir}/rd-rend2/glsl/*.glsl")
# Keep newly added shader libraries visible to already-configured build trees;
# the glob alone does not make CMake watch for new files.
list(APPEND SPRend2GLSLFiles
	"${SharedDir}/rd-rend2/glsl/smoke_shadow.glsl"
	"${SharedDir}/rd-rend2/glsl/ssdm.glsl"
	"${SharedDir}/rd-rend2/glsl/ssdm_geometry.glsl"
	"${SharedDir}/rd-rend2/glsl/ssdm_capture.glsl"
	"${SharedDir}/rd-rend2/glsl/weather_lighting.glsl"
	"${SharedDir}/rd-rend2/glsl/water_interaction_field.glsl"
	"${SharedDir}/rd-rend2/glsl/water_intersection.glsl"
	"${SharedDir}/rd-rend2/glsl/fplus_cluster.glsl"
	"${SharedDir}/rd-rend2/glsl/sprite_cull.glsl"
	"${SharedDir}/rd-rend2/glsl/rt_shadows.glsl"
	"${SharedDir}/rd-rend2/glsl/phong.glsl"
	"${SharedDir}/rd-rend2/glsl/phong_interface.glsl")
list(REMOVE_DUPLICATES SPRend2GLSLFiles)
source_group("renderer\\glsl" FILES ${SPRend2GLSLFiles})
set(SPRend2Files ${SPRend2Files} ${SPRend2GLSLFiles})

set(SPRend2MikktFiles
	"${SharedDir}/rd-rend2/MikkTSpace/mikktspace.h"
	"${SharedDir}/rd-rend2/MikkTSpace/mikktspace.c")
source_group("MikktSpace" FILES ${SPRend2MikktFiles})
set(SPRend2Files ${SPRend2Files} ${SPRend2MikktFiles})

set(SPRend2Ghoul2Files
	"${SPDir}/ghoul2/G2.h"
	"${SPDir}/ghoul2/ghoul2_gore.h")
source_group("ghoul2" FILES ${SPRend2Ghoul2Files})
set(SPRend2Files ${SPRend2Files} ${SPRend2Ghoul2Files})

set(SPRend2RdCommonFiles
	"${SPDir}/rd-common/mdx_format.h"
	"${SPDir}/rd-common/tr_common.h"
	"${SPDir}/rd-common/tr_font.cpp"
	"${SPDir}/rd-common/tr_font.h"
	"${SPDir}/rd-common/tr_image_load.cpp"
	"${SPDir}/rd-common/tr_image_jpg.cpp"
	"${SPDir}/rd-common/tr_image_tga.cpp"
	"${SPDir}/rd-common/tr_image_png.cpp"
	"${SPDir}/rd-common/tr_noise.cpp"
	"${SPDir}/rd-common/tr_public.h"
	"${SPDir}/rd-common/tr_types.h")
source_group("rd-common" FILES ${SPRend2RdCommonFiles})
set(SPRend2Files ${SPRend2Files} ${SPRend2RdCommonFiles})

set(SPRend2CommonFiles
	"${SPDir}/qcommon/matcomp.cpp"
	"${SPDir}/qcommon/q_shared.cpp"
	"${SharedCommonFiles}")
source_group("common" FILES ${SPRend2CommonFiles})
set(SPRend2Files ${SPRend2Files} ${SPRend2CommonFiles})

set(SPRend2CommonSafeFiles
	${SharedCommonSafeFiles}
	)
source_group("common/safe" FILES ${SPRend2CommonSafeFiles})
set(SPRend2Files ${SPRend2Files} ${SPRend2CommonSafeFiles})

# Transparently use either bundled or system libjpeg.
list(APPEND SPRend2IncludeDirectories ${JPEG_INCLUDE_DIR})
list(APPEND SPRend2Libraries          ${JPEG_LIBRARIES})

# Transparently use either bundled or system libpng.  Order is important --
# libpng used zlib, so it must come before it on the linker command line.
list(APPEND SPRend2IncludeDirectories ${PNG_INCLUDE_DIRS})
list(APPEND SPRend2Libraries          ${PNG_LIBRARIES})

# Transparently use either bundled or system zlib.
list(APPEND SPRend2IncludeDirectories ${ZLIB_INCLUDE_DIR})
list(APPEND SPRend2Libraries          ${ZLIB_LIBRARIES})

# Transparently use our bundled minizip.
list(APPEND SPRend2IncludeDirectories ${MINIZIP_INCLUDE_DIRS})
list(APPEND SPRend2Libraries          ${MINIZIP_LIBRARIES})

find_package(OpenGL REQUIRED)
include("${CMAKE_SOURCE_DIR}/cmake/RendererSDL2.cmake")
include("${CMAKE_SOURCE_DIR}/cmake/Rend2Glslc.cmake")
set(SPRend2IncludeDirectories ${SPRend2IncludeDirectories} ${OPENGL_INCLUDE_DIR})
set(SPRend2Libraries ${SPRend2Libraries} ${OPENGL_LIBRARIES})

source_group("renderer"
	FILES
	${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.h
	${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.cpp)
set(SPRend2Files
	${SPRend2Files}
	${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.h
	${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.cpp)

set(SPRend2IncludeDirectories ${SPRend2IncludeDirectories} ${OpenJKLibDir})

function(add_sp_renderer_project ProjectName Label EngineName InstallDir Component)
	add_library(${ProjectName} SHARED ${SPRend2Files})
	if(NOT MSVC)
		# remove "lib" prefix for .so/.dylib files
		set_target_properties(${ProjectName} PROPERTIES PREFIX "")
	endif()

	if(WIN32)
		install(TARGETS ${ProjectName}
			RUNTIME
			DESTINATION ${InstallDir}
			COMPONENT ${Component})
	else(WIN32)
		if(MakeApplicationBundles AND (BuildSPEngine OR BuildJK2SPEngine))
			install(TARGETS ${ProjectName}
				LIBRARY
				DESTINATION "${InstallDir}/${EngineName}.app/Contents/MacOS/"
				COMPONENT ${Component})
		else()
			install(TARGETS ${ProjectName}
				LIBRARY
				DESTINATION ${InstallDir}
				COMPONENT ${Component})
		endif()
	endif()

	set_target_properties(${ProjectName} PROPERTIES COMPILE_DEFINITIONS "${SPRend2Defines}")

	# Hide symbols not explicitly marked public.
	set_property(TARGET ${ProjectName} APPEND PROPERTY COMPILE_OPTIONS ${OPENJK_VISIBILITY_FLAGS})

	set_target_properties(${ProjectName} PROPERTIES INCLUDE_DIRECTORIES "${SPRend2IncludeDirectories}")
	set_target_properties(${ProjectName} PROPERTIES PROJECT_LABEL ${Label})

	target_link_libraries(${ProjectName} ${SPRend2Libraries} rend2_lightrecon_core rend2_yyjson)
	target_link_renderer_sdl2(${ProjectName})
	target_include_directories(${ProjectName} PRIVATE ${CMAKE_CURRENT_BINARY_DIR})

	add_rend2_glslc(${InstallDir} ${Component})
	if(TARGET rend2_glslc)
		add_dependencies(${ProjectName} rend2_glslc)
	endif()
endfunction(add_sp_renderer_project)

# Defines
set(SPRend2Defines ${SharedDefines} "RENDERER" "REND2_SP" "REND2_SP_GORE" "REND2_LOAD_PROFILE")

if(BuildSPRend2)
	add_sp_renderer_project(${SPRend2} "SP Rend2 Renderer" ${SPEngine} ${JKAInstallDir} ${JKASPClientComponent})
endif(BuildSPRend2)
if(BuildJK2SPRdRend2)
	set(SPRend2Defines ${SPRend2Defines} "JK2_MODE")
	add_sp_renderer_project(${JK2SPRend2Renderer} "JK2 SP Rend2 Renderer" ${JK2SPEngine} ${JK2InstallDir} ${JK2SPClientComponent})
endif(BuildJK2SPRdRend2)

# GLSL shader file generator
add_executable(compact_glsl_sp
	${SharedDir}/rd-rend2/glsl/compact.cpp
	${SharedDir}/rd-rend2/tr_allocator.cpp
	${SharedDir}/rd-rend2/tr_allocator.h
	${SharedDir}/rd-rend2/tr_glsl_parse.cpp)
target_compile_definitions(compact_glsl_sp PRIVATE "GLSL_BUILDTOOL" "NOMINMAX" "REND2_SP")
if (NOT WIN32 AND NOT APPLE)
	target_compile_definitions(compact_glsl_sp PRIVATE "ARCH_STRING=\"${Architecture}\"")
endif()
target_include_directories(compact_glsl_sp PRIVATE "${SPRend2IncludeDirectories}")
if (WIN32 OR APPLE)
set(SPRend2GLSLInputs)
foreach(shader IN LISTS SPRend2GLSLFiles)
	get_filename_component(shaderName "${shader}" NAME)
	list(APPEND SPRend2GLSLInputs "${shaderName}")
endforeach()
add_custom_command(
	OUTPUT
		${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.cpp
		${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.h
	COMMAND
		compact_glsl_sp
			${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.cpp
			${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.h
			${SPRend2GLSLInputs}
	WORKING_DIRECTORY
		${SharedDir}/rd-rend2/glsl
	DEPENDS
		compact_glsl_sp ${SPRend2GLSLFiles})
else()
add_custom_command(
	OUTPUT
		${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.cpp
		${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.h
	COMMAND
		${CMAKE_BINARY_DIR}/compact_glsl_sp
			${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.cpp
			${CMAKE_CURRENT_BINARY_DIR}/glsl_shaders.h
			${SPRend2GLSLFiles}
	DEPENDS
		compact_glsl_sp ${SPRend2GLSLFiles})
endif()
