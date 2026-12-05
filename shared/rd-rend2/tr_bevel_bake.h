// Copyright (C) 2026 OpenJK contributors. SPDX-License-Identifier: GPL-2.0-or-later
// Portable deterministic baker; no renderer, filesystem or GL dependencies.
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <map>
#include <vector>

namespace BevelBake {
struct V3 {
    float x=0, y=0, z=0;
    V3() = default;
    V3(float a,float b,float c):x(a),y(b),z(c){}
    V3 operator+(V3 b)const{return {x+b.x,y+b.y,z+b.z};}
    V3 operator-(V3 b)const{return {x-b.x,y-b.y,z-b.z};}
    V3 operator*(float s)const{return {x*s,y*s,z*s};}
};
inline float Dot(V3 a,V3 b){return a.x*b.x+a.y*b.y+a.z*b.z;}
inline V3 Cross(V3 a,V3 b){return {a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x};}
inline float Length(V3 a){return std::sqrt(Dot(a,a));}
inline V3 Unit(V3 a){float l=Length(a);return l>1e-8f?a*(1/l):V3();}
struct V2 {float x,y; V2(float a=0,float b=0):x(a),y(b){}};
struct Triangle {
    V3 p[3], normal;
    V2 uv[3];
    int face=0, page=0;
};
struct Edge {V3 a,b,normal,center; int face;};
struct Strip {V3 a,b,neighbor;};
using Strips = std::map<int,std::vector<Strip>>;

// Collinear segments share a supporting-line bucket, so split edges and
// T-junctions match without requiring identical BSP vertex records.
inline Strips FindEdges(const std::vector<Triangle>& tris) {
    using Key=std::array<int64_t,6>;
    std::map<Key,std::vector<Edge>> lines;
    for(const auto& t:tris) for(int k=0;k<3;++k) {
        V3 a=t.p[k],b=t.p[(k+1)%3],d=Unit(b-a);
        if(Length(b-a)<0.02f) continue;
        // Choose the dominant component for a stable direction sign.
        float sign=std::fabs(d.x)>=std::fabs(d.y)&&std::fabs(d.x)>=std::fabs(d.z)?d.x:
            (std::fabs(d.y)>=std::fabs(d.z)?d.y:d.z);
        if(sign<0) d=d*(-1);
        V3 m=Cross(a,d);
        Key key={{std::llround(d.x*10000),std::llround(d.y*10000),std::llround(d.z*10000),
            std::llround(m.x*16),std::llround(m.y*16),std::llround(m.z*16)}};
        lines[key].push_back({a,b,t.normal,(t.p[0]+t.p[1]+t.p[2])*(1.0f/3),t.face});
    }
    Strips out;
    for(const auto& bucket:lines) {
        const auto& edges=bucket.second;
        // A pathological line must not turn map loading into quadratic work.
        if(edges.size()>4096) continue;
        for(size_t i=0;i<edges.size();++i) for(size_t j=i+1;j<edges.size();++j) {
            const Edge& a=edges[i]; const Edge& b=edges[j];
            float cosine=Dot(a.normal,b.normal);
            if(a.face==b.face||cosine>0.94f||cosine< -0.5f) continue;
            V3 d=Unit(a.b-a.a);
            if(Length(Cross(b.a-a.a,d))>0.02f||Length(Cross(b.b-a.a,d))>0.02f) continue;
            float lo=std::max(0.0f,std::min(Dot(b.a-a.a,d),Dot(b.b-a.a,d)));
            float hi=std::min(Length(a.b-a.a),std::max(Dot(b.a-a.a,d),Dot(b.b-a.a,d)));
            if(hi-lo<0.02f) continue;
            // Both interiors behind the opposite outward plane: convex only.
            if(Dot(b.center-a.a,a.normal)>=-0.01f||Dot(a.center-b.a,b.normal)>=-0.01f) continue;
            V3 p=a.a+d*lo,q=a.a+d*hi;
            auto append=[&](const Edge& e,V3 neighbor) {
                auto& list=out[e.face];
                for(const auto& s:list) if(Length(s.a-p)<0.02f&&Length(s.b-q)<0.02f&&Dot(s.neighbor,neighbor)>0.999f) return;
                list.push_back({p,q,neighbor});
            };
            append(a,b.normal);append(b,a.normal);
        }
    }
    return out;
}

inline V3 Normal(V3 p,V3 n,const std::vector<Strip>& strips,float radius) {
    V3 slope;
    // No per-texel allocations. Split segments with the same neighboring
    // normal contribute their maximum weight, never a double bevel at a split.
    for(size_t i=0;i<strips.size();++i) {
        V3 neighbor=strips[i].neighbor;
        bool seen=false;
        for(size_t j=0;j<i;++j) if(Dot(strips[j].neighbor,neighbor)>0.9999f) {seen=true;break;}
        if(seen) continue;
        float w=0;
        for(size_t j=i;j<strips.size();++j) {
            const auto& e=strips[j];
            if(Dot(e.neighbor,neighbor)<0.9999f) continue;
            V3 ab=e.b-e.a;
            float t=std::max(0.0f,std::min(1.0f,Dot(p-e.a,ab)/Dot(ab,ab)));
            float distance=Length(p-(e.a+ab*t));
            w=std::max(w,1-distance/radius);
        }
        if(w<=0) continue;
        // Smooth arrival at the flat interior; at the edge, the bisector.
        w=w*w*(3-2*w);
        float c=Dot(n,neighbor);
        slope=slope+(neighbor-n*c)*(w/(1+c));
    }
    return Unit(n+slope);
}
struct Page {int width=0,height=0; std::vector<uint8_t> rgba,coverage;};
inline uint8_t Encode(float x){return uint8_t(std::max(0.0f,std::min(255.0f,std::round(128+x*63.5f))));}
inline float Decode(uint8_t x){return (float(x)-128)/63.5f;}
inline void Raster(const Triangle& t,const std::vector<Strip>& strips,float radius,Page& page) {
    V2 a={t.uv[0].x*page.width,t.uv[0].y*page.height};
    V2 b={t.uv[1].x*page.width,t.uv[1].y*page.height};
    V2 c={t.uv[2].x*page.width,t.uv[2].y*page.height};
    float det=(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
    if(std::fabs(det)<1e-8f) return;
    int x0=std::max(0,int(std::floor(std::min(a.x,std::min(b.x,c.x)))));
    int y0=std::max(0,int(std::floor(std::min(a.y,std::min(b.y,c.y)))));
    int x1=std::min(page.width-1,int(std::ceil(std::max(a.x,std::max(b.x,c.x)))));
    int y1=std::min(page.height-1,int(std::ceil(std::max(a.y,std::max(b.y,c.y)))));
    // One texel conservative coverage provides linear-filter padding at chart
    // boundaries. Clamp barycentrics before evaluating the world-space profile.
    float eu=(std::fabs(c.y-a.y)+std::fabs(c.x-a.x))/std::fabs(det);
    float ev=(std::fabs(b.y-a.y)+std::fabs(b.x-a.x))/std::fabs(det);
    for(int y=std::max(0,y0-1);y<=std::min(page.height-1,y1+1);++y)
    for(int x=std::max(0,x0-1);x<=std::min(page.width-1,x1+1);++x) {
        float px=x+0.5f-a.x,py=y+0.5f-a.y;
        float u=(px*(c.y-a.y)-py*(c.x-a.x))/det;
        float v=((b.x-a.x)*py-(b.y-a.y)*px)/det;
        if(u< -eu||v< -ev||u+v>1+eu+ev) continue;
        size_t pixel=size_t(y)*page.width+x;
        uint8_t priority=u>=0&&v>=0&&u+v<=1?2:1;
        if(!page.coverage.empty()) {
            if(page.coverage[pixel]>priority) continue;
            page.coverage[pixel]=priority;
        }
        u=std::max(0.0f,u);v=std::max(0.0f,v);
        if(u+v>1){float sum=u+v;u/=sum;v/=sum;}
        V3 p=t.p[0]+(t.p[1]-t.p[0])*u+(t.p[2]-t.p[0])*v;
        V3 delta=Normal(p,t.normal,strips,radius)-t.normal;
        size_t at=(size_t(y)*page.width+x)*4;
        page.rgba[at]=Encode(delta.x);page.rgba[at+1]=Encode(delta.y);page.rgba[at+2]=Encode(delta.z);
        page.rgba[at+3]=255;
    }
}
inline uint64_t Hash(const void* bytes,size_t count,uint64_t h=14695981039346656037ull) {
    const auto* p=static_cast<const uint8_t*>(bytes);
    for(size_t i=0;i<count;++i) h=(h^p[i])*1099511628211ull;
    return h;
}
} // namespace BevelBake
