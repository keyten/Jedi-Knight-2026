// Native bridge for the GPU regression: exercise the production CPU builder.
#include "../../shared/rd-rend2/tr_liquid_spatial.h"
#if defined(_WIN32)
#define TEST_EXPORT __declspec(dllexport)
#else
#define TEST_EXPORT
#endif
extern "C" TEST_EXPORT int BuildLiquidSpatial(const float (*mins)[4],
	const float (*maxs)[4], int count, liquidSpatialNode_t *nodes)
{
	return R_BuildLiquidSpatial(mins, maxs, count, nodes);
}
