// Compile standalone with a C++11 compiler; exercises the production map-load bake.
#include "../../shared/rd-rend2/tr_waterflow.h"
#include <cassert>
#include <chrono>
#include <cstdio>

int main()
{
    const int n = 96;
    std::vector<unsigned char> mask(n*n, 0);
    // L-shaped channel: a body-wide diagonal vector would cross both banks.
    for (int y=8; y<82; ++y) for (int x=8; x<30; ++x) mask[y*n+x]=1;
    for (int y=60; y<82; ++y) for (int x=8; x<88; ++x) mask[y*n+x]=1;
    const float diagonal[2] = { .70710678f, .70710678f };
    std::vector<float> guide;
    R_WaterChannelGuide(mask,n,n,8,8,diagonal,guide);
    auto at=[&](int x,int y,int axis) { return guide[(y*n+x)*2+axis]; };
    assert(at(19,38,1) > .96f && std::fabs(at(19,38,0)) < .28f);
    assert(at(60,71,0) > .96f && std::fabs(at(60,71,1)) < .28f);
    for(int i=0;i<n*n;++i) {
        assert(std::isfinite(guide[i*2]) && std::isfinite(guide[i*2+1]));
        if(!mask[i]) assert(guide[i*2]==0 && guide[i*2+1]==0);
    }
    // A solid island splits and reunites the flow, including behind it.
    std::fill(mask.begin(),mask.end(),0);
    for(int y=12;y<84;++y) for(int x=4;x<92;++x) mask[y*n+x]=1;
    for(int y=32;y<64;++y) for(int x=40;x<56;++x) mask[y*n+x]=0;
    const float east[2]={1,0};
    R_WaterChannelGuide(mask,n,n,8,12,east,guide);
    assert(at(32,28,1)<-.08f && at(32,68,1)>.08f);
    assert(at(64,28,1)>.08f && at(64,68,1)<-.08f);
    assert(at(70,48,0)>.95f);
    // Disconnected tiny fragments stay finite and do not contaminate a channel.
    mask[0]=1;
    R_WaterChannelGuide(mask,n,n,8,12,east,guide);
    assert(at(0,0,0)==1 && at(0,0,1)==0);
    const auto start=std::chrono::steady_clock::now();
    std::vector<unsigned char> big(256*256,1);
    R_WaterChannelGuide(big,256,256,8,8,east,guide);
    const double ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-start).count();
    std::printf("PASS: channel bend, island split/rejoin, anisotropic cells, dry mask, isolated fragment; 256x256 straight bake %.2f ms\n",ms);
}
