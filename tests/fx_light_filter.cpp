#include "../code/cgame/FxLightFilter.h"
#include <cassert>

int main()
{
	using namespace FxLightFilter;
	Filter f;
	const auto owner = Normalize("Effects\\ENV//Small_Fire.EfX");
	assert(owner == "env/small_fire");
	f.Update("0", 0);
	assert(!f.Matches(owner.c_str()));
	f.Update("effects/env/small_fire_LOD.efx, env/small; small_fire", 1);
	assert(!f.Matches(owner.c_str()));
	f.Update("env/lava_flow2; ,\tEFFECTS\\Env\\Small_Fire.efx other/fire", 2);
	assert(f.Matches(owner.c_str()));
	assert(f.Matches("env/lava_flow2"));
	assert(f.Matches("other/fire"));
	assert(!f.Matches("env/small_fire_lod"));
	assert(!f.Matches("other/env/small_fire"));
	assert(!f.Matches("env/small_fire/child"));
	assert(!f.Matches(""));
	f.Update("", 3);
	assert(!f.Matches(owner.c_str()));
	f.Update((std::string(300, 'a') + ",env/small_fire").c_str(), 4);
	assert(f.Matches(owner.c_str()));
	f.Update("0", 5);
	assert(!f.Matches(owner.c_str()));
}
