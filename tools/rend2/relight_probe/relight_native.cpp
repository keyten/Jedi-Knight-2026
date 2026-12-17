// In-process segment tracer and fused point/spot light responses for the relighting solver (native.py).
//
// The tracer is segtrace.cpp's BVH and solid-leaf walk with the same code, so occlusion results are
// identical to the segtrace.exe path: build once per triangle set, trace from numpy buffers, no files.
// rn_responses computes forward.geometric for many lights (double precision, the same operations in the
// same order as the numpy code) and traces each surviving luxel origin -> light origin, in parallel over
// lights. Build (w64devkit g++; -ffp-contract=off keeps a*b+c from being fused, as numpy does not fuse):
//   g++ -O2 -fopenmp -ffp-contract=off -shared -static -o build/relight-probe/relight_native.dll relight_native.cpp
// native.py rebuilds the DLL when this file is newer than it.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <cstdint>
#include <vector>
#include <algorithm>
#include <omp.h>

#define RN_API extern "C" __declspec(dllexport)

namespace {

struct V3 { float x, y, z; };
inline V3 sub(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }

struct Tri { V3 a, b, c; };
struct Node { float lo[3], hi[3]; int left, count; };  // count>0: leaf, left = first prim

// Last occluding triangle of this thread (shadow cache). A segment is tested against it first; the hit
// counts only if the leaf and every ancestor box pass boxHit as well, which is exactly the condition under
// which the full traversal would test that triangle. So the result is the same, only found sooner.
struct HitCache { int node = -1, prim = -1; };

// ---- BVH: segtrace.cpp, with the globals moved into a struct ---------------------------------------
struct Bvh {
    std::vector<Tri> tris;
    std::vector<int> idx;
    std::vector<Node> nodes;
    std::vector<int> parent;

    void bounds(int first, int count, float lo[3], float hi[3]) const {
        for (int k = 0; k < 3; ++k) { lo[k] = 1e30f; hi[k] = -1e30f; }
        for (int i = first; i < first + count; ++i) {
            const Tri &t = tris[idx[i]];
            const V3 *p[3] = {&t.a, &t.b, &t.c};
            for (int j = 0; j < 3; ++j) {
                const float v[3] = {p[j]->x, p[j]->y, p[j]->z};
                for (int k = 0; k < 3; ++k) { lo[k] = std::min(lo[k], v[k]); hi[k] = std::max(hi[k], v[k]); }
            }
        }
    }

    int build(int first, int count) {
        Node n;
        bounds(first, count, n.lo, n.hi);
        int self = (int)nodes.size();
        nodes.push_back(n);
        if (count <= 4) { nodes[self].left = first; nodes[self].count = count; return self; }
        int axis = 0;
        float ext[3] = {n.hi[0] - n.lo[0], n.hi[1] - n.lo[1], n.hi[2] - n.lo[2]};
        if (ext[1] > ext[axis]) axis = 1;
        if (ext[2] > ext[axis]) axis = 2;
        auto cen = [&](int i) {
            const Tri &t = tris[i];
            const float a[3] = {t.a.x, t.a.y, t.a.z}, b[3] = {t.b.x, t.b.y, t.b.z}, c[3] = {t.c.x, t.c.y, t.c.z};
            return a[axis] + b[axis] + c[axis];
        };
        int mid = first + count / 2;
        std::nth_element(idx.begin() + first, idx.begin() + mid, idx.begin() + first + count,
                         [&](int l, int r) { return cen(l) < cen(r); });
        int l = build(first, mid - first);
        int r = build(mid, first + count - mid);
        (void)l;
        nodes[self].left = r;  // left child is self+1, right child stored here
        nodes[self].count = 0;
        return self;
    }

    static inline bool boxHit(const Node &n, V3 o, V3 inv, float tmax) {
        float t0 = 0.f, t1 = tmax;
        const float oo[3] = {o.x, o.y, o.z}, ii[3] = {inv.x, inv.y, inv.z};
        for (int k = 0; k < 3; ++k) {
            float a = (n.lo[k] - oo[k]) * ii[k], b = (n.hi[k] - oo[k]) * ii[k];
            if (a > b) std::swap(a, b);
            t0 = std::max(t0, a); t1 = std::min(t1, b);
            if (t0 > t1) return false;
        }
        return true;
    }

