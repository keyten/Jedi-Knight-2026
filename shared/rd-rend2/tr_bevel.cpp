// Copyright (C) 2026 OpenJK contributors. SPDX-License-Identifier: GPL-2.0-or-later
#include "tr_local.h"
#include "tr_bevel.h"
#include "tr_bevel_bake.h"
#include "tr_bevel_cache.h"
#include <cstdio>
#include <string>
#include <new>
#include <memory>
#ifdef _WIN32
#include <windows.h>
#endif

cvar_t *r_bevelNormals;
cvar_t *r_bevelRadius;
cvar_t *r_bevelAtlasScale;

namespace {
using namespace BevelBake;
constexpr size_t MaxBytes=256*1024*1024;
struct Binding {image_t *lightmap,*bevel;};
std::vector<Binding> bindings;
std::string cacheName;

bool SafeComponent(const char* p) {
    if(!p||!*p) return false;
    for(;*p;++p) if(!((*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||(*p>='0'&&*p<='9')||*p=='_'||*p=='-')) return false;
    return true;
}
std::string CacheName(const char* map) {
    return SafeComponent(map)?std::string("cache/bevel/")+map+".bnc":std::string();
}
std::string NativePath(const std::string& relative) {
    char home[MAX_OSPATH]={},game[MAX_QPATH]={};
    ri.Cvar_VariableStringBuffer("fs_homepath",home,sizeof(home));
    ri.Cvar_VariableStringBuffer("fs_game",game,sizeof(game));
    if(!*game) Q_strncpyz(game,"base",sizeof(game));
    if(!*home||!SafeComponent(game)||relative.empty()) return {};
    return std::string(home)+"/"+game+"/"+relative;
}
#ifdef _WIN32
std::wstring Wide(const std::string& p) {
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,p.c_str(),-1,nullptr,0);
    if(!n) return {};
    std::wstring s(size_t(n),L'\0');
    MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,p.c_str(),-1,&s[0],n);
    return s;
}
#endif
FILE* Open(const std::string& p,const char* mode) {
    if(p.empty()) return nullptr;
#ifdef _WIN32
    return _wfopen(Wide(p).c_str(),mode[0]=='r'?L"rb":L"wb");
#else
    return std::fopen(p.c_str(),mode);
#endif
}
bool Remove(const std::string& p) {
    if(p.empty()) return false;
#ifdef _WIN32
    return _wremove(Wide(p).c_str())==0;
#else
    return std::remove(p.c_str())==0;
#endif
}
bool Replace(const std::string& from,const std::string& to) {
#ifdef _WIN32
    return MoveFileExW(Wide(from).c_str(),Wide(to).c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH)!=0;
#else
    return std::rename(from.c_str(),to.c_str())==0;
#endif
}
// Fixed little-endian fields, exact expected length, bounded allocation and a
// payload checksum. Never trust page dimensions or counts supplied by the disk.
bool ReadCache(uint64_t key,std::vector<Page>& pages) {
    std::unique_ptr<FILE,decltype(&std::fclose)> f(Open(NativePath(cacheName),"rb"),&std::fclose);
    return f&&ReadCacheFile(f.get(),key,pages);
}
void WriteCache(uint64_t key,const std::vector<Page>& pages) {
    if(cacheName.empty()||NativePath(cacheName).empty()) return;
    // The VFS makes directories and selects the active mod's writable home.
    // Only publish a complete temporary file; failed writes keep the old cache.
    std::string temp=cacheName+".tmp";
    fileHandle_t f=ri.FS_FOpenFileWrite(temp.c_str(),qfalse);
    if(!f){ri.Printf(PRINT_WARNING,"bevel: cannot write %s\n",temp.c_str());return;}
    bool ok=WriteCacheFile([&](const void* p,size_t n){return ri.FS_Write(p,int(n),f)==int(n);},key,pages);
    ri.FS_FCloseFile(f);
    if(ok) ok=Replace(NativePath(temp),NativePath(cacheName));
    if(!ok){Remove(NativePath(temp));ri.Printf(PRINT_WARNING,"bevel: cache write failed\n");}
}

