// OC01 supplements collision traces with the same opaque world triangles
// as bake_grid.Geometry. Rebuild the BVH locally, never trust file offsets.
namespace GridOcclusion {
using namespace RectGrid;

struct Box {
	V lo{1e30,1e30,1e30}, hi{-1e30,-1e30,-1e30};
	size_t skip = 0, first = 0, count = 0;

	void add(const Box &b) {
		for (int k=0;k<3;++k) {
			lo[k] = std::min(lo[k],b.lo[k]);
			hi[k] = std::max(hi[k],b.hi[k]);
		}
		count += b.count;
	}
	double cost() const {
		if (!count) return 0;
		const V d = sub(hi,lo);
		return count*(d[0]*d[1]+d[0]*d[2]+d[1]*d[2]);
	}

	bool intersects(const V &p, const V &inv) const {
		double enter = 0, leave = 1;
		for (int k=0;k<3;++k) {
			if (!inv[k]) {
				if (p[k]<lo[k] || p[k]>hi[k]) return false;
				continue;
			}
			double a = (lo[k]-p[k])*inv[k], b = (hi[k]-p[k])*inv[k];
			enter = std::max(enter,std::min(a,b));
			leave = std::min(leave,std::max(a,b));
			if (enter>leave) return false;
		}
		return true;
	}
};

struct Mesh {
	std::vector<Triangle> triangles;
	std::vector<unsigned char> surface; // optional SK02, kept in BVH order
	std::vector<Box> boxes;

	static Box bounds(const Triangle &t) {
		Box b;
		b.count = 1;
		for (int j=0;j<9;++j) {
			const double x = t[j];
			b.lo[j%3] = std::min(b.lo[j%3],x);
			b.hi[j%3] = std::max(b.hi[j%3],x);
		}
		return b;
	}

	// A few map-wide triangles make a median split on the longest side
	// visit both children for most short rays. Minimize surface area cost.
	void build(size_t first, size_t last, int depth = 0) {
		const size_t id = boxes.size();
		boxes.emplace_back();
		Box box, centroids;
		for (size_t i=first;i<last;++i) {
			box.add(bounds(triangles[i]));
			for (int k=0;k<3;++k) {
				const auto &t = triangles[i];
				const double x = double(t[k])+t[k+3]+t[k+6];
				centroids.lo[k] = std::min(centroids.lo[k],x);
				centroids.hi[k] = std::max(centroids.hi[k],x);
			}
		}
		box.first = first;
		if (last-first>4) {
			constexpr int bins = 8;
			const V extent = sub(centroids.hi,centroids.lo);
			auto bin = [&](const Triangle &t,int k) {
				const double x = double(t[k])+t[k+3]+t[k+6];
				return std::min(bins-1,int((x-centroids.lo[k])*bins/extent[k]));
			};
			double best = box.cost();
			int axis = -1, split = 0;
			for (int k=0;k<3 && depth<32;++k) {
				if (!extent[k]) continue;
				Box bucket[bins], left;
				for (size_t i=first;i<last;++i)
					bucket[bin(triangles[i],k)].add(bounds(triangles[i]));
				for (int j=1;j<bins;++j) {
					left.add(bucket[j-1]);
					Box right;
					for (int m=j;m<bins;++m) right.add(bucket[m]);
					const double cost = left.cost()+right.cost();
					if (cost<best) { best = cost; axis = k; split = j; }
				}
			}
			size_t mid = (first+last)/2;
			if (axis>=0) {
				auto start = triangles.begin();
				auto left = [&](const Triangle &t) { return bin(t,axis)<split; };
				auto it = start+first;
				if (surface.empty()) it = std::partition(it,start+last,left);
				else {
					auto end = start+last;
					while (it!=end) {
						if (left(*it)) { ++it; continue; }
						--end;
						std::swap(surface[it-start],surface[end-start]);
						std::iter_swap(it,end);
					}
				}
				if (it!=start+first && it!=start+last) mid = size_t(it-start);
			}
			box.count = 0;
			build(first,mid,depth+1);
			build(mid,last,depth+1);
		}
		box.skip = boxes.size();
		boxes[id] = box;
	}

	bool traverse(const float *start, const float *end) const {
		const V p{start[0],start[1],start[2]};
		const V delta = sub({end[0],end[1],end[2]},p);
		return segment(p,delta);
	}
	bool segment(const V &p,const V &delta,double *nearest = nullptr,size_t *face = nullptr) const {
		V inv{};
		double limit = 1.;
		for (int k=0;k<3;++k) if (delta[k]) inv[k] = 1./delta[k];
		for (size_t i=0;i<boxes.size();) {
			const Box &box = boxes[i++];
			if (!box.intersects(p,inv)) { i = box.skip; continue; }
			for (size_t j=box.first;j<box.first+box.count;++j) {
				if (!intersectsTriangle(triangles[j],p,delta,limit,&limit)) continue;
				if (face) *face = j;
				if (!nearest) return true;
			}
		}
		if (nearest) *nearest = limit;
		return limit<1.;
	}
	// Owned by this map's front-end grid. Never cache the game's trace:
	// a moving door can still block a previously clear static segment.
	struct Ray {
		float start[3], end[3];
		bool hit, valid, world;
	};
	std::vector<Ray> rays;

