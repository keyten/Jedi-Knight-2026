// Neutral diffuse reference for lightall.glsl, non-physical map lighting.
#include "../../shared/rd-rend2/tr_ltc_data.h"

static V3 operator+(V3 a,V3 b){return {a.x+b.x,a.y+b.y,a.z+b.z};}
static V3 operator-(V3 a,V3 b){return sub(a,b);}
static V3 operator*(V3 a,float k){return {a.x*k,a.y*k,a.z*k};}
static float norm(V3 a){return std::sqrt(dot(a,a));}
static V3 unit(V3 a){return a*(1.f/std::max(1e-12f,norm(a)));}
static float sat(float x){return std::min(1.f,std::max(0.f,x));}

static V3 ltcEdge(V3 a,V3 b){
    float x=dot(a,b), y=std::fabs(x);
    float v=(.8543985f+(.4965155f+.0145206f*y)*y)/(3.417594f+(4.1616724f+y)*y);
    return cross(a,b)*(x>0?v:.5f/std::sqrt(std::max(1.f-x*x,1e-7f))-v);
}

static float horizon(float z,float length){
    float x=sat(.5f*z+.5f)*(LTC_LUT_SIZE-1),y=sat(length)*(LTC_LUT_SIZE-1);
    int i=std::min(int(x),LTC_LUT_SIZE-2),j=std::min(int(y),LTC_LUT_SIZE-2);
    float u=x-i,v=y-j;
    auto row=[&](int k){
        auto t=ltcTable2+4*(k*LTC_LUT_SIZE+i)+3;
        return t[0]*(1-u)+t[4]*u;
    };
    return row(j)*(1-v)+row(j+1)*v;
}

// Packed by review.pack_lights. Directions are from the fixture towards receivers.
struct Emitter {
    V3 center,right,up,direction,radiance;
    float radius,halfW,halfH,kind,owner,group,cosEdge,reach;
};
static_assert(sizeof(Emitter)==23*sizeof(float),"light layout");

static float form(const Emitter &l,V3 c,V3 n) {
    V3 up=l.up;
    if(l.kind==1){
        up=unit(cross(c*(-1),l.right)); // view-facing ribbon
        if(dot(up,up)<.5f) return 0;
    } else if(dot(c,l.direction)>=0) return 0;
    V3 closest=c-l.right*std::clamp(dot(c,l.right),-l.halfW,l.halfW)
                -up*std::clamp(dot(c,up),-l.halfH,l.halfH);
    float d2=dot(closest,closest)/(l.radius*l.radius);
    if(d2>=1) return 0;
    float win=1-d2*d2;
    V3 r=l.right*l.halfW,u=up*l.halfH;
    V3 a=unit(c-r-u), b=unit(c-r+u), d=unit(c+r+u), e=unit(c+r-u);
    V3 f=ltcEdge(a,b)+ltcEdge(b,d)+ltcEdge(d,e)+ltcEdge(e,a);
    float len=norm(f);
    return len>1e-7f ? len*horizon(dot(n,f)/len,len)*win*win : 0;
}

static bool visible(V3 p,V3 c,const int *surface,int owner){
    float t=norm(c)-.4f;
    int hit=nearest(p,unit(c),t);
    return hit<0 || (owner<=-2 && surface[hit]==owner);
}

extern "C" __declspec(dllexport) void shade(int count,const V3 *positions,const V3 *normals,
    int numLights,const Emitter *lights,const int *surface,int shadows,V3 *out){
#pragma omp parallel for schedule(dynamic,512)
    for(int i=0;i<count;i++){
        V3 p=positions[i],n=normals[i];
        for(int j=0;j<numLights;j++){
            const Emitter &l=lights[j];
            V3 c=l.center-p;
            float dist2=dot(c,c);
            if(dist2>=l.reach*l.reach) continue;
            // Negative shadow mode samples the medium, without a receiving plane.
            if(shadows<0) n=unit(c);
            float weight;
            if(l.kind<2) {
                weight=form(l,c,n);
            } else {
                V3 d=unit(c);
                weight=sat(dot(n,d))/(dist2+l.halfH*l.halfH);
                if(l.kind==3) weight*=sat((-dot(d,l.direction)-l.cosEdge)/std::max(.00001f,.3f*(1-l.cosEdge)));
            }
            if(weight<=0) continue;
            if(shadows){
                V3 bias=n*(shadows<0?0.f:.35f);
                if(l.kind==0 && shadows>=4){
                    float sum=0,seen=0;
                    for(int k=0;k<4;k++){
                        V3 ray=c+l.right*((k&1?.57735027f:-.57735027f)*l.halfW)
                                +l.up*((k&2?.57735027f:-.57735027f)*l.halfH);
                        float sq=std::max(1.f,dot(ray,ray));
                        float w=std::max(0.f,dot(n,ray))*std::fabs(dot(l.direction,ray))/(sq*sq);
                        sum+=w;
                        if(w>0 && visible(p+bias,ray-bias,surface,int(l.owner))) seen+=w;
                    }
                    if(sum>0) weight*=seen/sum;
                    else if(!visible(p+bias,c-bias,surface,int(l.owner))) continue;
                } else if(!visible(p+bias,c-bias,surface,int(l.owner))) continue;
            }
            V3 &dst=out[3*i+int(l.group)];
            dst=dst+l.radiance*weight;
        }
    }
}