V3 Vec(const vec3_t v){return {v[0],v[1],v[2]};}
int LightmapPage(const shader_t* s) {
    for(int k=0;k<s->numUnfoggedPasses;++k) {
        const shaderStage_t* stage=s->stages[k];
        if(!stage||stage->glslShaderGroup!=tr.lightallShader||
            (stage->glslShaderIndex&LIGHTDEF_LIGHTTYPE_MASK)!=LIGHTDEF_USE_LIGHTMAP||
            stage->bundle[TB_LIGHTMAP].tcGen!=TCGEN_LIGHTMAP||stage->bundle[TB_LIGHTMAP].numTexMods||
            stage->alphaTestType!=ALPHA_TEST_NONE) continue;
        image_t* image=stage->bundle[TB_LIGHTMAP].image[0];
        for(int p=0;p<tr.numLightmaps;++p) if(image&&image==tr.lightmaps[p]) return p;
    }
    return -1;
}
void Load(world_t* world) {
    cacheName=CacheName(world->baseName);
    int scale=r_bevelAtlasScale->integer;
    GLint limit=0;qglGetIntegerv(GL_MAX_TEXTURE_SIZE,&limit);
    std::vector<Page> pages(size_t(tr.numLightmaps));
    size_t bytes=0;
    for(;;) {
        bytes=0;bool fits=true;
        for(int p=0;p<tr.numLightmaps;++p) {
            pages[p].width=tr.lightmaps[p]->width*scale;
            pages[p].height=tr.lightmaps[p]->height*scale;
            if(pages[p].width<=0||pages[p].height<=0||pages[p].width>limit||pages[p].height>limit) fits=false;
            bytes+=size_t(pages[p].width)*pages[p].height*4;
        }
        if(fits&&bytes<=MaxBytes) break;
        if(scale==1){ri.Printf(PRINT_WARNING,"bevel: base atlas exceeds texture/memory budget\n");return;}
        --scale;
    }
    if(scale!=r_bevelAtlasScale->integer)
        ri.Printf(PRINT_WARNING,"bevel: atlas scale reduced to %d to fit texture/memory budget\n",scale);
    std::vector<Triangle> tris;
    uint64_t key=Hash(&CacheVersion,sizeof(CacheVersion));
    key=Hash(&scale,sizeof(scale),key);
    float radius=r_bevelRadius->value;key=Hash(&radius,sizeof(radius),key);
    key=Hash(world->name,std::strlen(world->name),key);
    for(const auto& p:pages){key=Hash(&p.width,sizeof(p.width),key);key=Hash(&p.height,sizeof(p.height),key);}
    // Only the static main BSP model. Doors/lifts have their own local transforms
    // and are deliberately not written into the static world-space normal atlas.
    for(int i=0;i<world->numWorldSurfaces;++i) {
        const msurface_t& surface=world->surfaces[i];
        if(!surface.data||*(surfaceType_t*)surface.data!=SF_FACE) continue;
        const shader_t* shader=surface.shader;
        if(!shader||shader->isSky||shader->isPortal||shader->numDeforms||shader->cullType==CT_TWO_SIDED||
            shader->sort>SS_OPAQUE||(shader->surfaceFlags&SURF_NODRAW)||!(shader->contentFlags&CONTENTS_SOLID)) continue;
        int page=LightmapPage(shader);if(page<0) continue;
        const auto* s=reinterpret_cast<const srfBspSurface_t*>(surface.data);
        V3 normal=Unit(Vec(surface.cullinfo.plane.normal));
        if(Length(normal)<0.99f) continue;
        for(int k=0;k+2<s->numIndexes;k+=3) {
            Triangle t;t.face=i;t.page=page;t.normal=normal;
            for(int v=0;v<3;++v) {
                const auto& vert=s->verts[s->indexes[k+v]];
                t.p[v]=Vec(vert.xyz);t.uv[v]={vert.lightmap[0][0],vert.lightmap[0][1]};
            }
            key=Hash(t.p,sizeof(t.p),key);key=Hash(t.uv,sizeof(t.uv),key);key=Hash(&t.normal,sizeof(t.normal),key);
            key=Hash(&t.face,sizeof(t.face),key);key=Hash(&t.page,sizeof(t.page),key);
            tris.push_back(t);
        }
    }
    if(tris.empty()||pages.empty()) {ri.Printf(PRINT_ALL,"bevel: no eligible lightmapped faces\n");return;}
    bool hit=ReadCache(key,pages);
    if(!hit) {
        auto strips=FindEdges(tris);
        for(auto& p:pages) {
            p.rgba.assign(size_t(p.width)*p.height*4,128);
            p.coverage.assign(size_t(p.width)*p.height,0);
            for(size_t j=3;j<p.rgba.size();j+=4)p.rgba[j]=255;
        }
        const std::vector<Strip> none;
        // Flat charts also write neutral padding, keeping adjacent charts apart.
        for(const auto& t:tris) {
            auto it=strips.find(t.face);
            Raster(t,it==strips.end()?none:it->second,radius,pages[t.page]);
        }
        WriteCache(key,pages);
        size_t ambiguous=0;
        for(const auto& p:pages) ambiguous+=size_t(std::count(p.coverage.begin(),p.coverage.end(),uint8_t(3)));
        ri.Printf(PRINT_ALL,"bevel: baked %d faces near convex edges; %llu ambiguous UV texels left neutral\n",
            int(strips.size()),static_cast<unsigned long long>(ambiguous));
    }
    for(int p=0;p<tr.numLightmaps;++p) {
        image_t* image=R_CreateImage(va("*bevel_%016llx_%d",static_cast<unsigned long long>(key),p),pages[p].rgba.data(),
            pages[p].width,pages[p].height,IMGTYPE_COLORALPHA,
            IMGFLAG_NOLIGHTSCALE|IMGFLAG_NO_COMPRESSION|IMGFLAG_CLAMPTOEDGE,GL_RGBA8);
        bindings.push_back({tr.lightmaps[p],image});
    }
    ri.Printf(PRINT_ALL,"bevel: %s %s, %.1f MiB, radius %.2f, atlas scale %d\n",
        hit?"cache hit":"generated",cacheName.c_str(),double(bytes)/(1024*1024),radius,scale);
}
} // namespace