    inline bool triHit(const Tri &t, V3 o, V3 d, float tmin, float tmax) const {
        V3 e1 = sub(t.b, t.a), e2 = sub(t.c, t.a), p = cross(d, e2);
        float det = dot(e1, p);
        if (std::fabs(det) < 1e-9f) return false;
        float id = 1.f / det;
        V3 s = sub(o, t.a);
        float u = dot(s, p) * id;
        if (u < 0.f || u > 1.f) return false;
        V3 q = cross(s, e1);
        float v = dot(d, q) * id;
        if (v < 0.f || u + v > 1.f) return false;
        float tt = dot(e2, q) * id;
        return tt > tmin && tt < tmax;
    }

    void link() {
        parent.assign(nodes.size(), -1);
        for (int i = 0; i < (int)nodes.size(); ++i)
            if (!nodes[i].count) { parent[i + 1] = i; parent[nodes[i].left] = i; }
    }

    bool occluded(V3 o, V3 e, HitCache *hc = nullptr) const {
        V3 d = sub(e, o);
        float len = std::sqrt(dot(d, d));
        if (len < 1e-4f) return false;
        d = {d.x / len, d.y / len, d.z / len};
        V3 inv = {1.f / (d.x == 0 ? 1e-20f : d.x), 1.f / (d.y == 0 ? 1e-20f : d.y), 1.f / (d.z == 0 ? 1e-20f : d.z)};
        // q3map2 ignores hits closer than DEFAULT_INHIBIT_RADIUS (1.5) to the sample
        const float tmax = len - 0.05f, tmin = 1.5f;
        if (hc && hc->node >= 0 && triHit(tris[idx[hc->prim]], o, d, tmin, tmax)) {
            int k = hc->node;
            while (k >= 0 && boxHit(nodes[k], o, inv, tmax)) k = parent[k];
            if (k < 0) return true;
        }
        int stack[128], sp = 0;
        stack[sp++] = 0;
        while (sp) {
            const Node &n = nodes[stack[--sp]];
            if (!boxHit(n, o, inv, tmax)) continue;
            if (n.count) {
                for (int i = n.left; i < n.left + n.count; ++i) {
                    if (triHit(tris[idx[i]], o, d, tmin, tmax)) {
                        if (hc) { hc->node = (int)(&n - &nodes[0]); hc->prim = i; }
                        return true;
                    }
                }
            } else {
                int self = (int)(&n - &nodes[0]);
                stack[sp++] = self + 1;
                stack[sp++] = n.left;
            }
        }
        return false;
    }
};

// ---- solid BSP leaves: segtrace.cpp solidWalk ---------------------------------------------------------
struct BNode { float n[3], d; int c[2]; };
struct Tree {
    std::vector<BNode> bnodes;
    std::vector<unsigned char> leafSolid;

    bool solidWalk(int node, double ax, double ay, double az, double bx, double by, double bz) const {
        for (;;) {
            if (node < 0) return leafSolid[-node - 1] != 0;
            const BNode &n = bnodes[node];
            double da = n.n[0] * ax + n.n[1] * ay + n.n[2] * az - n.d;
            double db = n.n[0] * bx + n.n[1] * by + n.n[2] * bz - n.d;
            if (da >= 0 && db >= 0) { node = n.c[0]; continue; }
            if (da < 0 && db < 0) { node = n.c[1]; continue; }
            double f = da / (da - db);
            double mx = ax + (bx - ax) * f, my = ay + (by - ay) * f, mz = az + (bz - az) * f;
            int side = da < 0 ? 1 : 0;
            if (solidWalk(n.c[side], ax, ay, az, mx, my, mz)) return true;
            ax = mx; ay = my; az = mz;
            node = n.c[1 - side];
        }
    }
};

// segtrace main(): solid walk first (when a tree with nodes is given), then the triangles
inline bool segOccluded(const Bvh *bvh, const Tree *tree, const float s[6], HitCache *hc) {
    bool o = tree && !tree->bnodes.empty() && tree->solidWalk(0, s[0], s[1], s[2], s[3], s[4], s[5]);
    if (!o && bvh && !bvh->tris.empty()) o = bvh->occluded({s[0], s[1], s[2]}, {s[3], s[4], s[5]}, hc);
    return o;
}

struct Result {
    std::vector<int64_t> indptr;
    std::vector<int32_t> idx;
    std::vector<float> val;
};

}  // namespace

RN_API void *rn_bvh_create(const float *tris, int64_t nt) {
    Bvh *b = new Bvh;
    b->tris.resize((size_t)nt);
    if (nt) memcpy(b->tris.data(), tris, (size_t)nt * sizeof(Tri));
    b->idx.resize((size_t)nt);
    for (int64_t i = 0; i < nt; ++i) b->idx[(size_t)i] = (int)i;
    b->nodes.reserve((size_t)nt * 2 / 2 + 16);
    if (nt) b->build(0, (int)nt);
    b->link();
    return b;
}

