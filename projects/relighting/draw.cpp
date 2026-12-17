// Offline orthographic model inspector. Texture = base RGB + glow RGB.
#include <cmath>
#include <algorithm>
extern "C" __declspec(dllexport) void draw(int n, float* pixels, int count,
    const float* triangles, int w, int h, const unsigned char* tex) {
    for (int i=0; i<count; ++i) {
        const float *a=triangles+15*i, *b=a+5, *c=b+5;
        float dx=b[0]-a[0], dy=b[1]-a[1], ex=c[0]-a[0], ey=c[1]-a[1];
        float det=dx*ey-dy*ex;
        if (std::abs(det)<1.e-6f) continue;
        float dz=b[2]-a[2], ez=c[2]-a[2];
        float nx=dy*ez-dz*ey, ny=dz*ex-dx*ez;
        float light=.47f+.53f*std::abs((det-.45f*ny-.25f*nx)/std::sqrt(nx*nx+ny*ny+det*det));
        int x1=std::min(n-1,int(std::max({a[0],b[0],c[0]})));
        int y1=std::min(n-1,int(std::max({a[1],b[1],c[1]})));
        for (int y=std::max(0,int(std::min({a[1],b[1],c[1]}))); y<=y1; ++y)
        for (int x=std::max(0,int(std::min({a[0],b[0],c[0]}))); x<=x1; ++x) {
            float u=((x-a[0])*ey-(y-a[1])*ex)/det, v=((y-a[1])*dx-(x-a[0])*dy)/det;
            if (u<0 || v<0 || u+v>1) continue;
            float z=a[2]+u*dz+v*ez;
            float* p=pixels+7*(y*n+x);
            if (z<p[0]) continue;
            float s=a[3]+u*(b[3]-a[3])+v*(c[3]-a[3]);
            float t=a[4]+u*(b[4]-a[4])+v*(c[4]-a[4]);
            int tx=std::min(w-1,int(w*(s-std::floor(s))));
            int ty=std::min(h-1,int(h*(t-std::floor(t))));
            auto rgb=tex+7*(ty*w+tx);
            if(rgb[6]<64) continue;
            p[0]=z;
            for(int k=0;k<3;k++){p[k+1]=light*rgb[k]+rgb[3+k]; p[k+4]=rgb[3+k];}
        }
    }
}
