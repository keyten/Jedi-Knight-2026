/*
 * Physical fracture of the breakables (r_fracture).
 *
 * The stock breakables (func_breakable, misc_model_breakable, func_glass)
 * vanish and throw generic chunk models. With r_fracture 1 cgame sends the
 * break through the optional extension GetRefFractureAPI instead, and the
 * renderer breaks the breakable's own geometry:
 *
 *   - Tessellation (tr_fracture_geom.h): the surfaces of the brush model / MD3
 *     are cut into Voronoi cells of seeds placed by the material: stone and
 *     concrete crumble toward the impact (seed density falls with distance),
 *     plaster into small flakes, wood into long splinters along the grain
 *     (cells of a space squeezed along the grain), glass panes into radial
 *     shards and concentric rings around the impact, metal and plastic into a
 *     few large pieces with a plastic dent at the impact.
 *   - Every fragment keeps its part of the original surfaces (shader, UV,
 *     normal, tangent) and gets the cut faces of its cell, textured inside at
 *     the texel density of the skin. Mass, centroid and the inertia tensor of
 *     the cell come from its polyhedron (density of the material).
 *   - Rigid body motion: gravity, air drag, ejection from the impulse of the
 *     blow (falls off with the distance to the impact, small pieces faster),
 *     spin from the impulse arm; contacts against the world from a box sweep
 *     (broad phase) and point traces of up to 10 hull points (narrow phase);
 *     impulses with the full inertia tensor, the restitution and Coulomb
 *     friction of the material; sphere contacts between fragments; sleeping.
 *     A sleeping fragment costs nothing; a later blast wakes and pushes it.
 *   - Drawing: one VBO / IBO per break (MD3 vertex layout), a runtime MD3
 *     model of the break whose surfaces are its shaders; every fragment is an
 *     entity of that model drawing only its own index ranges (the saber cut
 *     piece path of tr_mesh.cpp), so lighting, shadows, fog, cubemaps and
 *     dynamic lights are those of any MD3.
 *   - Impacts against the world are queued for cgame (bounce sounds).
 *
 * Off (r_fracture 0, r_fractureCompare 2, no world, no usable surface) the
 * event is refused and cgame keeps the stock chunks.
 */
#include "tr_local.h"
#include "tr_fracture_geom.h"
#include <vector>
#include <unordered_map>
#include <algorithm>

using fracgeom::V3;
using fracgeom::MakeV3;
using fracgeom::Dot;
using fracgeom::Cross;
using fracgeom::Length;
using fracgeom::Normalize;
using fracgeom::M3;

