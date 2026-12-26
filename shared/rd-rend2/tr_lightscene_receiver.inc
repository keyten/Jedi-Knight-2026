// Direct rectangles over area4 v2/SH1. Collect only accepted endpoints and
// preserve the unnormalized blend used by SH, including recovery and halos.
namespace ReceiverRect {
using namespace RectGrid;

struct Stencil {
	struct Entry { V end; float weight; };
	// Eight base corners and nine octets. A successful 64-node recovery
	// replaces the entire unsupported stencil and exits on the next pass.
	Entry entries[80];
	int count = 0;
	void add(const float *p, float w) {
		entries[count++] = {{p[0],p[1],p[2]},w};
	}
	void mix(float factor, const Stencil &child, float alpha) {
		if (!factor) count = 0;
		for (int i=0;i<count;++i) entries[i].weight *= factor;
		for (int i=0;i<child.count;++i) {
			entries[count] = child.entries[i];
			entries[count++].weight *= alpha;
		}
	}
};

struct Lamp {
	V center, normal, right, up, color;
	double w, h, luminance, range, radius;
	int index;
	bool bounce = false;

	double reach() const { return std::max(320.,radius); }
	double distanceSquared(const V &p) const {
		const V v = sub(p,center);
		return dot(v,v);
	}
};

// For a short list, testing the spheres costs less than fetching and
// comparing a full SH/stencil record. Never scan a long list on a cache hit.
static bool mayContribute(const std::vector<Lamp> &lights, const float *origin) {
	if (lights.size()>8) return true;
	const V p{origin[0],origin[1],origin[2]};
	for (const auto &a:lights)
		if (a.distanceSquared(p)<a.reach()*a.reach()) return true;
	return false;
}

static std::vector<Lamp> prepare(const LightScene::Snapshot &scene) {
	std::vector<Lamp> result;
	for (size_t i=0;i<scene.sources.size();++i) {
		const auto &s = scene.sources[i];
		if (s.kind!="rect" || !s.channels[LightScene::Objects] || !s.channels[LightScene::Direct]) continue;
		const V n{s.direction.x,s.direction.y,s.direction.z}, r{s.right.x,s.right.y,s.right.z};
		result.push_back({{s.center.x,s.center.y,s.center.z},n,r,cross(n,r),
			{s.colorY1.x,s.colorY1.y,s.colorY1.z},.5*s.size[0],.5*s.size[1],
			s.luminanceNits,s.rangeWorld,2.*std::max(s.size[0],s.size[1]),int(i),s.channels[LightScene::Indirect]});
	}
	return result;
}

using Bands = std::array<double,9>;
static double primitive(double x,double y,double z) {
	return atan2(x*y,z*sqrt(x*x+y*y+z*z));
}

struct Integral {
	const Lamp &a;
	const GridOcclusion::Mesh &mesh;
	V p;
	Bands bands{};
	double z, scale;
	size_t blocker = size_t(-1);
	void tile(double x,double y,double w,double h,int depth) {
		if (depth>0) {
			const double dx = std::max(0.,fabs(x)-w), dy = std::max(0.,fabs(y)-h);
			const double threshold = .2*sqrt(dx*dx+dy*dy+z*z);
			// Angular refinement alone can leave one row across a strip.
			// A shadow edge then toggles its entire width in a single step.
			const bool strip = std::max(a.w,a.h)>=4*std::min(a.w,a.h);
			const bool sx = 2*w>threshold || (strip && w>a.w/8);
			const bool sy = 2*h>threshold || (strip && h>a.h/8);
			if (sx || sy) {
				if (sx) w *= .5;
				if (sy) h *= .5;
				for (int i=-int(sx);i<=int(sx);i+=2)
					for (int j=-int(sy);j<=int(sy);j+=2)
						tile(x+i*w,y+j*h,w,h,depth-1);
				return;
			}
		}
		V d;
		for (int k=0;k<3;++k) d[k] = x*a.right[k]+y*a.up[k]-z*a.normal[k];
		const double dist = sqrt(dot(d,d));
		if (dist<=.01) return;
		for (double &v : d) v /= dist;
		if (dist>.25) {
			const V ray{d[0]*(dist-.25),d[1]*(dist-.25),d[2]*(dist-.25)};
			// Adjacent tiles often share a blocker. A miss still traverses
			// the complete BVH, with the original segment and endpoint bias.
			if (blocker<mesh.triangles.size() && intersectsTriangle(mesh.triangles[blocker],p,ray,1.)) {
				// A grazing hit may round to the wrong side of a shared edge.
				// Only accept it here if it passes the BVH slab test as well.
				V inv{};
				for (int k=0;k<3;++k) if (ray[k]) inv[k]=1./ray[k];
				if (mesh.bounds(mesh.triangles[blocker]).intersects(p,inv)) return;
			}
			if (mesh.segment(p,ray,nullptr,&blocker)) return;
		}
		const double omega = depth<0 ? std::min(1.5707963267948966,4*w*h*z/(dist*dist*dist)) :
			std::max(0.,primitive(x+w,y+h,z)-primitive(x-w,y+h,z)-primitive(x+w,y-h,z)+primitive(x-w,y-h,z));
		const double X=d[0], Y=d[1], Z=d[2], l1=.4886025119*2./3., l2=1.092548431*.25;
		const double b[] = {.2820947918,l1*X,l1*Y,l1*Z,l2*X*Y,l2*Y*Z,
			.3153915653*.25*(3*Z*Z-1),l2*X*Z,.5462742153*.25*(X*X-Y*Y)};
		for (int j=0;j<9;++j) bands[j] += scale*omega*b[j];
	}
	void project(const V &point,double weight,bool adaptive) {
		p = point;
		const V v = sub(p,a.center);
		z = dot(v,a.normal);
		if (z<=0) return;
		const double x=-dot(v,a.right), y=-dot(v,a.up);
		const double dx=std::max(0.,fabs(x)-a.w), dy=std::max(0.,fabs(y)-a.h);
		const double r2=(dx*dx+dy*dy+z*z)/(a.range*a.range);
		if (r2>=1) return;
		scale = weight*a.luminance*(1-r2*r2)*(1-r2*r2);
		if (adaptive) tile(x,y,a.w,a.h,8);
		else for (int i : {-1,1}) for (int j : {-1,1})
			tile(x+i*a.w*.5,y+j*a.h*.5,a.w*.5,a.h*.5,-1);
	}
};

// A Ghoul2 origin can be almost on a luminous surface. Sample the vertical
// extent of its incident flux rather than lighting the head from that origin.
struct Height {
	double dz = 0, delta[2]{};
};

// Owned by one published grid. Visibility and refinement still run on every
// query. Reuse only when the complete ordered stencil and incoming SH match.
struct Reconstruction {
	using SH = float[9][3];
	float origin[3], total;
	bool split;
	Height height;
	Stencil nodes;
	SH input, residualIn, output, residualOut;
	int active = -1;

