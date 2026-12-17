# Vendored from https://github.com/ibireme/yyjson/tree/0.13.0/src (MIT).
add_library(rend2_yyjson STATIC yyjson.c)
set_target_properties(rend2_yyjson PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_include_directories(rend2_yyjson PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_definitions(rend2_yyjson PUBLIC
	YYJSON_READER_DEPTH_LIMIT=16 YYJSON_DISABLE_WRITER=1 YYJSON_DISABLE_FILE=1)
