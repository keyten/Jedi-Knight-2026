// Reuse the offline probe BVH, with nearest-hit IDs for inspection and sky visibility.
#define main relight_segtrace_cli
#include "../../tools/rend2/relight_probe/segtrace.cpp"
#undef main
extern "C" __declspec(dllexport) void scene(int count,const Tri *mesh) {
    tris.assign(mesh,mesh+count);
    idx.resize(count);
    for(int i=0;i<count;++i) idx[i]=i;
    nodes.clear();
    if(count) build(0,count);
}

static int nearest(V3 o,V3 d,float &best) {
        V3 inv={1.f/(d.x?d.x:1e-20f),1.f/(d.y?d.y:1e-20f),1.f/(d.z?d.z:1e-20f)};
        int stack[128]={}, sp=nodes.empty()?0:1, hit=-1;
        while(sp){
            int j=stack[--sp];
            const Node &node=nodes[j];
            if(!boxHit(node,o,inv,best)) continue;
            if(!node.count){stack[sp++]=j+1; stack[sp++]=node.left; continue;}
            for(int i=node.left;i<node.left+node.count;++i){
                int id=idx[i];
                const Tri &t=tris[id];
                V3 a=sub(t.b,t.a),b=sub(t.c,t.a),p=cross(d,b),s=sub(o,t.a);
                float det=dot(a,p);
                if(std::fabs(det)<1.e-9f) continue;
                float u=dot(s,p)/det;
                if(u<0||u>1) continue;
                V3 q=cross(s,a);
                float v=dot(d,q)/det;
                if(v<0||u+v>1) continue;
                float depth=dot(b,q)/det;
                if(depth>.02f && depth<best){best=depth; hit=id;}
            }
        }
        return hit;
}

extern "C" __declspec(dllexport) void cast(int count,const V3 *origins,const V3 *dirs,
                                          int *ids,float *dist) {
#pragma omp parallel for schedule(dynamic,1024)
    for(int ray=0;ray<count;ray++){
        ids[ray]=nearest(origins[ray],dirs[ray],dist[ray]);
    }
}

#include "lighting.h"