bool R_BevelEnabled() {
    if(!r_bevelNormals||!r_bevelNormals->integer||(!r_normalMapping->integer&&!r_specularMapping->integer)) return false;
    GLint units=0;qglGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS,&units);
    return units>TB_BEVELNORMAL;
}
void R_BevelClear(){bindings.clear();cacheName.clear();}
void R_BevelLoadWorld(world_t* world) {
    R_BevelClear();
    cacheName=CacheName(world->baseName);
    if(!R_BevelEnabled()) {
        if(r_bevelNormals->integer)
            ri.Printf(PRINT_WARNING,"bevel: needs normal/specular mapping and at least 18 fragment texture units\n");
        return;
    }
    const int start=ri.Milliseconds();
    try {Load(world);} catch(const std::bad_alloc&) {bindings.clear();ri.Printf(PRINT_WARNING,"bevel: allocation failed, disabled for this map\n");}
    ri.Printf(PRINT_ALL,"bevel: preparation %d ms\n",ri.Milliseconds()-start);
}
void R_BevelCacheDelete_f() {
    if(ri.Cmd_Argc()>2){ri.Printf(PRINT_ALL,"usage: r_bevelCacheDelete [map basename]\n");return;}
    std::string name=ri.Cmd_Argc()==2?CacheName(ri.Cmd_Argv(1)):cacheName;
    if(name.empty()){ri.Printf(PRINT_ALL,"bevel: load a map or supply a plain map basename\n");return;}
    bool removed=Remove(NativePath(name));Remove(NativePath(name+".tmp"));
    ri.Printf(PRINT_ALL,"bevel: %s %s (loaded GPU atlas stays until map reload)\n",removed?"deleted":"could not delete / absent",name.c_str());
}
void RB_BevelBind(const shaderStage_t* stage,UniformDataWriter& uniforms,SamplerBindingsWriter& samplers) {
    // No GL queries in the draw path; the latched permutation owns availability.
    if(!r_bevelNormals->integer) return;
    image_t* image=nullptr;
    if(backEnd.currentEntity==&tr.worldEntity&&tess.shader->numDeforms==0&&
        (stage->glslShaderIndex&LIGHTDEF_LIGHTTYPE_MASK)==LIGHTDEF_USE_LIGHTMAP&&
        stage->bundle[TB_LIGHTMAP].tcGen==TCGEN_LIGHTMAP&&!stage->bundle[TB_LIGHTMAP].numTexMods&&
        stage->alphaTestType==ALPHA_TEST_NONE&&tess.pomMode!=POM_MODE_SHELL) {
        for(const auto& b:bindings) if(b.lightmap==stage->bundle[TB_LIGHTMAP].image[0]) {image=b.bevel;break;}
    }
    if(R_CompareOff(RC_BEVELNORMALS)) image=nullptr; // r_bevelNormalsCompare 2
    uniforms.SetUniformFloat(UNIFORM_BEVELSTRENGTH,image?1.0f:0.0f);
    if(image) samplers.AddStaticImage(image,TB_BEVELNORMAL);
}
