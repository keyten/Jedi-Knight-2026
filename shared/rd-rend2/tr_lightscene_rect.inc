// RX01: static direct light of one nearby rectangle, independent of OD02.
// The SH1 nodes are unchanged. Only the portion represented by the receiver
// evaluation is subtracted, with the exact same visibility and blend weights.
namespace RectGrid {
using V = std::array<double,3>;
using Triangle = std::array<float,9>;
struct Record {
	uint32_t index;
	ObjectResidual direct;
};
static_assert(sizeof(Record) == 112 && sizeof(Triangle) == 36, "RX01 stride");
struct Data {
	int source = -1;
	V center{}, normal{}, right{}, up{}, rgb{};
	double w = 0, h = 0, luminance = 0, range = 0;
	std::vector<Triangle> triangles;
	std::vector<Record> nodes;
};

static V sub(const V &a, const V &b) {
	return {a[0]-b[0],a[1]-b[1],a[2]-b[2]};
}
static double dot(const V &a, const V &b) {
	return a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
}
static V cross(const V &a, const V &b) {
	return {a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};
}

static Data parse(const std::vector<char> &raw, const LightScene::Snapshot &scene,
	const std::string &base, const Layer &layer, size_t count)
{
	checkLayer(raw.size() >= 72 && raw.size() <= (16u<<20) && !memcmp(raw.data(),"RX01",4));
	checkLayer(std::string(raw.data()+4,64) == LightScene::Hash(raw.data()+68,raw.size()-68));
	int32_t bytes;
	memcpy(&bytes,raw.data()+68,4);
	bytes = LittleLong(bytes);
	checkLayer(bytes > 0 && bytes <= 8192 && size_t(bytes) <= raw.size()-72);
	std::unique_ptr<yyjson_doc,decltype(&yyjson_doc_free)> doc(
		yyjson_read(raw.data()+72,bytes,0),yyjson_doc_free);
	checkLayer(bool(doc));
	auto obj = yyjson_doc_get_root(doc.get());
	auto inputs = yyjson_obj_get(obj,"inputs");
	field(inputs,"scene",scene.sha256);
	field(inputs,"bsp",scene.world.bspSha256);
	field(inputs,"base",base);
	field(obj,"layer",layer.payloadHash);
	whole(yyjson_obj_get(obj,"count"),int(count),int(count));
	Data data;
	data.source = whole(yyjson_obj_get(obj,"index"),0,int(scene.sources.size())-1);
	const auto &s = scene.sources[data.source];
	checkLayer(s.kind == "rect" && s.channels[LightScene::Objects] && s.channels[LightScene::Direct]);
	field(obj,"key",s.id);
	// Preserve authored doubles near the emitting plane. Rounding the centre
	// to the renderer's float representation first biases the projected area.
	auto params = yyjson_obj_get(obj,"params");
	checkLayer(yyjson_arr_size(params)==16);
	const float expected[] = {s.center.x,s.center.y,s.center.z,s.direction.x,s.direction.y,s.direction.z,
		s.right.x,s.right.y,s.right.z,s.colorY1.x,s.colorY1.y,s.colorY1.z,
		s.size[0],s.size[1],s.luminanceNits,s.rangeWorld};
	double p[16];
	for (int i=0;i<16;++i) {
		auto v = yyjson_arr_get(params,i);
		p[i] = yyjson_get_num(v);
		checkLayer(yyjson_is_num(v) && std::isfinite(p[i]) && float(p[i]) == expected[i]);
	}
	std::copy_n(p,3,data.center.begin());
	std::copy_n(p+3,3,data.normal.begin());
	std::copy_n(p+6,3,data.right.begin());
	std::copy_n(p+9,3,data.rgb.begin());
	data.up = cross(data.normal,data.right);
	data.w = p[12]*.5; data.h = p[13]*.5;
	data.luminance = p[14]; data.range = p[15];
	checkLayer(data.w>0 && data.h>0 && data.luminance>0 && data.range>0);
	const size_t nt = whole(yyjson_obj_get(obj,"triangles"),0,512);
	const size_t nr = whole(yyjson_obj_get(obj,"rows"),1,int(count));
	checkLayer(raw.size()==72+bytes+nt*sizeof(Triangle)+nr*sizeof(Record));
	const char *ptr = raw.data()+72+bytes;
	data.triangles.resize(nt);
	if (nt) memcpy(data.triangles.data(),ptr,nt*sizeof(Triangle));
	for (auto &tri : data.triangles)
		for (float &f : tri) { f = LittleFloat(f); checkLayer(fabs(f)<=16777216); }
	data.nodes.resize(nr);
	memcpy(data.nodes.data(),ptr+nt*sizeof(Triangle),nr*sizeof(Record));
	int prev = -1;
	for (auto &r : data.nodes) {
		r.index = LittleLong(r.index);
		checkLayer(r.index<count && int(r.index)>prev);
		prev = int(r.index);
		for (auto &band : r.direct.sh)
			for (float &f : band) { f = LittleFloat(f); checkLayer(fabs(f)<=1e10f); }
	}
	return data;
}

static bool intersectsTriangle(const Triangle &t, const V &origin, const V &dir, double limit, double *distance = nullptr)
{
	const V a{t[0],t[1],t[2]};
	const V b = sub({t[3],t[4],t[5]},a), c = sub({t[6],t[7],t[8]},a);
	const V h = cross(dir,c);
	const double det = dot(b,h);
	if (fabs(det)<1e-12) return false;
	const V s = sub(origin,a);
	const double u = dot(s,h)/det;
	if (u<0 || u>1) return false;
	const V q = cross(s,b);
	const double v = dot(dir,q)/det;
	if (v<0 || u+v>1) return false;
	const double hit = dot(c,q)/det;
	if (!(hit>0 && hit<limit)) return false;
	if (distance) *distance = hit;
	return true;
}

static bool blocked(const Data &data, const V &origin, const V &dir, double dist)
{
	for (const auto &t : data.triangles) {
		if (intersectsTriangle(t,origin,dir,dist-.25)) return true;
	}
	return false;
}

// Match bake_grid.samples, including the per-sample solid angle cap and
// the convolved Cartesian SH basis. The return value is the spatial fade.
static float evaluate(const Data &a, const float *origin, ObjectResidual &out)
{
	const V p{origin[0],origin[1],origin[2]}, v = sub(p,a.center);
	const double x = std::max(-a.w,std::min(a.w,dot(v,a.right)));
	const double y = std::max(-a.h,std::min(a.h,dot(v,a.up)));
	V delta;
	for (int k=0;k<3;++k) delta[k] = v[k]-x*a.right[k]-y*a.up[k];
	const double distance = sqrt(dot(delta,delta));
	if (distance>=8) return 0;
	const double gain = std::min(1.,(8-distance)*.25);
	const double height = dot(v,a.normal);
	if (height>0 && distance<a.range) {
		const double radial = 1.-pow(distance/a.range,4.);
		for (int i=0;i<4;++i) {
			V d;
			for (int k=0;k<3;++k)
				d[k] = ((i&1)?-.5:.5)*a.w*a.right[k]+((i&2)?-.5:.5)*a.h*a.up[k]-v[k];
			const double dist = sqrt(dot(d,d));
			if (dist<=.01) continue;
			for (double &z : d) z /= dist;
			if (blocked(a,p,d,dist)) continue;
			const double flux = a.luminance*radial*radial*
				std::min(1.5707963267948966,a.w*a.h*height/(dist*dist*dist));
			const double X=d[0], Y=d[1], Z=d[2], l1=.4886025119*2./3., l2=1.092548431*.25;
			const double basis[] = {.2820947918,l1*X,l1*Y,l1*Z,l2*X*Y,l2*Y*Z,
				.3153915653*.25*(3*Z*Z-1),l2*X*Z,.5462742153*.25*(X*X-Y*Y)};
			for (int j=0;j<9;++j)
				for (int k=0;k<3;++k) out.sh[j][k] += float(flux*basis[j]*a.rgb[k]);
		}
	}
	return float(gain*gain*(3.-2.*gain));
}

static void accumulate(const Data &a, uint32_t index, float weight, ObjectResidual &sum)
{
	auto it = std::lower_bound(a.nodes.begin(),a.nodes.end(),index,
		[](const Record &item,uint32_t key) { return item.index<key; });
	if (it!=a.nodes.end() && it->index==index)
		for (int j=0;j<9;++j) VectorMA(sum.sh[j],weight,it->direct.sh[j],sum.sh[j]);
}
} // namespace RectGrid