	// Moving receivers rarely repeat a ray. Reuse a conservative list of
	// nearby triangles instead. Dense regions fall back to exact traversal.
	struct Neighborhood {
		V center{};
		std::array<size_t,32> ids{};
		size_t count = 0;
		bool valid = false;
	};
	Neighborhood local;

	void gather(const V &p) {
		local.center = p;
		local.count = 0;
		local.valid = true;
		auto outside = [&](const Box &b) {
			for (int k=0;k<3;++k)
				if (b.lo[k]>p[k]+32 || b.hi[k]<p[k]-32) return true;
			return false;
		};
		for (size_t i=0;i<boxes.size();) {
			const auto &box = boxes[i++];
			if (outside(box)) { i = box.skip; continue; }
			for (size_t j=box.first;j<box.first+box.count;++j) {
				if (outside(bounds(triangles[j]))) continue;
				if (local.count==local.ids.size()) { ++local.count; return; }
				local.ids[local.count++] = j;
			}
		}
	}

	bool query(const float *start, const float *end) {
		const V p{start[0],start[1],start[2]};
		const V delta = sub({end[0],end[1],end[2]},p);
		for (double x : delta) if (fabs(x)>16) return traverse(start,end);
		if (!local.valid || fabs(p[0]-local.center[0])>16 ||
			fabs(p[1]-local.center[1])>16 || fabs(p[2]-local.center[2])>16)
			gather(p);
		if (local.count>local.ids.size()) return traverse(start,end);
		for (size_t i=0;i<local.count;++i)
			if (intersectsTriangle(triangles[local.ids[i]],p,delta,1.)) return true;
		return false;
	}

	unsigned misses = 0;
	bool blocked(const float *start, const float *end, bool **world = nullptr, bool associative = false) {
		if (rays.empty()) return query(start,end);
		uint32_t hash = 0;
		for (int i=0;i<3;++i) {
			uint32_t a,b;
			memcpy(&a,start+i,4);
			memcpy(&b,end+i,4);
			hash = (hash*16777619u ^ a)*16777619u ^ b;
		}
		hash ^= hash>>16;
		hash *= 0x85ebca6bu;
		const size_t primary = (hash ^ (hash>>16)) & (rays.size()-1);
		// Keep the direct slot first. Look for exact matches even past an
		// empty slot, since both policies share the table during ABBA.
		const size_t ways = associative && rays.size() >= 4 ? 4 : 1;
		size_t target = primary;
		for (size_t k = 0; k < ways; ++k) {
			auto &entry = rays[primary ^ k];
			if (!entry.valid) {
				if (rays[target].valid) target = primary ^ k;
			} else if (!memcmp(entry.start,start,sizeof(entry.start)) &&
				!memcmp(entry.end,end,sizeof(entry.end))) {
				if (world) *world = &entry.world;
				return entry.hit;
			}
		}
		++misses;
		auto &r = rays[target];
		if (world) *world = &r.world;
		memcpy(r.start,start,sizeof(r.start));
		memcpy(r.end,end,sizeof(r.end));
		r.valid = true;
		r.world = false;
		return r.hit = query(start,end);
	}

};

static Mesh parse(const std::vector<char> &raw, const std::string &bsp,const std::vector<char> &flags = {})
{
	const size_t header = 132;
	if (raw.size()<=header || raw.size()>(32u<<20) || (raw.size()-header)%sizeof(Triangle) ||
		memcmp(raw.data(),"OC01",4) || std::string(raw.data()+68,64)!=bsp ||
		std::string(raw.data()+4,64)!=LightScene::Hash(raw.data()+68,raw.size()-68))
		throw std::runtime_error("invalid OC01 or BSP mismatch");
	Mesh mesh;
	mesh.triangles.resize((raw.size()-header)/sizeof(Triangle));
	if (flags.size()==header+mesh.triangles.size() && !memcmp(flags.data(),"SK02",4) &&
		!memcmp(flags.data()+68,raw.data()+4,64) &&
		std::string(flags.data()+4,64)==LightScene::Hash(flags.data()+68,flags.size()-68)) {
		mesh.surface.assign(flags.begin()+header,flags.end());
		if (*std::max_element(mesh.surface.begin(),mesh.surface.end())>=64) mesh.surface.clear();
	}
	memcpy(mesh.triangles.data(),raw.data()+header,raw.size()-header);
	for (auto &t : mesh.triangles)
		for (auto &x : t) {
			x = LittleFloat(x);
			if (!(fabs(x)<=16777216)) throw std::runtime_error("invalid OC01 vertex");
		}
	mesh.build(0,mesh.triangles.size());
	mesh.rays.resize(8192);
	return mesh;
}
} // namespace GridOcclusion