	bool matches(const float *p, float support, const Stencil &s, double dz,
		const SH &sum, const float (*residual)[3]) const {
		if (active<0 || total!=support || height.dz!=dz || split!=(residual!=nullptr) ||
			nodes.count!=s.count || memcmp(origin,p,sizeof(origin)) || memcmp(input,sum,sizeof(input)) ||
			(split && memcmp(residualIn,residual,sizeof(residualIn)))) return false;
		for (int i=0;i<s.count;++i) {
			const auto &a = nodes.entries[i], &b = s.entries[i];
			if (a.weight!=b.weight || a.end!=b.end) return false;
		}
		return true;
	}

	template<class Compute>
	int evaluate(const float *p, float support, const Stencil &s, Height &h,
		SH &sum, float (*residual)[3], Compute compute) {
		if (matches(p,support,s,h.dz,sum,residual)) {
			memcpy(sum,output,sizeof(output));
			if (split) memcpy(residual,residualOut,sizeof(residualOut));
			h = height;
		} else {
			memcpy(origin,p,sizeof(origin));
			total = support;
			nodes.count = s.count;
			std::copy_n(s.entries,s.count,nodes.entries);
			split = residual!=nullptr;
			memcpy(input,sum,sizeof(input));
			if (split) memcpy(residualIn,residual,sizeof(residualIn));
			active = compute();
			memcpy(output,sum,sizeof(output));
			if (split) memcpy(residualOut,residual,sizeof(residualOut));
			height = h;
		}
		return active;
	}
};

static size_t receiverHash(const float *p) {
	unsigned hash = 0;
	for (int i=0;i<3;++i) {
		uint32_t bits;
		memcpy(&bits,p+i,sizeof(bits));
		hash = (hash^bits)*16777619u;
		hash ^= hash>>16;
	}
	return hash;
}

// Four ways per set keep inexpensive area4 corners from repeatedly evicting
// the same adaptive integral. Only static OC01 integrals are reusable.
// Recheck exact endpoints, including relocation, and never reuse SH weights
// or the result of dynamic visibility tests between frames.
struct CachedIntegral {
	V p;
	int source = -1;
	bool adaptive = false;
	unsigned age = 0;
	Bands value;
};
using Cache = std::vector<CachedIntegral>;

static void accumulate(Integral &out,const V &point,double weight,bool adaptive,Cache *cache) {
	if (!cache || cache->empty()) {
		out.project(point,weight,adaptive);
		return;
	}
	unsigned hash = 2u*out.a.index+adaptive;
	for (double x:point) {
		float f = float(x);
		uint32_t bits;
		memcpy(&bits,&f,sizeof(bits));
		hash = (hash^bits)*16777619u;
	}
	hash ^= hash>>16;
	hash *= 0x85ebca6bu;
	const size_t ways = cache->size()>=4 ? 4 : 1;
	auto *set = cache->data()+ways*((hash^(hash>>16))%(cache->size()/ways));
	auto *slot = set;
	for (size_t i=0;i<ways;++i) {
		auto &e = set[i];
		if (e.source==out.a.index && e.adaptive==adaptive && e.p==point) { slot=&e; break; }
		if (e.source<0 || e.age>slot->age) slot=&e;
	}
	auto &entry = *slot;
	if (entry.source!=out.a.index || entry.adaptive!=adaptive || entry.p!=point) {
		Integral unit{out.a,out.mesh};
		unit.project(point,1.,adaptive);
		entry = {point,out.a.index,adaptive,0,unit.bands};
	}
	for (size_t i=0;i<ways;++i) ++set[i].age;
	entry.age = 0;
	for (int j=0;j<9;++j) out.bands[j] += weight*entry.value[j];
}

static int apply(const std::vector<Lamp> &lights,const GridOcclusion::Mesh &mesh,
	const Stencil &nodes,const float *origin,float total,float sum[9][3],float (*residual)[3],int split,
	Height *height = nullptr,Cache *cache = nullptr)
{
	const V p{origin[0],origin[1],origin[2]};
	int used = 0;
	for (const auto &a : lights) {
		const double d2 = a.distanceSquared(p);
		// Separate the quadrature transition from the spatial reconstruction.
		// A small emitter can fit entirely between nodes even beyond two
		// lamp widths. Keep its baked area4 rule in this outer band.
		const double reach = a.reach();
		if (d2>=reach*reach) continue;
		const double distance = sqrt(d2);
		const double t = std::max(0.,std::min(1.,2.-2.*distance/a.radius));
		const double fade = t*t*(3.-2.*t);
		const double u = std::min(1.,2.-2.*distance/reach);
		const double spatial = u*u*(3.-2.*u);
		Integral integral{a,mesh};
		if (fade>0) accumulate(integral,p,total*fade,true,cache);
		if (spatial>fade) accumulate(integral,p,total*(spatial-fade),false,cache);
		if (height && height->dz>0 && integral.bands[0]>0 && (!residual || split!=a.index)) {
			for (int i=0;i<2;++i) {
				Integral sample{a,mesh};
				const V q{p[0],p[1],p[2]+(i ? height->dz : -height->dz)};
				if (fade>0) accumulate(sample,q,total*fade,true,cache);
				if (spatial>fade) accumulate(sample,q,total*(spatial-fade),false,cache);
				height->delta[i] += sample.bands[0]-integral.bands[0];
			}
		}
		for (int i=0;i<nodes.count;++i)
			accumulate(integral,nodes.entries[i].end,-spatial*nodes.entries[i].weight,false,cache);
		for (int j=0;j<9;++j)
			for (int k=0;k<3;++k) {
				const float delta = float(integral.bands[j]*a.color[k]);
				sum[j][k] += delta;
				if (residual && split!=a.index) residual[j][k] += delta;
			}
		++used;
	}
	return used;
}

// SK01 is a bit per OC01 triangle. SK02 also carries the grid.rho index.
static GridOcclusion::Mesh skyMesh(const std::vector<char> &raw,const std::vector<char> &flags) {
	GridOcclusion::Mesh sky;
	const size_t count = (raw.size()-132)/sizeof(Triangle);
	const bool tagged = flags.size()==132+count && !memcmp(flags.data(),"SK02",4);
	if ((!tagged && (flags.size()!=132+(count+7)/8 || memcmp(flags.data(),"SK01",4))) ||
		memcmp(flags.data()+68,raw.data()+4,64) ||
		std::string(flags.data()+4,64)!=LightScene::Hash(flags.data()+68,flags.size()-68))
		throw std::runtime_error("invalid SK01 or OC01 mismatch");
	for (size_t i=0;i<count;++i) {
		if (!(tagged ? flags[132+i]&32 : flags[132+i/8] & (1<<(i%8)))) continue;
		Triangle t;
		memcpy(t.data(),raw.data()+132+i*sizeof(t),sizeof(t));
		for (auto &x:t) x = LittleFloat(x);
		sky.triangles.push_back(t);
	}
	if (!sky.triangles.empty()) sky.build(0,sky.triangles.size());
	return sky;
}

using RGBSH = std::array<V,9>;
struct Transport {
	struct Record { V point{}; RGBSH sh{}; bool valid = false; };
	std::vector<Record> records;
	float rho[32][3]{};
	std::vector<Lamp> broad;

