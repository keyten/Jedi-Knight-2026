// Optional packet accelerator for 08C. Inputs come from grid_positions.Space.
// Results are checked against its scalar segment tests by the audit.
#include <algorithm>
#include <cstdint>

namespace {
struct Tree {
    const double *planes;
    const int32_t *nodes, *leaves, *refs, *offsets;
    const double *sides;

    static double distance(const double *plane, const double *x) {
        return plane[0]*x[0]+plane[1]*x[1]+plane[2]*x[2]-plane[3];
    }
    bool blocked(int node, const double *p, const double *q) const {
        while (node >= 0) {
            auto n = nodes+node*9;
            const double *plane = planes+n[0]*4;
            double a = distance(plane,p), b = distance(plane,q);
            if (std::min(a,b) >= .00001) node = n[1];
            else if (std::max(a,b) <= -.00001) node = n[2];
            else {
                if (blocked(n[1],p,q)) return true;
                node = n[2];
            }
        }
        auto leaf = leaves+(~node)*12;
        for (int j=0; j<leaf[11]; ++j) {
            const int id = refs[leaf[10]+j];
            int start = offsets[id], end = offsets[id+1];
            if (start == end) continue;
            double lo = 0, hi = 1;
            for (int k=start; k<end; ++k) {
                const double *s = sides+k*4;
                double a = distance(s,p), b = distance(s,q);
                if (a > 0 && b > 0) { hi = -1; break; }
                if (b > a) hi = std::min(hi, a/(a-b));
                if (b < a) lo = std::max(lo, a/(a-b));
                if (lo > hi) break;
            }
            if (hi > 1e-6 && lo <= hi) return true;
        }
        return false;
    }
};
}

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif
extern "C" API void campaign_blocked(int count, const double *p, const double *q,
    const double *planes, const int32_t *nodes, const int32_t *leaves, const int32_t *refs,
    const int32_t *offsets, const double *sides, uint8_t *result)
{
    Tree tree{planes,nodes,leaves,refs,offsets,sides};
    for (int i=0; i<count; ++i) result[i] = tree.blocked(0,p+i*3,q+i*3);
}