RN_API void rn_bvh_free(void *h) { delete (Bvh *)h; }

// bytes: solid_tree() layout (int32 nNodes, nNodes x BNode, int32 nLeafs, uint8 solid[nLeafs])
RN_API void *rn_tree_create(const unsigned char *bytes, int64_t len) {
    Tree *t = new Tree;
    int nn; memcpy(&nn, bytes, 4);
    t->bnodes.resize(nn);
    memcpy(t->bnodes.data(), bytes + 4, nn * sizeof(BNode));
    int nl; memcpy(&nl, bytes + 4 + nn * sizeof(BNode), 4);
    t->leafSolid.resize(nl);
    memcpy(t->leafSolid.data(), bytes + 8 + nn * sizeof(BNode), nl);
    (void)len;
    return t;
}

RN_API void rn_tree_free(void *h) { delete (Tree *)h; }

RN_API int rn_threads(void) { return omp_get_max_threads(); }

// segs: float32[M][6] (origin, end); out: uint8[M]
RN_API void rn_trace(const void *bvh, const void *tree, const float *seg, int64_t ns, unsigned char *out) {
    const Bvh *b = (const Bvh *)bvh;
    const Tree *t = (const Tree *)tree;
#pragma omp parallel
    {
        HitCache hc;
#pragma omp for schedule(dynamic, 4096)
        for (long long i = 0; i < (long long)ns; ++i) out[i] = segOccluded(b, t, seg + 6 * i, &hc) ? 1 : 0;
    }
}