	// Match the baker's 32 Fibonacci directions. Re-evaluate only the
	// direct dome and the first bounce of the disk and broad rectangles.
	// Other contributions remain in the interpolated residual.
	const RGBSH &sample(const V &p,const GridOcclusion::Mesh &mesh,const SunEdge &sun,
		const LightScene::Snapshot &scene) {
		unsigned hash = 0;
		for (double x:p) {
			float f = float(x);
			uint32_t bits;
			memcpy(&bits,&f,sizeof(bits));
			hash = (hash^bits)*16777619u;
			hash ^= hash>>16;
		}
		auto &entry = records[hash%records.size()];
		if (entry.valid && entry.point==p) return entry.sh;
		entry = {};
		entry.valid = true;
		entry.point = p;
		constexpr double y0 = .2820947918;
		for (int i=0;i<32;++i) {
			const double z = 1.-(i+.5)/16., radius = sqrt(1-z*z), angle = (i+.5)*2.399963229728653;
			const double x = radius*cos(angle), y = radius*sin(angle);
			const V d{x,y,z}, delta{x*1048576.,y*1048576.,z*1048576.};
			size_t face;
			double dist;
			if (!mesh.segment(p,delta,&dist,&face)) continue;
			V rgb{};
			const unsigned tag = mesh.surface[face];
			if (tag&32) {
				if (z<=0) continue;
				const double f = scene.domeProfile=="sunny" ? 1.4-.6*z : (1+2*z)*3/7;
				const auto &c = scene.domeColorY1;
				const double flux = f*scene.diffuseHorizontalLux/8;
				rgb = {c.x*flux,c.y*flux,c.z*flux};
			} else {
				if (dist*1048576.<=.25) continue;
				const auto &t = mesh.triangles[face];
				const V a{t[0],t[1],t[2]};
				V n = cross(sub({t[3],t[4],t[5]},a),sub({t[6],t[7],t[8]},a));
				const double length = sqrt(dot(n,n));
				if (!length) continue;
				const double sign = dot(n,d)>0 ? -1. : 1.;
				V q;
				for (int j=0;j<3;++j) {
					n[j] *= sign/length;
					q[j] = p[j]+dist*delta[j]+.2*n[j];
				}
				for (const auto &r:sun.rays) {
					const V dir{r[0],r[1],r[2]};
					const double cosine = dot(n,dir);
					if (cosine<=0) continue;
					size_t hit;
					double depth;
					if (mesh.segment(q,{dir[0]*1048576.,dir[1]*1048576.,dir[2]*1048576.},&depth,&hit)
						&& (mesh.surface[hit]&32))
						for (int k=0;k<3;++k) rgb[k] += cosine*r[3+k]/y0;
				}
				for (const auto &lamp:broad) {
					const V v = sub(q,lamp.center);
					const double h = dot(v,lamp.normal);
					if (h<=0) continue;
					const double dx = std::max(0.,fabs(dot(v,lamp.right))-lamp.w);
					const double dy = std::max(0.,fabs(dot(v,lamp.up))-lamp.h);
					const double r2 = (dx*dx+dy*dy+h*h)/(lamp.range*lamp.range);
					if (r2>=1) continue;
					for (int sx:{-1,1}) for (int sy:{-1,1}) {
						V ray;
						for (int k=0;k<3;++k) ray[k] = .5*(sx*lamp.w*lamp.right[k]+sy*lamp.h*lamp.up[k])-v[k];
						const double len = sqrt(dot(ray,ray));
						if (len<=.01 || dot(ray,n)<=0) continue;
						const double weight = lamp.luminance*(1-r2*r2)*(1-r2*r2)*dot(ray,n)/len*
							std::min(1.5707963267948966,lamp.w*lamp.h*h/(len*len*len));
						for (auto &val:ray) val *= 1-.25/len;
						if (len>.25 && mesh.segment(q,ray)) continue;
						for (int k=0;k<3;++k) rgb[k] += weight*lamp.color[k];
					}
				}
				for (int k=0;k<3;++k) rgb[k] *= rho[tag][k]/8.;
			}
			const double l1=.4886025119*2./3., l2=1.092548431*.25;
			const double b[] = {y0,l1*x,l1*y,l1*z,l2*x*y,l2*y*z,
				.3153915653*.25*(3*z*z-1),l2*x*z,.5462742153*.25*(x*x-y*y)};
			for (int j=0;j<9;++j) for (int k=0;k<3;++k) entry.sh[j][k] += b[j]*rgb[k];
		}
		return entry.sh;
	}
};

static bool seesSky(const GridOcclusion::Mesh &all,const GridOcclusion::Mesh &sky,const V &p,const V &dir) {
	V delta = dir;
	for (auto &x:delta) x *= 1048576.;
	double nearest, boundary;
	return sky.segment(p,delta,&boundary) && all.segment(p,delta,&nearest) && nearest>=boundary-1e-12;
}
} // namespace ReceiverRect