namespace
{

const int FRACTURE_MAX_BREAKS = 32;			// breaks with live fragments
const int FRACTURE_MAX_CELLS = 96;			// seeds of one break
const int FRACTURE_MAX_SOURCE_TRIS = 2048;	// a bigger breakable keeps the stock chunks
const int FRACTURE_CONTACT_POINTS = 10;
const float FRACTURE_STEP = 1.0f / 60.0f;
const int FRACTURE_MAX_STEPS = 4;
const float FRACTURE_SINK_TIME = 2.0f;
const float FRACTURE_SLEEP_TIME = 0.4f;
const int FRACTURE_MAX_IMPACTS = 64;

/*
=============================================================

Materials

=============================================================
*/

struct MaterialProps
{
	const char *name;
	float density;		// relative to water (mass of a fragment = volume * density)
	float restitution;
	float friction;		// Coulomb
	float pieces;		// cells of a 64-unit solid at r_fractureDetail 1
	float nearShare;			// share of the seeds packed around the impact
	float concentration;// exponent of the radius of a near seed (higher = closer)
	float grain;		// squeeze along the grain (< 1 = splinters), 1 = isotropic
	float dent;			// plastic dent depth / size (ductile)
	float speed;		// ejection speed of the fastest fragments, units/s
	float reach;		// distance (/ size) the blow carries
	float spin;			// max spin, rad/s
	float minPiece;		// smaller cells turn to dust (inradius, units)
	float drag;			// linear air drag, 1/s
};

const MaterialProps s_materials[FRACTURE_MAT_COUNT] = {
	//               dens  rest  fric  pcs  near conc grain dent  speed reach spin minp drag
	{ "auto",        2.4f, 0.20f, 0.70f, 20, 0.6f, 1.6f, 1.0f, 0.0f, 260, 0.35f, 14, 0.6f, 0.05f },
	{ "stone",       2.4f, 0.20f, 0.70f, 20, 0.6f, 1.6f, 1.0f, 0.0f, 260, 0.35f, 14, 0.6f, 0.05f },
	{ "concrete",    2.3f, 0.15f, 0.80f, 24, 0.5f, 1.3f, 1.0f, 0.0f, 220, 0.30f, 12, 0.6f, 0.05f },
	{ "plaster",     1.2f, 0.10f, 0.75f, 30, 0.7f, 1.8f, 1.0f, 0.0f, 200, 0.30f, 16, 0.4f, 0.20f },
	{ "wood",        0.6f, 0.35f, 0.50f, 12, 0.5f, 1.1f, 0.28f, 0.0f, 300, 0.45f, 18, 0.5f, 0.10f },
	{ "metal",       2.6f, 0.30f, 0.40f, 4, 0.5f, 0.8f, 1.0f, 0.12f, 200, 0.50f, 10, 1.0f, 0.03f },
	{ "glass",       2.5f, 0.12f, 0.30f, 0, 0.0f, 0.0f, 1.0f, 0.0f, 180, 0.25f, 20, 0.3f, 0.15f },
	{ "plastic",     1.1f, 0.45f, 0.45f, 5, 0.5f, 0.9f, 1.0f, 0.08f, 240, 0.50f, 14, 0.8f, 0.10f },
};

/*
=============================================================

Breaks and fragments

=============================================================
*/

struct Quat
{
	float x, y, z, w;
};
const Quat QUAT_IDENTITY = { 0.0f, 0.0f, 0.0f, 1.0f };

inline Quat Mul(Quat a, Quat b)
{
	Quat r;
	r.w = a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z;
	r.x = a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y;
	r.y = a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x;
	r.z = a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w;
	return r;
}

inline V3 Rotate(Quat q, V3 v)
{
	const V3 u = MakeV3(q.x, q.y, q.z);
	const V3 t = Cross(u, v) * 2.0f;
	return v + t * q.w + Cross(u, t);
}

inline Quat Normalized(Quat q)
{
	const float n = sqrtf(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
	if (n < 1e-9f)
		return QUAT_IDENTITY;
	const float s = 1.0f / n;
	Quat r = { q.x * s, q.y * s, q.z * s, q.w * s };
	return r;
}

inline Quat Integrate(Quat q, V3 w, float h)
{
	const float wl = Length(w);
	const float angle = wl * h;
	if (angle < 1e-7f)
		return q;
	const V3 axis = w * (1.0f / wl);
	const float s = sinf(0.5f * angle);
	Quat d = { axis.x * s, axis.y * s, axis.z * s, cosf(0.5f * angle) };
	return Normalized(Mul(d, q));
}

// R I R^T v for a rotation q and a rest-frame tensor
inline V3 ApplyWorldTensor(Quat q, const M3 &rest, V3 v)
{
	const Quat qi = { -q.x, -q.y, -q.z, q.w };
	return Rotate(q, fracgeom::Mul(rest, Rotate(qi, v)));
}

inline V3 FromVec(const float *v) { return MakeV3(v[0], v[1], v[2]); }

struct Rng
{
	uint32_t s;
	uint32_t Next()
	{
		s ^= s << 13;
		s ^= s >> 17;
		s ^= s << 5;
		return s;
	}
	float Uniform() { return (Next() & 0xffffff) * (1.0f / 16777216.0f); }
	float Range(float a, float b) { return a + (b - a) * Uniform(); }
	V3 Sphere()
	{
		const float z = Range(-1.0f, 1.0f);
		const float a = Range(0.0f, 2.0f * (float)M_PI);
		const float r = sqrtf(MAX(0.0f, 1.0f - z * z));
		return MakeV3(r * cosf(a), r * sinf(a), z);
	}
};

struct Break;

struct Fragment
{
	Break *brk;
	std::vector<srfVBOMDVMesh_t> surfaces;	// per shader surface, its range
	plantCutDraw_t draw;
	V3 restCentroid;		// rest world
	V3 x, v, w;				// centroid, velocity, angular velocity
	Quat q;					// rest -> world rotation about the centroid
	float mass, invMass;
	M3 invInertiaRest;		// rest frame, about the centroid
	float inradius, radius;
	std::vector<V3> points;	// contact points, rest offsets from the centroid
	float age;
	float lifetime;			// seconds before it sinks
	float stillTime;
	float lastImpact;
	bool asleep;
	bool sinking;
	int material;
};

struct Break
{
	int slot;
	qhandle_t hModel;
	model_t *model;
	mdvModel_t mdv;
	mdvFrame_t frame;
	std::vector<mdvSurface_t> mdvSurfaces;
	std::vector<int> shaderIndexes;
	std::vector<srfVBOMDVMesh_t> vboSurfaces;	// whole surfaces, unused for drawing
	VBO_t vbo;
	IBO_t ibo;
	bool uploaded;
	V3 center;				// model space origin (rest world)
	int entityNum;
	int material;
	std::vector<Fragment *> fragments;

	// pending upload
	std::vector<byte> vertexData;
	std::vector<glIndex_t> indexes;
	int numVerts;
};

struct BuildVertex
{
	V3 p, n;
	float st[2];
	float t[4];
};

} // namespace

static struct
{
	Break *breaks[FRACTURE_MAX_BREAKS];
	model_t *models[FRACTURE_MAX_BREAKS];	// pooled runtime models of this registration
	std::vector<Fragment *> fragments;		// oldest first
	int frame;
	int lastTime;
	uint32_t serial;
	refFractureImpact_t impacts[FRACTURE_MAX_IMPACTS];
	int numImpacts;
	// stats
	int lastCells, lastTris, lastDust;
	float lastMs;
	int breaksTotal, refused;
} s_fr;

/*
=============================================================

Enable

=============================================================
*/

bool R_FractureEnabled(void)
{
	return r_fracture && r_fracture->integer && !R_CompareOff(RC_FRACTURE) && tr.registered && tr.world;
}

/*
=============================================================

Breaks: GPU and model

=============================================================
*/

// a model of this registration (compares pointers only: a stale one is never read)
static bool ModelLive(const model_t *mod)
{
	if (!mod)
		return false;
	for (int i = 1; i < tr.numModels; ++i)
		if (tr.models[i] == mod)
			return true;
	return false;
}

static void DeleteBreakGL(Break *b)
{
	if (!b->uploaded)
		return;
	R_IssuePendingRenderCommands();
	if (b->vbo.vertexesVBO)
		qglDeleteBuffers(1, &b->vbo.vertexesVBO);
	if (b->ibo.indexesVBO)
		qglDeleteBuffers(1, &b->ibo.indexesVBO);
	if (glState.currentVBO == &b->vbo)
		glState.currentVBO = NULL;
	if (glState.currentIBO == &b->ibo)
		glState.currentIBO = NULL;
	b->vbo.vertexesVBO = 0;
	b->ibo.indexesVBO = 0;
	b->uploaded = false;
}

static void FreeBreak(Break *b, bool deleteGL)
{
	if (!b)
		return;
	for (Fragment *f : b->fragments)
	{
		auto it = std::find(s_fr.fragments.begin(), s_fr.fragments.end(), f);
		if (it != s_fr.fragments.end())
			s_fr.fragments.erase(it);
		delete f;
	}
	b->fragments.clear();
	if (deleteGL)
		DeleteBreakGL(b);
	if (b->model && b->slot >= 0 && s_fr.models[b->slot] == b->model && ModelLive(b->model))
	{
		// the pooled model draws nothing until its next break
		b->model->type = MOD_BAD;
		b->model->data.mdv[0] = NULL;
	}
	s_fr.breaks[b->slot] = NULL;
	delete b;
}

static void FreeFragment(Fragment *f)
{
	Break *b = f->brk;
	auto it = std::find(s_fr.fragments.begin(), s_fr.fragments.end(), f);
	if (it != s_fr.fragments.end())
		s_fr.fragments.erase(it);
	b->fragments.erase(std::remove(b->fragments.begin(), b->fragments.end(), f), b->fragments.end());
	delete f;
	if (b->fragments.empty())
		FreeBreak(b, true);
}

// a pooled runtime model for a break slot (tr.models of this registration)
static model_t *SlotModel(int slot)
{
	// still a model of this registration (R_FractureReset clears the pool on a
	// new map; compare pointers only, a stale one is never read)
	model_t *mod = s_fr.models[slot];
	if (!ModelLive(mod))
		mod = NULL;
	if (!mod)
	{
		mod = R_AllocModel();
		if (!mod)
			return NULL;
		Com_sprintf(mod->name, sizeof(mod->name), "*fracture%d", slot);
		mod->type = MOD_BAD;
		s_fr.models[slot] = mod;
	}
	return mod;
}

static void UploadBreak(Break *b)
{
	if (b->uploaded || b->indexes.empty())
		return;
	R_IssuePendingRenderCommands();
	qglGenBuffers(1, &b->vbo.vertexesVBO);
	qglGenBuffers(1, &b->ibo.indexesVBO);
	qglBindBuffer(GL_ARRAY_BUFFER, b->vbo.vertexesVBO);
	qglBufferData(GL_ARRAY_BUFFER, b->vertexData.size(), b->vertexData.data(), GL_STATIC_DRAW);
	qglBindBuffer(GL_ARRAY_BUFFER, 0);
	qglBindBuffer(GL_ELEMENT_ARRAY_BUFFER, b->ibo.indexesVBO);
	qglBufferData(GL_ELEMENT_ARRAY_BUFFER, b->indexes.size() * sizeof(glIndex_t), b->indexes.data(), GL_STATIC_DRAW);
	qglBindBuffer(GL_ELEMENT_ARRAY_BUFFER, 0);
	glState.currentVBO = NULL;
	glState.currentIBO = NULL;
	GL_CheckErrors();
	b->vbo.vertexesSize = b->vertexData.size();
	b->ibo.indexesSize = b->indexes.size() * sizeof(glIndex_t);
	b->uploaded = true;
	std::vector<byte>().swap(b->vertexData);
	std::vector<glIndex_t>().swap(b->indexes);
}

// the vertex layout of the MD3 VBO (tr_model.cpp): position, normal, texcoord,
// tangent; one colour, lightmap coordinate and light direction for all
static void BuildVertexBuffer(Break *b, const std::vector<BuildVertex> &verts)
{
	const int numVerts = (int)verts.size();
	const int stride = (int)(sizeof(vec3_t) + sizeof(uint32_t) + sizeof(vec2_t) + sizeof(uint32_t));
	const int tail = (int)(sizeof(vec4_t) + sizeof(vec2_t) + sizeof(uint32_t));
	b->vertexData.assign((size_t)numVerts * stride + tail, 0);
	for (int i = 0; i < numVerts; ++i)
	{
		const BuildVertex &v = verts[i];
		byte *p = b->vertexData.data() + (size_t)i * stride;
		vec3_t xyz = { v.p.x - b->center.x, v.p.y - b->center.y, v.p.z - b->center.z };
		vec3_t n = { v.n.x, v.n.y, v.n.z };
		vec4_t t = { v.t[0], v.t[1], v.t[2], v.t[3] };
		const uint32_t packedN = R_VboPackNormal(n);
		const uint32_t packedT = R_VboPackTangent(t);
		const vec2_t st = { v.st[0], v.st[1] };
		Com_Memcpy(p, xyz, sizeof(vec3_t)); p += sizeof(vec3_t);
		Com_Memcpy(p, &packedN, sizeof(uint32_t)); p += sizeof(uint32_t);
		Com_Memcpy(p, st, sizeof(vec2_t)); p += sizeof(vec2_t);
		Com_Memcpy(p, &packedT, sizeof(uint32_t));
	}
	const int ofsColor = numVerts * stride;
	const int ofsLMCoords = ofsColor + (int)sizeof(vec4_t);
	const int ofsLightDir = ofsLMCoords + (int)sizeof(vec2_t);
	const vec4_t color = { 1.0f, 1.0f, 1.0f, 1.0f };
	Com_Memcpy(b->vertexData.data() + ofsColor, color, sizeof(color));
	b->numVerts = numVerts;

	VBO_t *vbo = &b->vbo;
	Com_Memset(vbo, 0, sizeof(*vbo));
	vbo->offsets[ATTR_INDEX_POSITION] = 0;
	vbo->offsets[ATTR_INDEX_NORMAL] = (int)sizeof(vec3_t);
	vbo->offsets[ATTR_INDEX_TEXCOORD0] = (int)(sizeof(vec3_t) + sizeof(uint32_t));
	vbo->offsets[ATTR_INDEX_TANGENT] = (int)(sizeof(vec3_t) + sizeof(uint32_t) + sizeof(vec2_t));
	vbo->offsets[ATTR_INDEX_COLOR] = ofsColor;
	vbo->offsets[ATTR_INDEX_TEXCOORD1] = ofsLMCoords;
	vbo->offsets[ATTR_INDEX_TEXCOORD2] = ofsLMCoords;
	vbo->offsets[ATTR_INDEX_TEXCOORD3] = ofsLMCoords;
	vbo->offsets[ATTR_INDEX_TEXCOORD4] = ofsLMCoords;
	vbo->offsets[ATTR_INDEX_LIGHTDIRECTION] = ofsLightDir;

	vbo->strides[ATTR_INDEX_POSITION] = stride;
	vbo->strides[ATTR_INDEX_NORMAL] = stride;
	vbo->strides[ATTR_INDEX_TEXCOORD0] = stride;
	vbo->strides[ATTR_INDEX_TANGENT] = stride;
	vbo->strides[ATTR_INDEX_COLOR] = sizeof(vec4_t);
	vbo->strides[ATTR_INDEX_TEXCOORD1] = sizeof(vec2_t);
	vbo->strides[ATTR_INDEX_TEXCOORD2] = sizeof(vec2_t);
	vbo->strides[ATTR_INDEX_TEXCOORD3] = sizeof(vec2_t);
	vbo->strides[ATTR_INDEX_TEXCOORD4] = sizeof(vec2_t);
	vbo->strides[ATTR_INDEX_LIGHTDIRECTION] = sizeof(uint32_t);

	vbo->sizes[ATTR_INDEX_POSITION] = sizeof(vec3_t);
	vbo->sizes[ATTR_INDEX_NORMAL] = sizeof(uint32_t);
	vbo->sizes[ATTR_INDEX_TEXCOORD0] = sizeof(vec2_t);
	vbo->sizes[ATTR_INDEX_TANGENT] = sizeof(uint32_t);
	vbo->sizes[ATTR_INDEX_COLOR] = sizeof(vec4_t);
	vbo->sizes[ATTR_INDEX_TEXCOORD1] = sizeof(vec2_t);
	vbo->sizes[ATTR_INDEX_TEXCOORD2] = sizeof(vec2_t);
	vbo->sizes[ATTR_INDEX_TEXCOORD3] = sizeof(vec2_t);
	vbo->sizes[ATTR_INDEX_TEXCOORD4] = sizeof(vec2_t);
	vbo->sizes[ATTR_INDEX_LIGHTDIRECTION] = sizeof(uint32_t);

	vbo->stepRates[ATTR_INDEX_COLOR] = MAX_INSTANCES;
	vbo->stepRates[ATTR_INDEX_TEXCOORD1] = MAX_INSTANCES;
	vbo->stepRates[ATTR_INDEX_TEXCOORD2] = MAX_INSTANCES;
	vbo->stepRates[ATTR_INDEX_TEXCOORD3] = MAX_INSTANCES;
	vbo->stepRates[ATTR_INDEX_TEXCOORD4] = MAX_INSTANCES;
	vbo->stepRates[ATTR_INDEX_LIGHTDIRECTION] = MAX_INSTANCES;

	Com_Memset(&b->ibo, 0, sizeof(b->ibo));
}

/*
=============================================================

Source geometry

=============================================================
*/

struct Source
{
	std::vector<fracgeom::SrcTri> tris;
	std::vector<shader_t *> shaders;	// entity (grid / vertex lit) versions
	std::vector<float> area;			// per shader, world units^2
	std::vector<float> uvArea;			// per shader, uv units^2
	std::vector<int> semantic;			// per shader: Rend2Material type, -1 unknown
};

static int SourceShader(Source &src, shader_t *sh)
{
	for (size_t i = 0; i < src.shaders.size(); ++i)
		if (src.shaders[i] == sh)
			return (int)i;
	src.shaders.push_back(sh);
	src.area.push_back(0.0f);
	src.uvArea.push_back(0.0f);
	int semantic = -1;
	if (r_materialClassification && r_materialClassification->integer &&
		sh->surfaceMaterial.type != Rend2Material::Unknown && sh->surfaceMaterial.confidence >= 40)
		semantic = sh->surfaceMaterial.type;
	src.semantic.push_back(semantic);
	return (int)src.shaders.size() - 1;
}

static bool ShaderBreakable(const shader_t *sh)
{
	if (!sh || sh->isSky || sh->isPortal)
		return false;
	if (sh->surfaceFlags & (SURF_NODRAW | SURF_SKY))
		return false;
	if (sh->contentFlags & CONTENTS_FOG)
		return false;
	if (ShaderRequiresCPUDeforms(sh))
		return false;
	return true;
}

static bool WantsLightmap(const shader_t *sh)
{
	for (int i = 0; i < MAX_SHADER_STAGES; ++i)
	{
		const shaderStage_t *st = sh->stages[i];
		if (!st || !st->active)
			break;
		if (st->bundle[0].isLightmap || st->bundle[TB_LIGHTMAP].isLightmap)
			return true;
	}
	return false;
}

/*
=============
EntityShader: the version of a world shader for a moving fragment (lit from
the light grid). A shader text with a $lightmap stage has no lightmap there
and would draw full bright: its diffuse image as an implicit shader instead.
=============
*/
static shader_t *EntityShader(shader_t *world)
{
	shader_t *sh = R_FindShader(world->name, lightmapsNone, stylesDefault, qtrue);
	if (!sh || sh->defaultShader)
		return world;
	if (!WantsLightmap(sh))
		return sh;
	for (int i = 0; i < MAX_SHADER_STAGES; ++i)
	{
		const shaderStage_t *st = sh->stages[i];
		if (!st || !st->active)
			break;
		const image_t *img = st->bundle[TB_DIFFUSEMAP].image[0];
		if (st->bundle[0].isLightmap || !img || img == tr.whiteImage || st->glow)
			continue;
		char name[MAX_QPATH];
		COM_StripExtension(img->imgName, name, sizeof(name));
		shader_t *implicit = R_FindShader(name, lightmapsNone, stylesDefault, qtrue);
		if (implicit && !implicit->defaultShader && !WantsLightmap(implicit))
			return implicit;
		break;
	}
	return sh;
}

static void AddSourceTri(Source &src, const fracgeom::Vertex v[3], int shader)
{
	const V3 e1 = v[1].p - v[0].p;
	const V3 e2 = v[2].p - v[0].p;
	const float area = 0.5f * Length(Cross(e1, e2));
	if (area < 1e-4f)
		return;
	fracgeom::SrcTri t;
	t.v[0] = v[0];
	t.v[1] = v[1];
	t.v[2] = v[2];
	t.shader = shader;
	src.tris.push_back(t);
	const float du1 = v[1].st[0] - v[0].st[0], dv1 = v[1].st[1] - v[0].st[1];
	const float du2 = v[2].st[0] - v[0].st[0], dv2 = v[2].st[1] - v[0].st[1];
	src.area[shader] += area;
	src.uvArea[shader] += 0.5f * fabsf(du1 * dv2 - du2 * dv1);
}

struct Xform
{
	V3 origin;
	V3 axis[3];
	float scale;
	V3 Point(V3 p) const { return origin + axis[0] * (p.x * scale) + axis[1] * (p.y * scale) + axis[2] * (p.z * scale); }
	V3 Dir(V3 d) const { return axis[0] * d.x + axis[1] * d.y + axis[2] * d.z; }
};

static void GatherBrush(const model_t *mod, const Xform &xf, Source &src)
{
	const bmodel_t *bmodel = mod->data.bmodel;
	world_t *world = R_GetWorld(bmodel->worldIndex);
	if (!world)
		return;
	for (int i = 0; i < bmodel->numSurfaces; ++i)
	{
		const msurface_t *surf = world->surfaces + bmodel->firstSurface + i;
		if (!surf->data || !ShaderBreakable(surf->shader))
			continue;
		const surfaceType_t type = *surf->data;
		if (type != SF_FACE && type != SF_TRIANGLES && type != SF_GRID)
			continue;
		const srfBspSurface_t *bsp = (const srfBspSurface_t *)surf->data;
		if (!bsp->verts || !bsp->indexes || bsp->numIndexes < 3)
			continue;
		const int shader = SourceShader(src, EntityShader(surf->shader));
		for (int k = 0; k + 2 < bsp->numIndexes; k += 3)
		{
			fracgeom::Vertex v[3];
			bool ok = true;
			for (int c = 0; c < 3; ++c)
			{
				const int idx = bsp->indexes[k + c];
				if (idx < 0 || idx >= bsp->numVerts)
				{
					ok = false;
					break;
				}
				const srfVert_t &sv = bsp->verts[idx];
				v[c].p = xf.Point(FromVec(sv.xyz));
				v[c].n = Normalize(xf.Dir(FromVec(sv.normal)));
				v[c].st[0] = sv.st[0];
				v[c].st[1] = sv.st[1];
				const V3 t = xf.Dir(FromVec(sv.tangent));
				v[c].t[0] = t.x;
				v[c].t[1] = t.y;
				v[c].t[2] = t.z;
				v[c].t[3] = sv.tangent[3] < 0.0f ? -1.0f : 1.0f;
			}
			if (ok)
				AddSourceTri(src, v, shader);
		}
	}
}

static void GatherMesh(const model_t *mod, const Xform &xf, int skinNum, Source &src)
{
	const mdvModel_t *mdv = mod->data.mdv[0];
	if (!mdv || mdv->numFrames < 1)
		return;
	for (int s = 0; s < mdv->numSurfaces; ++s)
	{
		const mdvSurface_t *surf = &mdv->surfaces[s];
		shader_t *sh = surf->numShaderIndexes > 0 ?
			tr.shaders[surf->shaderIndexes[skinNum % surf->numShaderIndexes]] : tr.defaultShader;
		if (!ShaderBreakable(sh))
			continue;
		const int shader = SourceShader(src, sh);
		// frame 0
		for (int k = 0; k + 2 < surf->numIndexes; k += 3)
		{
			fracgeom::Vertex v[3];
			for (int c = 0; c < 3; ++c)
			{
				const int idx = surf->indexes[k + c];
				const mdvVertex_t &mv = surf->verts[idx];
				v[c].p = xf.Point(FromVec(mv.xyz));
				v[c].n = Normalize(xf.Dir(FromVec(mv.normal)));
				v[c].st[0] = surf->st[idx].st[0];
				v[c].st[1] = surf->st[idx].st[1];
				const V3 t = Normalize(xf.Dir(FromVec(mv.tangent)));
				const V3 bt = xf.Dir(FromVec(mv.bitangent));
				v[c].t[0] = t.x;
				v[c].t[1] = t.y;
				v[c].t[2] = t.z;
				v[c].t[3] = Dot(Cross(v[c].n, t), bt) < 0.0f ? -1.0f : 1.0f;
			}
			AddSourceTri(src, v, shader);
		}
	}
}

/*
=============================================================

Pieces of the solid: connected source triangles and their hull

=============================================================
*/

struct Piece
{
	std::vector<int> tris;
	V3 mins, maxs;
	std::vector<fracgeom::Plane> planes;	// hull planes, tag = index
	std::vector<bool> skinned;				// a source triangle lies on the plane
	fracgeom::Polyhedron hull;
	float volume;
};

static int FindRoot(std::vector<int> &parent, int i)
{
	while (parent[i] != i)
	{
		parent[i] = parent[parent[i]];
		i = parent[i];
	}
	return i;
}

static void SplitPieces(const Source &src, float weld, std::vector<Piece> &pieces)
{
	const int numTris = (int)src.tris.size();
	std::vector<int> parent(numTris);
	for (int i = 0; i < numTris; ++i)
		parent[i] = i;
	struct Key
	{
		int x, y, z;
		bool operator==(const Key &o) const { return x == o.x && y == o.y && z == o.z; }
	};
	struct KeyHash
	{
		size_t operator()(const Key &k) const { return (size_t)(k.x * 73856093) ^ (size_t)(k.y * 19349663) ^ (size_t)(k.z * 83492791); }
	};
	std::unordered_map<Key, int, KeyHash> owner;
	const float inv = 1.0f / weld;
	for (int t = 0; t < numTris; ++t)
	{
		for (int c = 0; c < 3; ++c)
		{
			const V3 p = src.tris[t].v[c].p;
			const Key k = { (int)floorf(p.x * inv + 0.5f), (int)floorf(p.y * inv + 0.5f), (int)floorf(p.z * inv + 0.5f) };
			auto it = owner.find(k);
			if (it == owner.end())
				owner[k] = t;
			else
			{
				const int a = FindRoot(parent, t), b = FindRoot(parent, it->second);
				if (a != b)
					parent[a] = b;
			}
		}
	}
	std::unordered_map<int, int> index;
	for (int t = 0; t < numTris; ++t)
	{
		const int r = FindRoot(parent, t);
		auto it = index.find(r);
		int p;
		if (it == index.end())
		{
			p = (int)pieces.size();
			index[r] = p;
			pieces.push_back(Piece());
			pieces[p].mins = MakeV3(1e30f, 1e30f, 1e30f);
			pieces[p].maxs = MakeV3(-1e30f, -1e30f, -1e30f);
		}
		else
			p = it->second;
		Piece &pc = pieces[p];
		pc.tris.push_back(t);
		for (int c = 0; c < 3; ++c)
		{
			const V3 v = src.tris[t].v[c].p;
			pc.mins = MakeV3(MIN(pc.mins.x, v.x), MIN(pc.mins.y, v.y), MIN(pc.mins.z, v.z));
			pc.maxs = MakeV3(MAX(pc.maxs.x, v.x), MAX(pc.maxs.y, v.y), MAX(pc.maxs.z, v.z));
		}
	}
}

// the hull of a piece: its triangle planes with the whole piece behind, in its box
static bool BuildHull(const Source &src, Piece &pc)
{
	const V3 size = pc.maxs - pc.mins;
	const float extent = MAX(size.x, MAX(size.y, size.z));
	const float tol = 0.05f + 0.002f * extent;
	// a flat piece (one-sided sheet) gets a thickness
	for (int i = 0; i < 3; ++i)
	{
		const float s = fracgeom::Comp(size, i);
		if (s < 1.0f)
		{
			const float grow = 0.5f * (1.0f - s);
			if (i == 0) { pc.mins.x -= grow; pc.maxs.x += grow; }
			if (i == 1) { pc.mins.y -= grow; pc.maxs.y += grow; }
			if (i == 2) { pc.mins.z -= grow; pc.maxs.z += grow; }
		}
	}
	for (int t : pc.tris)
	{
		const fracgeom::SrcTri &tri = src.tris[t];
		const V3 n = Cross(tri.v[1].p - tri.v[0].p, tri.v[2].p - tri.v[0].p);
		if (Length(n) < 1e-5f)
			continue;
		fracgeom::Plane pl;
		pl.n = Normalize(n);
		pl.d = Dot(pl.n, tri.v[0].p);
		bool dup = false;
		for (size_t k = 0; k < pc.planes.size(); ++k)
		{
			if (Dot(pc.planes[k].n, pl.n) > 0.9995f && fabsf(pc.planes[k].d - pl.d) < tol)
			{
				dup = true;
				break;
			}
		}
		if (dup)
			continue;
		bool behind = true;
		for (int u : pc.tris)
		{
			for (int c = 0; c < 3 && behind; ++c)
				if (fracgeom::Dist(pl, src.tris[u].v[c].p) > tol)
					behind = false;
			if (!behind)
				break;
		}
		if (!behind)
			continue;
		pc.planes.push_back(pl);
		pc.skinned.push_back(true);
	}
	// the box sides, tagged with a coincident hull plane when there is one
	const V3 axes[6] = { MakeV3(-1, 0, 0), MakeV3(1, 0, 0), MakeV3(0, -1, 0), MakeV3(0, 1, 0), MakeV3(0, 0, -1), MakeV3(0, 0, 1) };
	const float sideD[6] = { -pc.mins.x, pc.maxs.x, -pc.mins.y, pc.maxs.y, -pc.mins.z, pc.maxs.z };
	int tags[6];
	for (int s = 0; s < 6; ++s)
	{
		tags[s] = -1;
		for (size_t k = 0; k < pc.planes.size(); ++k)
		{
			if (Dot(pc.planes[k].n, axes[s]) > 0.9995f && fabsf(pc.planes[k].d - sideD[s]) < tol)
			{
				tags[s] = (int)k;
				break;
			}
		}
		if (tags[s] < 0)
		{
			fracgeom::Plane pl;
			pl.n = axes[s];
			pl.d = sideD[s];
			tags[s] = (int)pc.planes.size();
			pc.planes.push_back(pl);
			pc.skinned.push_back(false);
		}
	}
	// the diagonal sides of a 26-DOP around the vertices: without them a
	// rounded or uneven model (a rock, a barrel) keeps the empty corners of its
	// box, and the cells there become big slabs of interior caps
	{
		const float r2 = 0.70710678f, r3 = 0.57735027f;
		const V3 dirs[10] = {
			MakeV3(r2, r2, 0), MakeV3(r2, -r2, 0), MakeV3(r2, 0, r2), MakeV3(r2, 0, -r2), MakeV3(0, r2, r2), MakeV3(0, r2, -r2),
			MakeV3(r3, r3, r3), MakeV3(r3, r3, -r3), MakeV3(r3, -r3, r3), MakeV3(-r3, r3, r3) };
		for (int dIdx = 0; dIdx < 10; ++dIdx)
		{
			for (int sgn = -1; sgn <= 1; sgn += 2)
			{
				const V3 n = dirs[dIdx] * (float)sgn;
				float support = -1e30f;
				for (int t : pc.tris)
					for (int c = 0; c < 3; ++c)
						support = MAX(support, Dot(n, src.tris[t].v[c].p));
				bool dup = false;
				for (size_t k = 0; k < pc.planes.size() && !dup; ++k)
					dup = Dot(pc.planes[k].n, n) > 0.9995f && fabsf(pc.planes[k].d - support) < tol;
				if (dup)
					continue;
				fracgeom::Plane pl;
				pl.n = n;
				pl.d = support + 0.5f * tol;
				pc.planes.push_back(pl);
				pc.skinned.push_back(false);
			}
		}
	}
	pc.hull = fracgeom::Box(pc.mins, pc.maxs, tags);
	const float eps = 1e-3f * MAX(extent, 1.0f);
	for (size_t k = 0; k < pc.planes.size(); ++k)
	{
		bool isSide = false;
		for (int s = 0; s < 6; ++s)
			isSide |= tags[s] == (int)k;
		if (isSide)
			continue;
		if (!fracgeom::ClipPolyhedron(pc.hull, pc.planes[k], (int)k, eps))
			return false;
	}
	fracgeom::MassProps mp;
	if (!fracgeom::ComputeMass(pc.hull, mp))
		return false;
	pc.volume = mp.volume;
	return true;
}

static bool InsideHull(const Piece &pc, V3 p, float margin)
{
	for (const fracgeom::Plane &pl : pc.planes)
		if (fracgeom::Dist(pl, p) > -margin)
			return false;
	return true;
}

static V3 ClampToBox(V3 p, V3 mins, V3 maxs)
{
	return MakeV3(Com_Clamp(mins.x, maxs.x, p.x), Com_Clamp(mins.y, maxs.y, p.y), Com_Clamp(mins.z, maxs.z, p.z));
}

/*
=============================================================

Fracture patterns

=============================================================
*/

struct Pattern
{
	std::vector<V3> seeds;
	fracgeom::Squeeze squeeze;
	bool squeezed;
};

static void RandomInside(const Piece &pc, Rng &rng, V3 &out, bool &ok)
{
	ok = false;
	const V3 size = pc.maxs - pc.mins;
	const float margin = 0.02f * MAX(size.x, MAX(size.y, size.z));
	for (int tries = 0; tries < 24; ++tries)
	{
		const V3 p = MakeV3(rng.Range(pc.mins.x, pc.maxs.x), rng.Range(pc.mins.y, pc.maxs.y), rng.Range(pc.mins.z, pc.maxs.z));
		if (InsideHull(pc, p, margin))
		{
			out = p;
			ok = true;
			return;
		}
	}
}

// brittle and ductile solids: seeds packed around the impact, the rest spread
static void VolumePattern(const Piece &pc, const MaterialProps &mat, V3 impact, int count, Rng &rng, Pattern &pat)
{
	const V3 size = pc.maxs - pc.mins;
	const float extent = Length(size);
	const int nearCount = (int)(count * mat.nearShare + 0.5f);
	const V3 at = ClampToBox(impact, pc.mins, pc.maxs);
	for (int i = 0; i < count * 3 && (int)pat.seeds.size() < count; ++i)
	{
		V3 p;
		bool ok;
		if ((int)pat.seeds.size() < nearCount)
		{
			const float r = extent * 0.6f * powf(rng.Uniform(), mat.concentration);
			p = at + rng.Sphere() * r;
			ok = InsideHull(pc, p, 0.01f * extent);
		}
		else
			RandomInside(pc, rng, p, ok);
		if (ok)
			pat.seeds.push_back(p);
	}
}

// a pane: the thinnest axis is its normal; spokes from the impact crossed by
// rings growing outward (radial and concentric cracks)
static void GlassPattern(const Source &src, const Piece &pc, V3 impact, float detail, Rng &rng, Pattern &pat)
{
	// pane normal: area weighted normal of the skin, folded to one side
	V3 n = MakeV3(0, 0, 0);
	for (int t : pc.tris)
	{
		const fracgeom::SrcTri &tri = src.tris[t];
		V3 tn = Cross(tri.v[1].p - tri.v[0].p, tri.v[2].p - tri.v[0].p);
		if (Dot(tn, n) < 0.0f)
			tn = -tn;
		n = n + tn;
	}
	n = Normalize(n);
	const V3 u = Normalize(fabsf(n.z) < 0.9f ? Cross(n, MakeV3(0, 0, 1)) : Cross(n, MakeV3(1, 0, 0)));
	const V3 v = Cross(n, u);
	const V3 mid = (pc.mins + pc.maxs) * 0.5f;
	V3 at = ClampToBox(impact, pc.mins, pc.maxs);
	at = at - n * Dot(at - mid, n);	// onto the mid plane

	// how far the pane reaches from the impact
	float reach = 0.0f;
	for (int t : pc.tris)
		for (int c = 0; c < 3; ++c)
			reach = MAX(reach, Length(src.tris[t].v[c].p - at));
	if (reach < 1.0f)
		return;
	const int spokes = Com_Clamp(6, 16, (int)(9.0f * sqrtf(detail) + rng.Range(0.0f, 3.0f)));
	const float start = Com_Clamp(2.0f, 12.0f, reach * 0.06f);
	const float growth = 1.55f + 0.25f / MAX(detail, 0.25f);
	pat.seeds.push_back(at);
	const float base = rng.Range(0.0f, 2.0f * (float)M_PI);
	for (float r = start; r < reach * 1.15f && (int)pat.seeds.size() < FRACTURE_MAX_CELLS; r *= growth * rng.Range(0.9f, 1.1f))
	{
		for (int s = 0; s < spokes && (int)pat.seeds.size() < FRACTURE_MAX_CELLS; ++s)
		{
			const float a = base + (s + 0.5f + rng.Range(-0.3f, 0.3f)) * 2.0f * (float)M_PI / spokes;
			const float rr = r * rng.Range(0.85f, 1.15f);
			const V3 p = at + u * (cosf(a) * rr) + v * (sinf(a) * rr);
			if (InsideHull(pc, p, -0.5f) || InsideHull(pc, ClampToBox(p, pc.mins, pc.maxs), 0.0f))
				pat.seeds.push_back(ClampToBox(p, pc.mins, pc.maxs));
		}
	}
}

/*
=============================================================

Building a break

=============================================================
*/

struct CellOut
{
	fracgeom::Polyhedron poly;		// world space
	fracgeom::MassProps mass;
	std::vector<BuildVertex> verts;
	std::vector<int> tris;			// 3 per triangle, local indices
	std::vector<int> triShader;		// per triangle
};

static void Planar(V3 n, V3 &u, V3 &v)
{
	u = Normalize(fabsf(n.z) < 0.7f ? Cross(MakeV3(0, 0, 1), n) : Cross(MakeV3(1, 0, 0), n));
	v = Cross(n, u);
}

static void EmitPolygon(CellOut &cell, const std::vector<BuildVertex> &poly, int shader)
{
	if (poly.size() < 3)
		return;
	const int base = (int)cell.verts.size();
	cell.verts.insert(cell.verts.end(), poly.begin(), poly.end());
	for (size_t i = 1; i + 1 < poly.size(); ++i)
	{
		cell.tris.push_back(base);
		cell.tris.push_back(base + (int)i);
		cell.tris.push_back(base + (int)i + 1);
		cell.triShader.push_back(shader);
	}
}

static float DentFalloff(float d, float radius)
{
	if (d >= radius)
		return 0.0f;
	const float x = 1.0f - d / radius;
	return x * x * (3.0f - 2.0f * x);
}

static int ResolveMaterial(const refFractureEvent_t *ev, const Source &src)
{
	int mat = (ev->material > FRACTURE_MAT_AUTO && ev->material < FRACTURE_MAT_COUNT) ? ev->material : FRACTURE_MAT_AUTO;
	if (r_fractureMaterial->integer == 0 && mat != FRACTURE_MAT_AUTO)
		return mat;
	// the surface material of the skin (area weighted), when classified
	float best = 0.0f;
	int semantic = -1;
	for (size_t i = 0; i < src.shaders.size(); ++i)
	{
		if (src.semantic[i] >= 0 && src.area[i] > best)
		{
			best = src.area[i];
			semantic = src.semantic[i];
		}
	}
	int fromSurface = FRACTURE_MAT_AUTO;
	switch (semantic)
	{
	case Rend2Material::Rock:
	case Rend2Material::Gravel:
	case Rend2Material::Masonry:
		fromSurface = FRACTURE_MAT_STONE;
		break;
	case Rend2Material::Concrete:
		fromSurface = FRACTURE_MAT_CONCRETE;
		break;
	case Rend2Material::Plaster:
	case Rend2Material::Tile:
		fromSurface = FRACTURE_MAT_PLASTER;
		break;
	case Rend2Material::Wood:
	case Rend2Material::Bark:
		fromSurface = FRACTURE_MAT_WOOD;
		break;
	case Rend2Material::Metal:
	case Rend2Material::PaintedMetal:
	case Rend2Material::Electronics:
		fromSurface = FRACTURE_MAT_METAL;
		break;
	case Rend2Material::Glass:
	case Rend2Material::Ice:
		fromSurface = FRACTURE_MAT_GLASS;
		break;
	case Rend2Material::Plastic:
	case Rend2Material::Rubber:
		fromSurface = FRACTURE_MAT_PLASTIC;
		break;
	default:
		break;
	}
	if (fromSurface != FRACTURE_MAT_AUTO && r_fractureMaterial->integer)
		return fromSurface;
	return mat != FRACTURE_MAT_AUTO ? mat : FRACTURE_MAT_STONE;
}

// the cells of one piece, appended to cells
static void FracturePiece(const Source &src, const Piece &pc, const MaterialProps &mat, int matIndex,
	const refFractureEvent_t *ev, int count, Rng &rng, int interiorShader, float texelScale,
	std::vector<CellOut> &cells, int &dust)
{
	const V3 impact = FromVec(ev->impactPoint);
	Pattern pat;
	pat.squeezed = false;
	if (matIndex == FRACTURE_MAT_GLASS)
		GlassPattern(src, pc, impact, MAX(r_fractureDetail->value, 0.1f) * (ev->pieceScale > 0.0f ? ev->pieceScale : 1.0f), rng, pat);
	else
	{
		if (mat.grain < 0.999f)
		{
			// grain along the longest side of the piece
			const V3 size = pc.maxs - pc.mins;
			pat.squeeze.g = size.x >= size.y && size.x >= size.z ? MakeV3(1, 0, 0) : (size.y >= size.z ? MakeV3(0, 1, 0) : MakeV3(0, 0, 1));
			pat.squeeze.k = mat.grain;
			pat.squeezed = true;
		}
		VolumePattern(pc, mat, impact, count, rng, pat);
	}
	if (pat.seeds.empty())
		return;
	if (!pat.squeezed)
	{
		pat.squeeze.g = MakeV3(0, 0, 1);
		pat.squeeze.k = 1.0f;
	}
	const fracgeom::Squeeze &sq = pat.squeeze;

	// the Voronoi cells are cut in the squeezed space
	fracgeom::Polyhedron hull = pc.hull;
	std::vector<V3> seeds = pat.seeds;
	if (pat.squeezed)
	{
		for (fracgeom::Face &f : hull.faces)
			for (V3 &p : f.pts)
				p = sq.To(p);
		for (V3 &s : seeds)
			s = sq.To(s);
	}
	// the skin of the piece in the squeezed space (positions only)
	std::vector<fracgeom::SrcTri> skin;
	skin.reserve(pc.tris.size());
	for (int t : pc.tris)
	{
		fracgeom::SrcTri tri = src.tris[t];
		if (pat.squeezed)
			for (int c = 0; c < 3; ++c)
				tri.v[c].p = sq.To(tri.v[c].p);
		skin.push_back(tri);
	}
	const V3 size = pc.maxs - pc.mins;
	const float extent = MAX(1.0f, MAX(size.x, MAX(size.y, size.z)));
	const float eps = 1e-4f * extent;
	const float minPiece = MAX(mat.minPiece, 0.0f);

	// metal / plastic dent: the skin around the impact pushed along the blow
	const V3 dentDir = Normalize(FromVec(ev->impactDir));
	const float dentDepth = mat.dent * MIN(extent, 64.0f);
	const float dentRadius = 0.6f * extent;

	for (size_t i = 0; i < seeds.size(); ++i)
	{
		fracgeom::Polyhedron cellPoly;
		if (!fracgeom::VoronoiCell(hull, seeds, i, eps, cellPoly))
			continue;

		CellOut cell;
		// cut planes of the cell (squeezed space) for the skin
		std::vector<fracgeom::Plane> cuts;
		V3 cmins = MakeV3(1e30f, 1e30f, 1e30f), cmaxs = MakeV3(-1e30f, -1e30f, -1e30f);
		for (const fracgeom::Face &f : cellPoly.faces)
		{
			for (const V3 &p : f.pts)
			{
				cmins = MakeV3(MIN(cmins.x, p.x), MIN(cmins.y, p.y), MIN(cmins.z, p.z));
				cmaxs = MakeV3(MAX(cmaxs.x, p.x), MAX(cmaxs.y, p.y), MAX(cmaxs.z, p.z));
			}
			if (f.tag != fracgeom::FACE_CUT)
				continue;
			fracgeom::Plane pl;
			pl.n = Normalize(fracgeom::NewellNormal(f.pts));
			pl.d = Dot(pl.n, f.pts[0]);
			cuts.push_back(pl);
		}
		// world space polyhedron
		cell.poly = cellPoly;
		if (pat.squeezed)
			for (fracgeom::Face &f : cell.poly.faces)
				for (V3 &p : f.pts)
					p = sq.From(p);
		if (!fracgeom::ComputeMass(cell.poly, cell.mass) || cell.mass.inradius < minPiece)
		{
			++dust;
			continue;
		}

		// the skin clipped into the cell
		std::vector<fracgeom::Vertex> clipped;
		std::vector<BuildVertex> poly;
		const float pad = 2.0f * eps;
		for (const fracgeom::SrcTri &tri : skin)
		{
			V3 tmin = tri.v[0].p, tmax = tri.v[0].p;
			for (int c = 1; c < 3; ++c)
			{
				tmin = MakeV3(MIN(tmin.x, tri.v[c].p.x), MIN(tmin.y, tri.v[c].p.y), MIN(tmin.z, tri.v[c].p.z));
				tmax = MakeV3(MAX(tmax.x, tri.v[c].p.x), MAX(tmax.y, tri.v[c].p.y), MAX(tmax.z, tri.v[c].p.z));
			}
			if (tmin.x > cmaxs.x + pad || tmin.y > cmaxs.y + pad || tmin.z > cmaxs.z + pad ||
				tmax.x < cmins.x - pad || tmax.y < cmins.y - pad || tmax.z < cmins.z - pad)
				continue;
			fracgeom::ClipSkin(tri, cuts, eps, clipped);
			if (clipped.size() < 3)
				continue;
			poly.clear();
			for (const fracgeom::Vertex &cv : clipped)
			{
				BuildVertex bv;
				bv.p = pat.squeezed ? sq.From(cv.p) : cv.p;
				bv.n = Normalize(cv.n);
				bv.st[0] = cv.st[0];
				bv.st[1] = cv.st[1];
				const V3 t = Normalize(MakeV3(cv.t[0], cv.t[1], cv.t[2]));
				bv.t[0] = t.x;
				bv.t[1] = t.y;
				bv.t[2] = t.z;
				bv.t[3] = cv.t[3] < 0.0f ? -1.0f : 1.0f;
				poly.push_back(bv);
			}
			EmitPolygon(cell, poly, tri.shader);
		}
		// the inside: cut faces and the hull faces no skin covers
		for (const fracgeom::Face &f : cell.poly.faces)
		{
			const bool inside = f.tag == fracgeom::FACE_CUT ||
				(f.tag >= 0 && f.tag < (int)pc.skinned.size() && !pc.skinned[f.tag]);
			if (!inside)
				continue;
			const V3 n = Normalize(fracgeom::NewellNormal(f.pts));
			V3 u, v;
			Planar(n, u, v);
			poly.clear();
			for (const V3 &p : f.pts)
			{
				BuildVertex bv;
				bv.p = p;
				bv.n = n;
				bv.st[0] = Dot(p, u) / texelScale;
				bv.st[1] = Dot(p, v) / texelScale;
				bv.t[0] = u.x;
				bv.t[1] = u.y;
				bv.t[2] = u.z;
				bv.t[3] = Dot(Cross(n, u), v) < 0.0f ? -1.0f : 1.0f;
				poly.push_back(bv);
			}
			EmitPolygon(cell, poly, interiorShader);
		}
		if (cell.tris.empty())
		{
			++dust;
			continue;
		}
		if (dentDepth > 0.0f)
		{
			for (BuildVertex &bv : cell.verts)
				bv.p = bv.p + dentDir * (dentDepth * DentFalloff(Length(bv.p - impact), dentRadius));
		}
		cells.push_back(cell);
	}
}

static void ReportBreak(const char *why)
{
	++s_fr.refused;
	if (r_fractureDebug && r_fractureDebug->integer)
		ri.Printf(PRINT_ALL, "fracture: refused, %s\n", why);
}

static int FreeSlot(void)
{
	for (int i = 0; i < FRACTURE_MAX_BREAKS; ++i)
		if (!s_fr.breaks[i])
			return i;
	// the break whose newest fragment is oldest goes
	int victim = 0;
	float oldest = -1.0f;
	for (int i = 0; i < FRACTURE_MAX_BREAKS; ++i)
	{
		float youngest = 1e30f;
		for (const Fragment *f : s_fr.breaks[i]->fragments)
			youngest = MIN(youngest, f->age);
		if (youngest > oldest)
		{
			oldest = youngest;
			victim = i;
		}
	}
	FreeBreak(s_fr.breaks[victim], true);
	return victim;
}

static void WakeAround(V3 at, float radius, V3 dir, float speed)
{
	if (radius <= 0.0f)
		return;
	for (Fragment *f : s_fr.fragments)
	{
		if (f->sinking)
			continue;
		const V3 d = f->x - at;
		const float dist = Length(d);
		if (dist > radius)
			continue;
		const float fall = 1.0f - dist / radius;
		const V3 push = (dist > 1e-3f ? d * (1.0f / dist) : dir) * (speed * fall * fall);
		f->v = f->v + push;
		f->asleep = false;
		f->stillTime = 0.0f;
	}
}

/*
=============
RE_AddFractureEvent

GetRefFractureAPI: break a breakable now. qfalse: not taken, cgame throws the
stock chunks instead.
=============
*/
// r_fractureProp pane: a source built here instead of gathered from ev->model
static const Source *s_sourceOverride;

qboolean RE_AddFractureEvent(const refFractureEvent_t *ev)
{
	if (!ev || !R_FractureEnabled())
		return qfalse;
	for (int i = 0; i < 3; ++i)
	{
		if (Q_isnan(ev->origin[i]) || Q_isnan(ev->impactPoint[i]) || Q_isnan(ev->impactDir[i]) ||
			fabsf(ev->origin[i]) > 1e6f || fabsf(ev->impactPoint[i]) > 1e6f)
		{
			ReportBreak("bad numbers");
			return qfalse;
		}
	}
	const model_t *mod = s_sourceOverride ? NULL : R_GetModelByHandle(ev->model);
	if (!s_sourceOverride && (!mod || (mod->type != MOD_BRUSH && mod->type != MOD_MESH)))
	{
		ReportBreak("not a brush model or MD3");
		return qfalse;
	}
	const int startMs = ri.Milliseconds();

	Xform xf;
	xf.origin = FromVec(ev->origin);
	xf.scale = ev->scale > 0.0f ? ev->scale : 1.0f;
	bool axisOk = true;
	for (int i = 0; i < 3; ++i)
	{
		xf.axis[i] = FromVec(ev->axis[i]);
		axisOk &= Length(xf.axis[i]) > 0.5f;
	}
	if (!axisOk)
	{
		xf.axis[0] = MakeV3(1, 0, 0);
		xf.axis[1] = MakeV3(0, 1, 0);
		xf.axis[2] = MakeV3(0, 0, 1);
	}

	Source src;
	if (s_sourceOverride)
		src = *s_sourceOverride;
	else if (mod->type == MOD_BRUSH)
		GatherBrush(mod, xf, src);
	else
		GatherMesh(mod, xf, ev->skinNum, src);
	if (src.tris.empty())
	{
		ReportBreak("no surface to break");
		return qfalse;
	}
	if ((int)src.tris.size() > FRACTURE_MAX_SOURCE_TRIS)
	{
		ReportBreak("too many triangles");
		return qfalse;
	}

	const int matIndex = ResolveMaterial(ev, src);
	const MaterialProps &mat = s_materials[matIndex];

	// the inside of the material: the shader with the most skin; its texel density
	int interiorShader = 0;
	for (size_t i = 1; i < src.shaders.size(); ++i)
		if (src.area[i] > src.area[interiorShader])
			interiorShader = (int)i;
	float texelScale = 64.0f;	// world units per uv unit
	if (src.uvArea[interiorShader] > 1e-6f)
		texelScale = Com_Clamp(1.0f, 4096.0f, sqrtf(src.area[interiorShader] / src.uvArea[interiorShader]));

	std::vector<Piece> pieces;
	SplitPieces(src, 0.05f, pieces);
	float totalVolume = 0.0f;
	for (size_t i = 0; i < pieces.size(); )
	{
		if (!BuildHull(src, pieces[i]))
		{
			pieces.erase(pieces.begin() + i);
			continue;
		}
		totalVolume += pieces[i].volume;
		++i;
	}
	if (pieces.empty() || totalVolume <= 0.0f)
	{
		ReportBreak("no closed solid");
		return qfalse;
	}

	Rng rng;
	rng.s = (uint32_t)ev->seed * 2654435761u + (++s_fr.serial) * 40503u + 1u;
	if (!rng.s)
		rng.s = 1;
	const float size = cbrtf(totalVolume);
	const float detail = MAX(r_fractureDetail->value, 0.1f) * (ev->pieceScale > 0.0f ? ev->pieceScale : 1.0f);
	const int total = Com_Clamp(2, FRACTURE_MAX_CELLS,
		(int)(mat.pieces * detail * Com_Clamp(0.5f, 2.5f, powf(size / 64.0f, 0.6f)) + 0.5f));

	std::vector<CellOut> cells;
	int dust = 0;
	for (const Piece &pc : pieces)
	{
		const int count = MAX(1, (int)(total * pc.volume / totalVolume + 0.5f));
		FracturePiece(src, pc, mat, matIndex, ev, count, rng, interiorShader, texelScale, cells, dust);
	}
	if (cells.empty())
	{
		ReportBreak("every cell turned to dust");
		return qfalse;
	}

	// the break: its runtime model and buffers
	const int slot = FreeSlot();
	model_t *model = SlotModel(slot);
	if (!model)
	{
		ReportBreak("no model slot");
		return qfalse;
	}
	Break *b = new Break();
	b->slot = slot;
	b->model = model;
	b->hModel = model->index;
	b->uploaded = false;
	b->entityNum = ev->entityNum;
	b->material = matIndex;
	V3 mins = MakeV3(1e30f, 1e30f, 1e30f), maxs = MakeV3(-1e30f, -1e30f, -1e30f);
	for (const CellOut &c : cells)
		for (const BuildVertex &v : c.verts)
		{
			mins = MakeV3(MIN(mins.x, v.p.x), MIN(mins.y, v.p.y), MIN(mins.z, v.p.z));
			maxs = MakeV3(MAX(maxs.x, v.p.x), MAX(maxs.y, v.p.y), MAX(maxs.z, v.p.z));
		}
	b->center = (mins + maxs) * 0.5f;

	const int numShaders = (int)src.shaders.size();
	Com_Memset(&b->mdv, 0, sizeof(b->mdv));
	Com_Memset(&b->frame, 0, sizeof(b->frame));
	VectorSet(b->frame.bounds[0], mins.x - b->center.x, mins.y - b->center.y, mins.z - b->center.z);
	VectorSet(b->frame.bounds[1], maxs.x - b->center.x, maxs.y - b->center.y, maxs.z - b->center.z);
	VectorClear(b->frame.localOrigin);
	b->frame.radius = 0.5f * Length(maxs - mins);
	b->mdvSurfaces.resize(numShaders);
	b->shaderIndexes.resize(numShaders);
	b->vboSurfaces.resize(numShaders);
	for (int s = 0; s < numShaders; ++s)
	{
		mdvSurface_t &ms = b->mdvSurfaces[s];
		Com_Memset(&ms, 0, sizeof(ms));
		ms.surfaceType = SF_MDV;
		Com_sprintf(ms.name, sizeof(ms.name), "fracture%d", s);
		b->shaderIndexes[s] = src.shaders[s]->index;
		ms.numShaderIndexes = 1;
		ms.shaderIndexes = &b->shaderIndexes[s];
		ms.model = &b->mdv;
		Com_Memset(&b->vboSurfaces[s], 0, sizeof(srfVBOMDVMesh_t));
	}
	b->mdv.numFrames = 1;
	b->mdv.frames = &b->frame;
	b->mdv.numSurfaces = numShaders;
	b->mdv.surfaces = b->mdvSurfaces.data();
	b->mdv.numVBOSurfaces = numShaders;
	b->mdv.vboSurfaces = b->vboSurfaces.data();

	// vertices of all cells, indices sorted by fragment then shader
	std::vector<BuildVertex> verts;
	int numTris = 0;
	float meanMass = 0.0f;
	for (const CellOut &c : cells)
		meanMass += c.mass.volume * mat.density;
	meanMass /= (float)cells.size();

	const V3 impact = FromVec(ev->impactPoint);
	V3 dir = FromVec(ev->impactDir);
	if (Length(dir) < 0.5f)
		dir = MakeV3(0, 0, 1);
	dir = Normalize(dir);
	const bool explosive = (ev->flags & FRACTURE_F_EXPLOSIVE) != 0;
	const float speed = (ev->impactSpeed > 0.0f ? ev->impactSpeed : mat.speed) * (explosive ? 1.6f : 1.0f);
	const float reach = MAX(8.0f, mat.reach * size * (explosive ? 2.0f : 1.0f));
	const float lifetime = MAX(r_fractureLifetime->value, 0.0f);

	for (CellOut &c : cells)
	{
		Fragment *f = new Fragment();
		f->brk = b;
		f->material = matIndex;
		f->surfaces.resize(numShaders);
		const int base = (int)verts.size();
		verts.insert(verts.end(), c.verts.begin(), c.verts.end());
		for (int s = 0; s < numShaders; ++s)
		{
			srfVBOMDVMesh_t &srf = f->surfaces[s];
			Com_Memset(&srf, 0, sizeof(srf));
			const int first = (int)b->indexes.size();
			glIndex_t lo = ~0u, hi = 0;
			for (size_t t = 0; t < c.triShader.size(); ++t)
			{
				if (c.triShader[t] != s)
					continue;
				for (int k = 0; k < 3; ++k)
				{
					const glIndex_t idx = (glIndex_t)(base + c.tris[t * 3 + k]);
					b->indexes.push_back(idx);
					lo = MIN(lo, idx);
					hi = MAX(hi, idx);
				}
				++numTris;
			}
			const int count = (int)b->indexes.size() - first;
			if (!count)
				continue;
			srf.surfaceType = SF_VBO_MDVMESH;
			srf.mdvModel = &b->mdv;
			srf.mdvSurface = &b->mdvSurfaces[s];
			srf.vbo = &b->vbo;
			srf.ibo = &b->ibo;
			srf.indexOffset = first;
			srf.numIndexes = count;
			srf.minIndex = lo;
			srf.maxIndex = hi;
			srf.numVerts = (int)(hi - lo + 1);
		}
		f->draw.numSurfaces = numShaders;
		f->draw.surfaces = f->surfaces.data();

		// rigid body
		const fracgeom::MassProps &mp = c.mass;
		f->restCentroid = mp.centroid;
		f->x = mp.centroid;
		f->q = QUAT_IDENTITY;
		f->mass = MAX(mp.volume * mat.density, 1e-3f);
		f->invMass = 1.0f / f->mass;
		M3 inertia = mp.inertia;
		for (int r = 0; r < 3; ++r)
			for (int k = 0; k < 3; ++k)
				inertia.m[r][k] *= mat.density;
		// a sliver's tensor is nearly singular: keep a floor
		const float floorI = 0.02f * f->mass * mp.radius * mp.radius;
		for (int r = 0; r < 3; ++r)
			inertia.m[r][r] = MAX(inertia.m[r][r], floorI);
		if (!fracgeom::Inverse(inertia, f->invInertiaRest))
		{
			f->invInertiaRest = fracgeom::Zero3();
			const float inv = 1.0f / MAX(floorI, 1e-3f);
			for (int r = 0; r < 3; ++r)
				f->invInertiaRest.m[r][r] = inv;
		}
		f->inradius = mp.inradius;
		f->radius = mp.radius;
		std::vector<V3> hullVerts;
		fracgeom::Vertices(c.poly, 0.01f, hullVerts);
		std::vector<V3> pts;
		fracgeom::ContactPoints(hullVerts, mp.centroid, FRACTURE_CONTACT_POINTS, pts);
		for (const V3 &p : pts)
			f->points.push_back(p - mp.centroid);

		// ejection: the blow's impulse falls off with the distance to the impact
		const V3 away = mp.centroid - impact;
		const float dist = Length(away);
		const V3 radial = dist > 1e-3f ? away * (1.0f / dist) : dir;
		const float fall = 1.0f / (1.0f + (dist / reach) * (dist / reach));
		const float massFactor = Com_Clamp(0.6f, 1.6f, powf(meanMass / f->mass, 0.2f));
		V3 vel;
		if (explosive)
			vel = radial * (speed * fall) + dir * (0.25f * speed * fall);
		else
			vel = dir * (speed * (0.15f + 0.85f * fall)) + radial * (0.35f * speed * fall);
		vel = vel * massFactor + rng.Sphere() * (0.08f * speed * fall);
		f->v = vel;
		// spin: the impulse pushes at the side of the fragment toward the impact
		const V3 arm = (dist > 1e-3f ? (impact - mp.centroid) * (1.0f / dist) : -dir) * mp.inradius;
		const V3 J = vel * f->mass;
		V3 w = fracgeom::Mul(f->invInertiaRest, Cross(arm, J)) * 0.5f + rng.Sphere() * (0.25f * mat.spin * fall);
		const float wl = Length(w);
		if (wl > mat.spin)
			w = w * (mat.spin / wl);
		f->w = w;

		f->age = 0.0f;
		// crumbs go sooner
		f->lifetime = mp.volume < 8.0f ? MIN(lifetime, 6.0f) : lifetime;
		f->stillTime = 0.0f;
		f->lastImpact = -1.0f;
		f->asleep = false;
		f->sinking = false;
		b->fragments.push_back(f);
	}
	BuildVertexBuffer(b, verts);

	// the pooled model is this break's MD3
	model->type = MOD_MESH;
	model->numLods = 1;
	for (int l = 0; l < MD3_MAX_LODS; ++l)
		model->data.mdv[l] = l == 0 ? &b->mdv : NULL;
	model->dataSize = (int)(verts.size() * sizeof(BuildVertex));
	s_fr.breaks[slot] = b;

	// a blast moves the debris of earlier breaks
	WakeAround(impact, explosive ? MAX(ev->blastRadius, reach * 2.0f) : 0.5f * reach, dir, 0.5f * speed);
	for (Fragment *f : b->fragments)
		s_fr.fragments.push_back(f);

	// the budget: resting fragments of old breaks go first
	const int budget = MAX(r_fractureMaxPieces->integer, 1);
	while ((int)s_fr.fragments.size() > budget)
	{
		Fragment *victim = NULL;
		for (Fragment *f : s_fr.fragments)
			if (f->brk != b && (f->asleep || f->sinking))
			{
				victim = f;
				break;
			}
		if (!victim)
			victim = s_fr.fragments.front();
		if (victim->brk == b && b->fragments.size() == 1)
			break;
		FreeFragment(victim);
	}

	s_fr.lastCells = (int)cells.size();
	s_fr.lastTris = numTris;
	s_fr.lastDust = dust;
	s_fr.lastMs = (float)(ri.Milliseconds() - startMs);
	++s_fr.breaksTotal;
	if (r_fractureDebug->integer)
		ri.Printf(PRINT_ALL, "fracture: %s, %d source tris in %d pieces -> %d fragments (%d dust), %d tris, %.0f ms\n",
			mat.name, (int)src.tris.size(), (int)pieces.size(), (int)cells.size(), dust, numTris, s_fr.lastMs);
	return qtrue;
}

/*
=============================================================

Simulation

=============================================================
*/

static void Trace(trace_t *tr_, V3 start, V3 end, float r)
{
	vec3_t s = { start.x, start.y, start.z };
	vec3_t e = { end.x, end.y, end.z };
	vec3_t mins = { -r, -r, -r };
	vec3_t maxs = { r, r, r };
	Com_Memset(tr_, 0, sizeof(*tr_));
#ifdef REND2_SP
	ri.SV_Trace(tr_, s, mins, maxs, e, ENTITYNUM_NONE, CONTENTS_SOLID, G2_NOCOLLIDE, 0);
#else
	ri.CM_BoxTrace(tr_, s, e, mins, maxs, 0, CONTENTS_SOLID, 0);
#endif
}

static void ReportImpact(const Fragment &f, V3 at, float speed)
{
	refFractureImpact_t &im = s_fr.impacts[s_fr.numImpacts % FRACTURE_MAX_IMPACTS];
	VectorSet(im.origin, at.x, at.y, at.z);
	im.speed = speed;
	im.mass = f.mass;
	im.material = f.material;
	im.entityNum = f.brk->entityNum;
	++s_fr.numImpacts;
}

struct Contact
{
	V3 p;		// world
	V3 n;
	float depth;
};

static void ResolveContact(Fragment &f, const MaterialProps &mat, const Contact &c, float h, float now, float &impactSpeed)
{
	const V3 r = c.p - f.x;
	const V3 vp = f.v + Cross(f.w, r);
	const float vn = Dot(vp, c.n);
	if (vn >= 0.0f)
		return;
	impactSpeed = MAX(impactSpeed, -vn);
	// restitution goes for slow contacts (no endless jitter)
	const float e = -vn > 60.0f ? mat.restitution : 0.0f;
	const V3 rn = Cross(r, c.n);
	const float k = f.invMass + Dot(Cross(ApplyWorldTensor(f.q, f.invInertiaRest, rn), r), c.n);
	if (k <= 1e-9f)
		return;
	const float jn = -(1.0f + e) * vn / k;
	V3 J = c.n * jn;
	// Coulomb friction
	const V3 vt = vp - c.n * vn;
	const float vtl = Length(vt);
	if (vtl > 1e-4f)
	{
		const V3 t = vt * (1.0f / vtl);
		const V3 rt = Cross(r, t);
		const float kt = f.invMass + Dot(Cross(ApplyWorldTensor(f.q, f.invInertiaRest, rt), r), t);
		if (kt > 1e-9f)
		{
			const float jt = MIN(vtl / kt, mat.friction * jn);
			J = J - t * jt;
		}
	}
	f.v = f.v + J * f.invMass;
	f.w = f.w + ApplyWorldTensor(f.q, f.invInertiaRest, Cross(r, J));
	(void)h;
	(void)now;
}

static void StepFragment(Fragment &f, float h, float now, float gravity)
{
	const MaterialProps &mat = s_materials[f.material];
	f.v = f.v + MakeV3(0.0f, 0.0f, -gravity * h);
	f.v = f.v * expf(-mat.drag * h);
	f.w = f.w * expf(-0.1f * h);

	V3 x1 = f.x + f.v * h;
	Quat q1 = Integrate(f.q, f.w, h);

	// broad phase: the bounding box of the fragment swept
	trace_t tr_;
	Trace(&tr_, f.x, x1, f.radius);
	if (!tr_.startsolid && !tr_.allsolid && tr_.fraction >= 1.0f)
	{
		f.x = x1;
		f.q = q1;
		f.stillTime = 0.0f;
		return;
	}

	// narrow phase: hull points from where they were to where they go
	Contact contacts[FRACTURE_CONTACT_POINTS];
	int numContacts = 0;
	float deepest = 0.0f;
	V3 push = MakeV3(0, 0, 0);
	for (const V3 &rp : f.points)
	{
		const V3 p0 = f.x + Rotate(f.q, rp);
		const V3 p1 = x1 + Rotate(q1, rp);
		trace_t pt;
		Trace(&pt, p0, p1, 0.0f);
		if (pt.allsolid)
			continue;
		if (pt.startsolid)
		{
			// already inside: back out along the way it came, from the centre
			Trace(&pt, x1, p1, 0.0f);
			if (pt.allsolid || pt.fraction >= 1.0f)
				continue;
		}
		else if (pt.fraction >= 1.0f)
			continue;
		const V3 n = FromVec(pt.plane.normal);
		const V3 hit = FromVec(pt.endpos);
		const float depth = Dot(hit - p1, n);
		if (numContacts < FRACTURE_CONTACT_POINTS)
		{
			contacts[numContacts].p = p1;
			contacts[numContacts].n = n;
			contacts[numContacts].depth = MAX(depth, 0.0f);
			++numContacts;
		}
		if (depth > deepest)
		{
			deepest = depth;
			push = n * depth;
		}
	}
	if (numContacts == 0)
	{
		f.x = x1;
		f.q = q1;
		return;
	}
	// out of the solid, then the impulses at the new place
	x1 = x1 + push + MakeV3(0.0f, 0.0f, 0.0f);
	f.x = x1;
	f.q = q1;
	float impactSpeed = 0.0f;
	for (int it = 0; it < 2; ++it)
		for (int i = 0; i < numContacts; ++i)
		{
			Contact c = contacts[i];
			c.p = c.p + push;
			ResolveContact(f, mat, c, h, now, impactSpeed);
		}
	// rolling resistance on the ground
	f.w = f.w * expf(-2.5f * h);
	// resting contact: the point impulses leave a jitter of a few units/s
	// (one point at a time); a slow body on the ground loses it quickly
	if (Dot(f.v, f.v) < 400.0f && Dot(f.w, f.w) < 4.0f)
	{
		const float settle = expf(-8.0f * h);
		f.v = f.v * settle;
		f.w = f.w * settle;
	}
	if (impactSpeed > 70.0f && now - f.lastImpact > 0.15f)
	{
		f.lastImpact = now;
		ReportImpact(f, contacts[0].p, impactSpeed);
	}
	// sleep: still while touching
	if (Dot(f.v, f.v) < 36.0f && Dot(f.w, f.w) < 0.5f)
	{
		f.stillTime += h;
		if (f.stillTime > FRACTURE_SLEEP_TIME)
		{
			f.asleep = true;
			f.v = MakeV3(0, 0, 0);
			f.w = MakeV3(0, 0, 0);
		}
	}
	else if (Dot(f.v, f.v) >= 400.0f || Dot(f.w, f.w) >= 4.0f)
		f.stillTime = 0.0f;	// a small contact jitter only holds the count
}

// spheres of the fragments push each other apart
static void CollideFragments(float h)
{
	const size_t n = s_fr.fragments.size();
	for (size_t i = 0; i < n; ++i)
	{
		Fragment &a = *s_fr.fragments[i];
		if (a.sinking)
			continue;
		for (size_t j = i + 1; j < n; ++j)
		{
			Fragment &b = *s_fr.fragments[j];
			if (b.sinking || (a.asleep && b.asleep))
				continue;
			const float ra = MAX(a.inradius, 0.5f), rb = MAX(b.inradius, 0.5f);
			const V3 d = b.x - a.x;
			const float dist2 = Dot(d, d);
			const float rr = ra + rb;
			if (dist2 >= rr * rr || dist2 < 1e-8f)
				continue;
			const float dist = sqrtf(dist2);
			const V3 n = d * (1.0f / dist);
			// a soft push (slop, a fifth per step): a full one every step fights
			// the ground contacts and keeps a resting pile trembling
			const float pen = MAX(rr - dist - 0.5f, 0.0f) * 0.2f;
			const float wa = a.asleep ? 0.0f : a.invMass, wb = b.asleep ? 0.0f : b.invMass;
			const float wsum = wa + wb;
			if (wsum <= 0.0f)
				continue;
			a.x = a.x - n * (pen * wa / wsum);
			b.x = b.x + n * (pen * wb / wsum);
			const float vn = Dot(b.v - a.v, n);
			if (vn < 0.0f)
			{
				const float e = 0.5f * (s_materials[a.material].restitution + s_materials[b.material].restitution);
				const float j = -(1.0f + e) * vn / wsum;
				a.v = a.v - n * (j * wa);
				b.v = b.v + n * (j * wb);
				// a hard knock wakes a sleeper
				if (-vn > 40.0f)
				{
					a.asleep = b.asleep = false;
					a.stillTime = b.stillTime = 0.0f;
				}
			}
		}
	}
	(void)h;
}

static void StepAll(float dt, float now)
{
	const int steps = MIN(FRACTURE_MAX_STEPS, MAX(1, (int)ceilf(dt / FRACTURE_STEP - 1e-3f)));
	const float h = MIN(dt, FRACTURE_STEP * FRACTURE_MAX_STEPS) / steps;
	float gravity = 800.0f;
	const char *g = ri.Cvar_VariableString("g_gravity");
	if (g && g[0])
		gravity = MAX(0.0f, (float)atof(g));
	for (int s = 0; s < steps; ++s)
	{
		const float t = now - (steps - 1 - s) * h;
		for (Fragment *f : s_fr.fragments)
		{
			if (f->sinking)
			{
				f->x.z -= 10.0f * h;
				continue;
			}
			if (!f->asleep)
				StepFragment(*f, h, t, gravity);
		}
		if (r_fractureSelfCollision->integer)
			CollideFragments(h);
	}
	for (size_t i = 0; i < s_fr.fragments.size(); )
	{
		Fragment *f = s_fr.fragments[i];
		f->age += dt;
		// fell out of the map (a shaft into the void): nothing left to see
		if (tr.world && f->x.z < tr.world->bmodels[0].bounds[0][2] - 64.0f)
		{
			FreeFragment(f);
			continue;
		}
		if (!f->sinking && f->age > f->lifetime && (f->asleep || f->age > f->lifetime + 10.0f))
			f->sinking = true;
		if (f->sinking && f->age > f->lifetime + FRACTURE_SINK_TIME + (f->asleep ? 0.0f : 10.0f))
		{
			FreeFragment(f);
			continue;
		}
		++i;
	}
}

static void AddFragmentEntity(const Fragment &f)
{
	const Break &b = *f.brk;
	if (!b.uploaded)
		return;
	refEntity_t e;
	Com_Memset(&e, 0, sizeof(e));
	e.reType = RT_MODEL;
	e.hModel = b.hModel;
	// world = R (p - c0) + x for rest p; model space is rest - center
	const V3 origin = f.x + Rotate(f.q, b.center - f.restCentroid);
	VectorSet(e.origin, origin.x, origin.y, origin.z);
	VectorCopy(e.origin, e.oldorigin);
	const V3 ax[3] = { Rotate(f.q, MakeV3(1, 0, 0)), Rotate(f.q, MakeV3(0, 1, 0)), Rotate(f.q, MakeV3(0, 0, 1)) };
	for (int i = 0; i < 3; ++i)
		VectorSet(e.axis[i], ax[i].x, ax[i].y, ax[i].z);
	VectorSet(e.lightingOrigin, f.x.x, f.x.y, f.x.z);
	e.renderfx = RF_LIGHTING_ORIGIN;
	e.shaderRGBA[0] = e.shaderRGBA[1] = e.shaderRGBA[2] = e.shaderRGBA[3] = 255;
	e.modelScale[0] = e.modelScale[1] = e.modelScale[2] = 1.0f;
	trRefEntity_t *ent = R_AddSceneEntity(&e);
	if (!ent)
		return;
	ent->plantCutDraw = &f.draw;
	ent->plantCutDebris = qtrue;
}

/*
=============
R_FractureBeginScene

RE_RenderScene of a world scene: once per frame the fragments move; every
world scene draws them
=============
*/
/*
=============
Test prop (captures and tests): a model placed on the floor in front of the
camera, drawn whole until it is broken.

r_fractureProp <model or *N> [material] [distance]  place it
r_fractureProp break                               break it (blow from the camera)
r_fractureProp clear                               remove it
r_fractureProp pane [shader] [width] [height]      a glass pane (box, 2 units thick)
=============
*/
static struct
{
	bool active;
	qhandle_t model;
	vec3_t origin;
	V3 center;		// world centre of the placed model
	float radius;
	int material;
	bool pane;		// a box built here; model unused
	qhandle_t shader;
	V3 half;		// pane half extents, world axes
} s_prop;

// the six faces of the pane box: outward normal axis, sign
static void PaneFace(int face, V3 corner[4], V3 &n, V3 &u)
{
	const int axis = face >> 1;
	const float sgn = (face & 1) ? -1.0f : 1.0f;
	const int a1 = (axis + 1) % 3, a2 = (axis + 2) % 3;
	V3 e[3] = { MakeV3(1, 0, 0), MakeV3(0, 1, 0), MakeV3(0, 0, 1) };
	const V3 h = s_prop.half;
	const float hv[3] = { h.x, h.y, h.z };
	n = e[axis] * sgn;
	const V3 c = s_prop.center + n * hv[axis];
	V3 du = e[a1] * hv[a1], dv = e[a2] * hv[a2];
	if (sgn < 0.0f)
		du = du * -1.0f;	// keep (u, v, n) right handed: counter-clockwise from outside
	corner[0] = c - du - dv;
	corner[1] = c + du - dv;
	corner[2] = c + du + dv;
	corner[3] = c - du + dv;
	u = Normalize(du);
}

static void BuildPaneSource(Source &src)
{
	shader_t *sh = R_GetShaderByHandle(s_prop.shader);
	const int shader = SourceShader(src, EntityShader(sh));
	const float uvScale = 1.0f / 64.0f;
	for (int face = 0; face < 6; ++face)
	{
		V3 c[4], n, u;
		PaneFace(face, c, n, u);
		const V3 v = Cross(n, u);
		fracgeom::Vertex q[4];
		for (int i = 0; i < 4; ++i)
		{
			q[i].p = c[i];
			q[i].n = n;
			q[i].st[0] = Dot(c[i], u) * uvScale;
			q[i].st[1] = -Dot(c[i], v) * uvScale;
			q[i].t[0] = u.x;
			q[i].t[1] = u.y;
			q[i].t[2] = u.z;
			q[i].t[3] = 1.0f;
		}
		const fracgeom::Vertex t0[3] = { q[0], q[1], q[2] };
		const fracgeom::Vertex t1[3] = { q[0], q[2], q[3] };
		AddSourceTri(src, t0, shader);
		AddSourceTri(src, t1, shader);
	}
}

static void DrawProp(void)
{
	if (!s_prop.active)
		return;
	if (s_prop.pane)
	{
		for (int face = 0; face < 6; ++face)
		{
			V3 c[4], n, u;
			PaneFace(face, c, n, u);
			polyVert_t pv[4];
			Com_Memset(pv, 0, sizeof(pv));
			for (int i = 0; i < 4; ++i)
			{
				VectorSet(pv[i].xyz, c[i].x, c[i].y, c[i].z);
				pv[i].st[0] = Dot(c[i], u) / 64.0f;
				pv[i].st[1] = -Dot(c[i], Cross(n, u)) / 64.0f;
				pv[i].modulate[0] = pv[i].modulate[1] = pv[i].modulate[2] = pv[i].modulate[3] = 255;
			}
			RE_AddPolyToScene(s_prop.shader, 4, pv);
		}
		return;
	}
	refEntity_t e;
	Com_Memset(&e, 0, sizeof(e));
	e.reType = RT_MODEL;
	e.hModel = s_prop.model;
	VectorCopy(s_prop.origin, e.origin);
	VectorCopy(s_prop.origin, e.oldorigin);
	VectorCopy(s_prop.origin, e.lightingOrigin);
	AxisClear(e.axis);
	e.shaderRGBA[0] = e.shaderRGBA[1] = e.shaderRGBA[2] = e.shaderRGBA[3] = 255;
	RE_AddRefEntityToScene(&e);
}

void R_FractureProp_f(void)
{
	if (!tr.world || ri.Cmd_Argc() < 2)
	{
		ri.Printf(PRINT_ALL, "usage: r_fractureProp <model or *N> [material] [distance] | pane [shader] [width] [height] | break | clear\n");
		return;
	}
	const char *arg = ri.Cmd_Argv(1);
	if (!Q_stricmp(arg, "clear"))
	{
		s_prop.active = false;
		return;
	}
	const V3 eye = FromVec(tr.viewParms.ori.origin);
	const V3 fwd = FromVec(tr.viewParms.ori.axis[0]);
	if (!Q_stricmp(arg, "break"))
	{
		if (!s_prop.active)
		{
			ri.Printf(PRINT_ALL, "r_fractureProp: nothing placed\n");
			return;
		}
		refFractureEvent_t ev;
		Com_Memset(&ev, 0, sizeof(ev));
		ev.model = s_prop.model;
		ev.entityNum = -1;
		VectorCopy(s_prop.origin, ev.origin);
		AxisClear(ev.axis);
		ev.material = s_prop.material;
		const V3 toward = Normalize(s_prop.center - eye);
		const V3 hitAt = s_prop.center - toward * (0.5f * s_prop.radius);
		VectorSet(ev.impactPoint, hitAt.x, hitAt.y, hitAt.z);
		VectorSet(ev.impactDir, toward.x, toward.y, toward.z);
		ev.seed = 1234;
		Source pane;
		if (s_prop.pane)
		{
			BuildPaneSource(pane);
			s_sourceOverride = &pane;
			VectorClear(ev.origin);
		}
		const qboolean ok = RE_AddFractureEvent(&ev);
		s_sourceOverride = NULL;
		if (ok)
			s_prop.active = false;
		ri.Printf(PRINT_ALL, "r_fractureProp: %s\n", ok ? "broken" : "refused (r_fractureDebug 1 says why)");
		return;
	}
	if (!Q_stricmp(arg, "pane"))
	{
		const char *shaderName = ri.Cmd_Argc() > 2 ? ri.Cmd_Argv(2) : "textures/common/glass";
		const float width = ri.Cmd_Argc() > 3 ? Com_Clamp(4.0f, 512.0f, (float)atof(ri.Cmd_Argv(3))) : 64.0f;
		const float height = ri.Cmd_Argc() > 4 ? Com_Clamp(4.0f, 512.0f, (float)atof(ri.Cmd_Argv(4))) : 80.0f;
		const qhandle_t shader = RE_RegisterShader(shaderName);
		if (!shader)
		{
			ri.Printf(PRINT_ALL, "r_fractureProp: no shader %s\n", shaderName);
			return;
		}
		// thin along the world axis nearest the view direction: faces the camera
		const bool alongX = fabsf(fwd.x) >= fabsf(fwd.y);
		// centred on the view line (the pane itself stays on world axes)
		V3 at = eye + Normalize(MakeV3(fwd.x, fwd.y, 0.0f)) * (0.5f * width + 96.0f);
		trace_t down;
		Trace(&down, at, at - MakeV3(0, 0, 4096.0f), 0.0f);
		if (!down.allsolid && down.fraction < 1.0f)
			at.z = down.endpos[2] + 0.5f * height;
		s_prop.half = alongX ? MakeV3(1.0f, 0.5f * width, 0.5f * height) : MakeV3(0.5f * width, 1.0f, 0.5f * height);
		s_prop.center = at;
		s_prop.radius = 0.5f * Length(s_prop.half * 2.0f);
		s_prop.shader = shader;
		s_prop.model = 0;
		s_prop.material = FRACTURE_MAT_GLASS;
		s_prop.pane = true;
		s_prop.active = true;
		ri.Printf(PRINT_ALL, "r_fractureProp: pane %s %.0fx%.0f at (%.0f %.0f %.0f)\n", shaderName, width, height, at.x, at.y, at.z);
		return;
	}
	const qhandle_t model = RE_RegisterModel(arg);
	const model_t *mod = R_GetModelByHandle(model);
	if (!model || !mod || (mod->type != MOD_BRUSH && mod->type != MOD_MESH))
	{
		ri.Printf(PRINT_ALL, "r_fractureProp: %s is not a brush model or MD3\n", arg);
		return;
	}
	int material = FRACTURE_MAT_AUTO;
	if (ri.Cmd_Argc() > 2)
		for (int m = 0; m < FRACTURE_MAT_COUNT; ++m)
			if (!Q_stricmp(ri.Cmd_Argv(2), s_materials[m].name))
				material = m;
	vec3_t mins, maxs;
	R_ModelBounds(model, mins, maxs);
	const V3 lmins = FromVec(mins), lmaxs = FromVec(maxs);
	const V3 lc = (lmins + lmaxs) * 0.5f;
	const float radius = 0.5f * Length(lmaxs - lmins);
	const float dist = ri.Cmd_Argc() > 3 ? (float)atof(ri.Cmd_Argv(3)) : radius + 64.0f;
	const V3 flat = Normalize(MakeV3(fwd.x, fwd.y, 0.0f));
	V3 at = eye + flat * dist;
	// stand it on the floor below
	trace_t down;
	Trace(&down, at, at - MakeV3(0, 0, 4096.0f), 0.0f);
	if (!down.allsolid && down.fraction < 1.0f)
		at.z = down.endpos[2] + (lc.z - lmins.z);
	// a brush model's surfaces are in world space: the origin moves them
	const V3 origin = at - lc;
	VectorSet(s_prop.origin, origin.x, origin.y, origin.z);
	s_prop.center = at;
	s_prop.radius = radius;
	s_prop.model = model;
	s_prop.material = material;
	s_prop.pane = false;
	s_prop.active = true;
	ri.Printf(PRINT_ALL, "r_fractureProp: %s (%s) at (%.0f %.0f %.0f)\n", arg, s_materials[material].name, at.x, at.y, at.z);
}

void R_FractureBeginScene(const refdef_t *fd)
{
	if ((fd->rdflags & (RDF_NOWORLDMODEL | RDF_SKYBOXPORTAL)) || !tr.world)
		return;
	DrawProp();
	if (s_fr.fragments.empty())
		return;
	if (s_fr.frame != tr.frameCount)
	{
		s_fr.frame = tr.frameCount;
		const bool consecutive = fd->time >= s_fr.lastTime && fd->time - s_fr.lastTime <= 250;
		const float dt = consecutive ? (fd->time - s_fr.lastTime) * 0.001f : 0.0f;
		s_fr.lastTime = fd->time;
		for (int i = 0; i < FRACTURE_MAX_BREAKS; ++i)
			if (s_fr.breaks[i])
				UploadBreak(s_fr.breaks[i]);
		if (dt > 0.0f)
			StepAll(dt, fd->time * 0.001f);
	}
	if (s_fr.fragments.empty())
		return;
	for (const Fragment *f : s_fr.fragments)
		AddFragmentEntity(*f);
}

/*
=============
RE_GetFractureImpacts

GetRefFractureAPI: the fragments that hit the world since the last call
(cgame plays their bounce sounds)
=============
*/
int RE_GetFractureImpacts(refFractureImpact_t *impacts, int maxImpacts)
{
	if (!impacts || maxImpacts <= 0)
	{
		s_fr.numImpacts = 0;
		return 0;
	}
	const int available = MIN(s_fr.numImpacts, FRACTURE_MAX_IMPACTS);
	const int count = MIN(available, maxImpacts);
	const int first = s_fr.numImpacts - available;
	for (int i = 0; i < count; ++i)
		impacts[i] = s_fr.impacts[(first + i) % FRACTURE_MAX_IMPACTS];
	s_fr.numImpacts = 0;
	return count;
}

/*
=============
R_FractureReset

A new map or a renderer restart: every break goes. deleteGL: the GL context
is still the one the buffers were made in.
=============
*/
void R_FractureReset(qboolean deleteGL)
{
	s_prop.active = false;
	// the pooled models belong to the previous registration: never touched again
	Com_Memset(s_fr.models, 0, sizeof(s_fr.models));
	for (int i = 0; i < FRACTURE_MAX_BREAKS; ++i)
		if (s_fr.breaks[i])
			FreeBreak(s_fr.breaks[i], deleteGL ? true : false);
	s_fr.fragments.clear();
	s_fr.numImpacts = 0;
	s_fr.frame = -1;
}

void R_FractureClear_f(void)
{
	for (int i = 0; i < FRACTURE_MAX_BREAKS; ++i)
		if (s_fr.breaks[i])
			FreeBreak(s_fr.breaks[i], true);
	s_fr.fragments.clear();
}

void R_FractureInfo_f(void)
{
	int asleep = 0, sinking = 0, breaks = 0;
	for (const Fragment *f : s_fr.fragments)
	{
		asleep += f->asleep;
		sinking += f->sinking;
	}
	for (int i = 0; i < FRACTURE_MAX_BREAKS; ++i)
		breaks += s_fr.breaks[i] != NULL;
	ri.Printf(PRINT_ALL, "fracture: %s; %d breaks, %d fragments (%d asleep, %d sinking); %d breaks so far, %d refused\n",
		R_FractureEnabled() ? "on" : "off", breaks, (int)s_fr.fragments.size(), asleep, sinking, s_fr.breaksTotal, s_fr.refused);
	ri.Printf(PRINT_ALL, "  last break: %d fragments, %d dust, %d triangles, %.0f ms\n",
		s_fr.lastCells, s_fr.lastDust, s_fr.lastTris, s_fr.lastMs);
	if (r_fractureDebug && r_fractureDebug->integer)
	{
		for (const Fragment *f : s_fr.fragments)
			ri.Printf(PRINT_ALL, "  at (%.0f %.0f %.0f) speed %.1f spin %.2f mass %.1f age %.1f%s%s\n", f->x.x, f->x.y, f->x.z,
				Length(f->v), Length(f->w), f->mass, f->age, f->asleep ? " asleep" : "", f->sinking ? " sinking" : "");
	}
}

/*
=============
R_FractureTest_f

r_fractureTest [material] [*N] [here] | list: break an inline brush model of the last scene (the
nearest one in front of the camera, or *N) where it stands. Only the
fragments are new: the game still draws the brush model itself.
=============
*/
// a brush model with at least one surface the fracture can use (not a trigger)
static bool BrushHasBreakable(const model_t *mod)
{
	const bmodel_t *bmodel = mod->data.bmodel;
	world_t *world = R_GetWorld(bmodel->worldIndex);
	if (!world)
		return false;
	for (int i = 0; i < bmodel->numSurfaces; ++i)
	{
		const msurface_t *surf = world->surfaces + bmodel->firstSurface + i;
		if (surf->data && ShaderBreakable(surf->shader))
			return true;
	}
	return false;
}

void R_FractureTest_f(void)
{
	if (!tr.world)
	{
		ri.Printf(PRINT_ALL, "r_fractureTest: no map\n");
		return;
	}
	int material = FRACTURE_MAT_AUTO;
	int forced = -1;
	bool list = false, here = false;
	for (int a = 1; a < ri.Cmd_Argc(); ++a)
	{
		const char *arg = ri.Cmd_Argv(a);
		if (arg[0] == '*')
			forced = atoi(arg + 1);
		else if (!Q_stricmp(arg, "list"))
			list = true;
		else if (!Q_stricmp(arg, "here"))
			here = true;
		else
		{
			for (int m = 0; m < FRACTURE_MAT_COUNT; ++m)
				if (!Q_stricmp(arg, s_materials[m].name))
					material = m;
		}
	}
	const V3 eye = FromVec(tr.viewParms.ori.origin);
	const V3 fwd = FromVec(tr.viewParms.ori.axis[0]);
	// brush models placed by the last scene: their own origin and axis (a
	// bmodel with an origin brush has its surfaces around the entity origin)
	const refEntity_t *best = NULL;
	float bestScore = 1e30f;
	V3 bestCenter = eye;
	for (int i = 0; i < tr.refdef.num_entities; ++i)
	{
		const refEntity_t *ent = &tr.refdef.entities[i].e;
		if (ent->reType != RT_MODEL)
			continue;
		const model_t *mod = R_GetModelByHandle(ent->hModel);
		if (!mod || mod->type != MOD_BRUSH || !mod->data.bmodel || !Q_stricmp(mod->name, "*0"))
			continue;
		if (forced >= 0 && atoi(mod->name + 1) != forced)
			continue;
		if (!BrushHasBreakable(mod))
			continue;
		const bmodel_t *bm = mod->data.bmodel;
		const V3 lc = (FromVec(bm->bounds[0]) + FromVec(bm->bounds[1])) * 0.5f;
		const V3 c = FromVec(ent->origin) + FromVec(ent->axis[0]) * lc.x + FromVec(ent->axis[1]) * lc.y +
			FromVec(ent->axis[2]) * lc.z;
		const V3 d = c - eye;
		const float along = Dot(d, fwd);
		if (list)
		{
			const V3 size = FromVec(bm->bounds[1]) - FromVec(bm->bounds[0]);
			ri.Printf(PRINT_ALL, "  %s at (%.0f %.0f %.0f) size (%.0f %.0f %.0f) distance %.0f\n", mod->name, c.x, c.y, c.z,
				size.x, size.y, size.z, Length(d));
			continue;
		}
		if (forced < 0 && along < 8.0f)
			continue;
		const float off = Length(d - fwd * along);
		const float score = forced >= 0 ? 0.0f : off + 0.25f * along;
		if (score < bestScore)
		{
			bestScore = score;
			best = ent;
			bestCenter = c;
		}
	}
	if (list)
		return;
	if (!best)
	{
		ri.Printf(PRINT_ALL, "r_fractureTest: no breakable brush model of the last scene in front of the camera\n");
		return;
	}
	const int bestModel = best->hModel;
	refFractureEvent_t ev;
	Com_Memset(&ev, 0, sizeof(ev));
	ev.model = bestModel;
	ev.entityNum = -1;
	VectorCopy(best->origin, ev.origin);
	if (here)
	{
		// a copy in front of the camera, to watch it fall on the floor there
		const model_t *mod = R_GetModelByHandle(best->hModel);
		const float r = 0.5f * Length(FromVec(mod->data.bmodel->bounds[1]) - FromVec(mod->data.bmodel->bounds[0]));
		const V3 flat = Normalize(MakeV3(fwd.x, fwd.y, 0.0f));
		const V3 to = eye + flat * (r + 64.0f) + MakeV3(0.0f, 0.0f, 32.0f);
		const V3 move = to - bestCenter;
		ev.origin[0] += move.x;
		ev.origin[1] += move.y;
		ev.origin[2] += move.z;
		bestCenter = to;
	}
	for (int k = 0; k < 3; ++k)
		VectorCopy(best->axis[k], ev.axis[k]);
	ev.material = material;
	const V3 toward = Normalize(bestCenter - eye);
	const V3 hitAt = bestCenter - toward * 4.0f;
	VectorSet(ev.impactPoint, hitAt.x, hitAt.y, hitAt.z);
	VectorSet(ev.impactDir, toward.x, toward.y, toward.z);
	ev.seed = ri.Milliseconds();
	const qboolean ok = RE_AddFractureEvent(&ev);
	ri.Printf(PRINT_ALL, "r_fractureTest: %s at (%.0f %.0f %.0f) %s\n", tr.models[bestModel]->name, bestCenter.x, bestCenter.y,
		bestCenter.z, ok ? "broken" : "refused (r_fractureDebug 1 says why)");
}
