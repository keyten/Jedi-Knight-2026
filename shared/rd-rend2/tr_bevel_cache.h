// Portable streaming cache codec. Dimensions always come from the current map.
#pragma once
#include "tr_bevel_bake.h"
#include <cstdio>

namespace BevelBake {
constexpr uint32_t CacheVersion=3;
inline void Put(std::vector<uint8_t>& out,uint64_t v,int bytes) {
    for(int k=0;k<bytes;++k) out.push_back(uint8_t(v>>(8*k)));
}
inline uint64_t Get(const uint8_t* p,int bytes) {
    uint64_t v=0;for(int k=0;k<bytes;++k)v|=uint64_t(p[k])<<(8*k);return v;
}
inline bool ReadCacheFile(FILE* f,uint64_t key,std::vector<Page>& pages) {
    uint8_t header[32]={};
    bool ok=std::fread(header,1,sizeof(header),f)==sizeof(header)&&
        !std::memcmp(header,"R2BV",4)&&Get(header+4,4)==CacheVersion&&Get(header+8,8)==key&&Get(header+16,4)==pages.size();
    uint64_t checksum=14695981039346656037ull;
    for(auto& p:pages) {
        if(!ok) break;
        uint8_t dims[8]={};ok=std::fread(dims,1,8,f)==8&&Get(dims,4)==uint64_t(p.width)&&Get(dims+4,4)==uint64_t(p.height);
        if(!ok) break;
        p.rgba.resize(size_t(p.width)*p.height*4);
        ok=std::fread(p.rgba.data(),1,p.rgba.size(),f)==p.rgba.size();
        checksum=Hash(p.rgba.data(),p.rgba.size(),checksum);
    }
    return ok&&checksum==Get(header+24,8)&&std::fgetc(f)==EOF;
}
template<class Write> bool WriteCacheFile(Write write,uint64_t key,const std::vector<Page>& pages) {
    uint64_t checksum=14695981039346656037ull;
    for(const auto& p:pages) checksum=Hash(p.rgba.data(),p.rgba.size(),checksum);
    std::vector<uint8_t> header={'R','2','B','V'};
    Put(header,CacheVersion,4);Put(header,key,8);Put(header,pages.size(),4);Put(header,0,4);Put(header,checksum,8);
    if(!write(header.data(),header.size())) return false;
    for(const auto& p:pages) {
        std::vector<uint8_t> dims;Put(dims,p.width,4);Put(dims,p.height,4);
        if(!write(dims.data(),dims.size())||!write(p.rgba.data(),p.rgba.size())) return false;
    }
    return true;
}
} // namespace BevelBake
