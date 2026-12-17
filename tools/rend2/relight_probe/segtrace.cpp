// Minimal segment occlusion tracer for offline relighting probes.
// Usage: segtrace tris.bin segs.bin out.bin [bsp.bin]
//   tris.bin: float32[N][9]   segs.bin: float32[M][6] (origin, end)
//   out.bin:  uint8[M], 1 when any triangle intersects the open segment.
//   bsp.bin (optional): int32 nNodes, nNodes x {float32 normal[3], dist; int32 child[2]},
//                       int32 nLeafs, uint8 solid[nLeafs]. A segment that passes through a
//                       solid leaf is occluded, as in q3map2's TraceLine (TRACE_LEAF_SOLID).
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <vector>
#include <algorithm>

struct V3 { float x, y, z; };
static inline V3 sub(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
static inline float dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }

struct Tri { V3 a, b, c; };
struct Node { float lo[3], hi[3]; int left, count; };  // count>0: leaf, left = first prim

static std::vector<Tri> tris;
static std::vector<int> idx;
static std::vector<Node> nodes;

static void bounds(int first, int count, float lo[3], float hi[3]) {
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

static int build(int first, int count) {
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

static bool occluded(V3 o, V3 e) {
    V3 d = sub(e, o);
    float len = std::sqrt(dot(d, d));
    if (len < 1e-4f) return false;
    d = {d.x / len, d.y / len, d.z / len};
    V3 inv = {1.f / (d.x == 0 ? 1e-20f : d.x), 1.f / (d.y == 0 ? 1e-20f : d.y), 1.f / (d.z == 0 ? 1e-20f : d.z)};
    // q3map2 ignores hits closer than DEFAULT_INHIBIT_RADIUS (1.5) to the sample
    const float tmax = len - 0.05f, tmin = 1.5f;
    int stack[128], sp = 0;
    stack[sp++] = 0;
    while (sp) {
        const Node &n = nodes[stack[--sp]];
        if (!boxHit(n, o, inv, tmax)) continue;
        if (n.count) {
            for (int i = n.left; i < n.left + n.count; ++i) {
                const Tri &t = tris[idx[i]];
                V3 e1 = sub(t.b, t.a), e2 = sub(t.c, t.a), p = cross(d, e2);
                float det = dot(e1, p);
                if (std::fabs(det) < 1e-9f) continue;
                float id = 1.f / det;
                V3 s = sub(o, t.a);
                float u = dot(s, p) * id;
                if (u < 0.f || u > 1.f) continue;
                V3 q = cross(s, e1);
                float v = dot(d, q) * id;
                if (v < 0.f || u + v > 1.f) continue;
                float tt = dot(e2, q) * id;
                if (tt > tmin && tt < tmax) return true;
            }
        } else {
            int self = (int)(&n - &nodes[0]);
            stack[sp++] = self + 1;
            stack[sp++] = n.left;
        }
    }
    return false;
}

struct BNode { float n[3], d; int c[2]; };
static std::vector<BNode> bnodes;
static std::vector<unsigned char> leafSolid;

static bool solidWalk(int node, double ax, double ay, double az, double bx, double by, double bz) {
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

static std::vector<char> readAll(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(1); }
    fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
    std::vector<char> b(n);
    if (n && fread(b.data(), 1, n, f) != (size_t)n) { perror(path); exit(1); }
    fclose(f);
    return b;
}

int main(int argc, char **argv) {
    if (argc != 4 && argc != 5) { fprintf(stderr, "usage: segtrace tris.bin segs.bin out.bin [bsp.bin]\n"); return 2; }
    if (argc == 5) {
        std::vector<char> bb = readAll(argv[4]);
        int nn; memcpy(&nn, bb.data(), 4);
        bnodes.resize(nn);
        memcpy(bnodes.data(), bb.data() + 4, nn * sizeof(BNode));
        int nl; memcpy(&nl, bb.data() + 4 + nn * sizeof(BNode), 4);
        leafSolid.resize(nl);
        memcpy(leafSolid.data(), bb.data() + 8 + nn * sizeof(BNode), nl);
    }
    std::vector<char> tb = readAll(argv[1]), sb = readAll(argv[2]);
    size_t nt = tb.size() / sizeof(Tri), ns = sb.size() / (6 * sizeof(float));
    tris.resize(nt);
    memcpy(tris.data(), tb.data(), nt * sizeof(Tri));
    idx.resize(nt);
    for (size_t i = 0; i < nt; ++i) idx[i] = (int)i;
    nodes.reserve(nt * 2 / 2 + 16);
    if (nt) build(0, (int)nt);
    const float *seg = (const float *)sb.data();
    std::vector<unsigned char> out(ns, 0);
#pragma omp parallel for schedule(dynamic, 4096)
    for (long i = 0; i < (long)ns; ++i) {
        const float *s = seg + 6 * i;
        bool o = !bnodes.empty() && solidWalk(0, s[0], s[1], s[2], s[3], s[4], s[5]);
        if (!o && nt) o = occluded({s[0], s[1], s[2]}, {s[3], s[4], s[5]});
        out[i] = o ? 1 : 0;
    }
    FILE *f = fopen(argv[3], "wb");
    fwrite(out.data(), 1, ns, f);
    fclose(f);
    return 0;
}
