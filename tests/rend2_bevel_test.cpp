#include "tr_bevel_bake.h"
#include "tr_bevel_cache.h"
#include <cstdio>
#include <cstdlib>
using namespace BevelBake;
void Check(bool b,const char* name){if(!b){std::fprintf(stderr,"FAIL %s\n",name);std::exit(1);}}
Triangle Tri(V3 a,V3 b,V3 c,V3 n,int face) {
    Triangle t;t.p[0]=a;t.p[1]=b;t.p[2]=c;t.normal=n;t.face=face;return t;
}
int main(int argc,char** argv) {
    Triangle top=Tri({0,0,0},{16,0,0},{0,16,0},{0,0,1},0);
    Triangle wall=Tri({0,0,0},{0,0,-16},{16,0,0},{0,-1,0},1);
    auto strips=FindEdges({top,wall});
    Check(strips.size()==2&&strips[0].size()==1,"convex shared edge");
    V3 edge=Normal({8,0,0},top.normal,strips[0],4);
    Check(std::fabs(edge.y+0.7071068f)<1e-5f&&std::fabs(edge.z-0.7071068f)<1e-5f,"45 degree bisector");
    Check(Length(Normal({4,5,0},top.normal,strips[0],4)-top.normal)<1e-6f,"flat face interior");
    V3 half=Normal({8,2,0},top.normal,strips[0],4);
    Check(half.y<0&&half.y>edge.y&&half.z>edge.z,"localized smooth profile");
    Triangle coplanar=Tri({16,0,0},{16,16,0},{0,16,0},top.normal,2);
    Check(FindEdges({top,coplanar}).empty(),"coplanar triangulation seam");
    Triangle otherHalf=coplanar;otherHalf.face=top.face;
    Triangle diagonalWall=Tri({16,0,0},{0,16,0},{8,8,-16},Unit({1,1,0}),9);
    Check(FindEdges({top,otherHalf,diagonalWall}).empty(),"intersecting brush cannot bevel an internal diagonal");
    Triangle concave=Tri({0,0,0},{16,0,0},{0,0,16},{0,-1,0},1);
    Check(FindEdges({top,concave}).empty(),"concave edge rejected");
    Triangle split1=Tri({0,0,0},{0,0,-16},{8,0,0},wall.normal,1);
    Triangle split2=Tri({8,0,0},{8,0,-16},{16,0,0},wall.normal,1);
    auto split=FindEdges({top,split1,split2});
    Check(split[0].size()==2,"T-junction partial intervals");
    Check(Length(Normal({8,0,0},top.normal,split[0],4)-edge)<1e-5f,"split edge does not double bevel");
    Triangle separate=wall;for(auto& p:separate.p)p.y-=1;
    Check(FindEdges({top,separate}).empty(),"nearby disconnected wall");
    Page page;page.width=page.height=64;page.rgba.assign(64*64*4,128);page.coverage.assign(64*64,0);
    top.uv[0]={0.125f,0.125f};top.uv[1]={0.875f,0.125f};top.uv[2]={0.125f,0.875f};
    Raster(top,strips[0],4,page);
    size_t nearEdge=(8*64+25)*4,interior=(30*64+20)*4;
    Check(Decode(page.rgba[nearEdge+1])< -0.5f,"baked edge texels change normal");
    Check(page.rgba[interior]==128&&page.rgba[interior+1]==128&&page.rgba[interior+2]==128,"interior exact neutral");
    Check(page.rgba[0]==128&&page.coverage[0]==0,"unrelated atlas area untouched");
    Page aliased=page;
    Triangle sharedChart=top;sharedChart.face=7;
    for(auto& p:sharedChart.p)p=p+V3(1000,1000,0);
    Raster(sharedChart,{},4,aliased);
    Check(aliased.rgba[nearEdge+1]==128&&aliased.coverage[nearEdge/4]==3,"shared lightmap UVs with incompatible bevels stay neutral");
    Raster(top,strips[0],4,aliased);
    Check(aliased.rgba[nearEdge+1]==128,"later triangles cannot overwrite an ambiguous texel");
    Check(Decode(128)==0,"exact neutral decode");
    std::vector<Page> saved(1);saved[0]=page;
    std::vector<uint8_t> encoded;
    Check(WriteCacheFile([&](const void* p,size_t n){const auto* b=static_cast<const uint8_t*>(p);encoded.insert(encoded.end(),b,b+n);return true;},123,saved),"cache encode");
    auto read=[&](const std::vector<uint8_t>& data,uint64_t key,std::vector<Page>& pages) {
        FILE* f=std::tmpfile();Check(f!=nullptr,"temporary cache file");
        std::fwrite(data.data(),1,data.size(),f);std::rewind(f);
        bool ok=ReadCacheFile(f,key,pages);std::fclose(f);return ok;
    };
    std::vector<Page> loaded(1);loaded[0].width=loaded[0].height=64;
    Check(read(encoded,123,loaded)&&loaded[0].rgba==page.rgba,"disk cache round trip");
    Check(!read(encoded,124,loaded),"changed geometry/settings key rejected");
    auto corrupt=encoded;corrupt.back()^=1;
    Check(!read(corrupt,123,loaded),"payload corruption rejected");
    corrupt=encoded;corrupt.resize(20);Check(!read(corrupt,123,loaded),"truncated header rejected");
    corrupt=encoded;corrupt.pop_back();Check(!read(corrupt,123,loaded),"truncated payload rejected");
    corrupt=encoded;corrupt[32]=255;Check(!read(corrupt,123,loaded),"untrusted dimensions rejected");
    corrupt=encoded;corrupt.push_back(1);Check(!read(corrupt,123,loaded),"trailing bytes rejected");
    Check(!WriteCacheFile([](const void*,size_t){return false;},123,saved),"write failure reported");
    if(argc==2) {
        FILE* f=std::fopen(argv[1],"wb");Check(f!=nullptr,"open GPU fixture");
        Check(std::fwrite(page.rgba.data(),1,page.rgba.size(),f)==page.rgba.size(),"write GPU fixture");std::fclose(f);
    }
    std::puts("PASS convex/flat/concave/disconnected/T-junction/profile/atlas isolation/cache round-trip/invalidation/corruption/truncation/write failure");
}