// Fused forward.responses for point and spot lights.
//   pos, nrm, org: double[N][3] (scene.pos, scene.nrm, scene.org)
//   origin, normal: double[L][3]; photons, rbd: double[L]; spot: uint8[L] (1 = spot cone)
// Per light, the luxels with geometric() > cut whose org -> light origin segment (float32, as written by
// trace_segments) is not occluded. Returns a Result handle; read it with rn_result_* and free it.
RN_API void *rn_responses(const void *bvh, const void *tree, const double *pos, const double *nrm, const double *org, int64_t N,
                          const double *origin, const double *photons, const unsigned char *spot, const double *normal,
                          const double *rbd, int64_t L, int envelope, double cut) {
    const Bvh *b = (const Bvh *)bvh;
    const Tree *t = (const Tree *)tree;
    Result *res = new Result;
    res->indptr.assign((size_t)L + 1, 0);
    int nth = omp_get_max_threads();
    struct Span { int64_t light, start, count; };
    std::vector<std::vector<int32_t>> tidx(nth);
    std::vector<std::vector<float>> tval(nth);
    std::vector<std::vector<Span>> tspan(nth);
    // Luxels are visited in Morton order of their trace origins, so consecutive segments of one light are
    // neighbours and the shadow cache hits. Each light's survivors are sorted back to ascending luxel index.
    std::vector<int32_t> perm((size_t)N);
    {
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (int64_t i = 0; i < N; ++i)
            for (int k = 0; k < 3; ++k) { lo[k] = std::min(lo[k], org[3 * i + k]); hi[k] = std::max(hi[k], org[3 * i + k]); }
        std::vector<std::pair<uint64_t, int32_t>> key((size_t)N);
        for (int64_t i = 0; i < N; ++i) {
            uint64_t m = 0;
            for (int k = 0; k < 3; ++k) {
                double f = hi[k] > lo[k] ? (org[3 * i + k] - lo[k]) / (hi[k] - lo[k]) : 0.0;
                uint64_t q = (uint64_t)std::min(std::max(f * 2097151.0, 0.0), 2097151.0);
                for (int bit = 0; bit < 21; ++bit) m |= ((q >> bit) & 1ull) << (3 * bit + k);
            }
            key[(size_t)i] = {m, (int32_t)i};
        }
        std::sort(key.begin(), key.end());
        for (int64_t i = 0; i < N; ++i) perm[(size_t)i] = key[(size_t)i].second;
    }
#pragma omp parallel num_threads(nth)
    {
        std::vector<std::pair<int32_t, float>> hit;
        int me = omp_get_thread_num();
        std::vector<int32_t> &oi = tidx[me];
        std::vector<float> &ov = tval[me];
        std::vector<Span> &os = tspan[me];
        HitCache hc;
#pragma omp for schedule(dynamic, 1)
        for (long long c = 0; c < (long long)L; ++c) {
            const double ox = origin[3 * c], oy = origin[3 * c + 1], oz = origin[3 * c + 2];
            const double ph = photons[c];
            const bool isSpot = spot[c] != 0;
            const double nx = normal[3 * c], ny = normal[3 * c + 1], nz = normal[3 * c + 2], rb = rbd[c];
            const float e[3] = {(float)ox, (float)oy, (float)oz};
            const int64_t start = (int64_t)oi.size();
            hit.clear();
            for (long long j = 0; j < (long long)N; ++j) {
                const long long i = perm[(size_t)j];
                const double px = pos[3 * i], py = pos[3 * i + 1], pz = pos[3 * i + 2];
                // forward.geometric, operation for operation (numpy sums 3 terms left to right)
                const double dx = ox - px, dy = oy - py, dz = oz - pz;
                const double d = std::sqrt(dx * dx + dy * dy + dz * dz);
                const double dd = std::max(d, 16.0);
                const double cs = (dx * nrm[3 * i] + dy * nrm[3 * i + 1] + dz * nrm[3 * i + 2]) / std::max(d, 1e-6);
                const double inv = ph / (dd * dd);
                double add = inv * (cs < 0.0 ? 0.0 : cs);       // np.clip(cos, 0.0, None)
                if (envelope && inv < 1.0) add = 0.0;
                if (isSpot) {
                    const double dbn = -(dx * nx + dy * ny + dz * nz);
                    const double rad = rb * dbn;
                    const double ex = px - (ox + dbn * nx), ey = py - (oy + dbn * ny), ez = pz - (oz + dbn * nz);
                    const double sr = std::sqrt(ex * ex + ey * ey + ez * ez);
                    if ((dbn < 0) || (sr >= rad)) add = 0.0;
                    if (sr > rad - 32.0) {
                        double f = (rad - sr) / 32.0;
                        f = f < 0.0 ? 0.0 : (f > 1.0 ? 1.0 : f);    // np.clip(x, 0, 1)
                        add *= f;
                    }
                }
                if (!(add > cut)) continue;
                const float s[6] = {(float)org[3 * i], (float)org[3 * i + 1], (float)org[3 * i + 2], e[0], e[1], e[2]};
                if (segOccluded(b, t, s, &hc)) continue;
                hit.push_back({(int32_t)i, (float)add});
            }
            std::sort(hit.begin(), hit.end(), [](const std::pair<int32_t, float> &l, const std::pair<int32_t, float> &r) { return l.first < r.first; });
            for (const auto &h : hit) { oi.push_back(h.first); ov.push_back(h.second); }
            os.push_back({(int64_t)c, start, (int64_t)oi.size() - start});
        }
    }
    std::vector<const Span *> where((size_t)L, nullptr);
    std::vector<int> owner((size_t)L, 0);
    for (int k = 0; k < nth; ++k)
        for (const Span &s : tspan[k]) { where[(size_t)s.light] = &s; owner[(size_t)s.light] = k; }
    for (int64_t c = 0; c < L; ++c) res->indptr[(size_t)c + 1] = res->indptr[(size_t)c] + where[(size_t)c]->count;
    const int64_t tot = res->indptr[(size_t)L];
    res->idx.resize((size_t)tot);
    res->val.resize((size_t)tot);
#pragma omp parallel for schedule(static)
    for (long long c = 0; c < (long long)L; ++c) {
        const Span *s = where[(size_t)c];
        const int k = owner[(size_t)c];
        if (s->count) {
            memcpy(res->idx.data() + res->indptr[(size_t)c], tidx[k].data() + s->start, (size_t)s->count * sizeof(int32_t));
            memcpy(res->val.data() + res->indptr[(size_t)c], tval[k].data() + s->start, (size_t)s->count * sizeof(float));
        }
    }
    return res;
}

RN_API int64_t rn_result_nnz(const void *h) { return ((const Result *)h)->indptr.back(); }

RN_API void rn_result_copy(const void *h, int64_t *indptr, int32_t *idx, float *val) {
    const Result *r = (const Result *)h;
    memcpy(indptr, r->indptr.data(), r->indptr.size() * sizeof(int64_t));
    if (!r->idx.empty()) {
        memcpy(idx, r->idx.data(), r->idx.size() * sizeof(int32_t));
        memcpy(val, r->val.data(), r->val.size() * sizeof(float));
    }
}

RN_API void rn_result_free(void *h) { delete (Result *)h; }
