// Exact early-outs for grid_positions.place. Leave all contacts to the canonical solver.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <vector>

struct Space {
    const double *planes;
    const int32_t *nodes, *leaves, *refs, *offsets;
    const double *sides;

    static double distance(const double *v, const double *p) {
        return v[0]*p[0]+v[1]*p[1]+v[2]*p[2]-v[3];
    }

    // -1 uncertain, 0 inside solid or outside playable leaves, 1 clear.
    int classify(const double *p, std::vector<int> &stack) const {
        stack.clear();
        stack.push_back(0);
        bool contact = false;
        while (!stack.empty()) {
            int node = stack.back();
            stack.pop_back();
            while (node >= 0) {
                auto row = nodes+9*node;
                double d = distance(planes+4*row[0],p);
                if (std::abs(std::abs(d)-2.01) < 1e-8) return -1;
                if (d >= -2.01 && d <= 2.01) stack.push_back(row[2]);
                node = row[d < -2.01 ? 2 : 1];
            }
            auto leaf = leaves+12*(~node);
            for (int k=0; k<leaf[11]; ++k) {
                int id = refs[leaf[10]+k];
                if (offsets[id] == offsets[id+1]) continue;
                double maximum = -1e30;
                for (int j=offsets[id]; j<offsets[id+1] && maximum <= .0100001; ++j)
                    maximum = std::max(maximum,distance(sides+4*j,p));
                if (maximum < -.0000011) return 0;
                if (maximum <= .0100001) contact = true;
            }
        }
        if (contact) return -1;
        int node = 0;
        while (node >= 0) {
            auto row = nodes+9*node;
            auto plane = planes+4*row[0];
            double d = distance(plane,p);
            if (std::abs(d) < 1e-8 && std::abs(plane[0])+std::abs(plane[1])+std::abs(plane[2]) != 1.)
                return -1;
            node = row[d >= 0 ? 1 : 2];
        }
        auto leaf = leaves+12*(~node);
        return leaf[0]>=0 && leaf[1]>=0;
    }
};

extern "C" __declspec(dllexport) void classify_grid(int n, const double *points, const double *planes,
        const int32_t *nodes, const int32_t *leaves, const int32_t *refs, const int32_t *offsets,
        const double *sides, int8_t *flags) {
    Space space{planes,nodes,leaves,refs,offsets,sides};
    std::vector<int> stack;
    for (int i=0; i<n; ++i) flags[i] = int8_t(space.classify(points+3*i,stack));
}
