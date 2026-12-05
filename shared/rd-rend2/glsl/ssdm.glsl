/*[Vertex]*/
void main()
{
 vec2 p=vec2(2.0*float(gl_VertexID&2)-1.0,4.0*float(gl_VertexID&1)-1.0);
 gl_Position=vec4(p,0.0,1.0);
}
/*[Fragment]*/
uniform sampler2D u_SSDMFieldMap;
uniform sampler2D u_SSDMHitMap;
uniform sampler2D u_SSDMCoordMap;
uniform sampler2D u_SSDMDepthMap;
uniform vec4 u_SSDMParams; // mip level, iterations, full width, full height
uniform vec4 u_SSDMViewport;
uniform vec4 u_SSDMControl; // silhouettes, max displacement pixels
#if defined(SSDM_VELOCITY)
uniform vec4 u_SSRProjection;
uniform vec4 u_SSRTexelSize; // xy: asymmetric projection offsets
uniform mat4 u_SSRWorldToView; // inverse rigid view matrix in this program
layout(std140) uniform TemporalInfo
{
 mat4 u_previousViewProjectionMatrix;
 vec2 u_currentJitter;
 vec2 u_previousJitter;
 float u_previousFrameTime;
};
#endif
out vec4 out_Color;
#if defined(SSDM_DOWNSAMPLE)
out vec4 out_Glow;
#endif
bool InView(vec2 p)
{
 return all(greaterThanEqual(p,u_SSDMViewport.xy+vec2(0.5))) &&
  all(lessThanEqual(p,u_SSDMViewport.xy+u_SSDMViewport.zw-vec2(0.5)));
}
vec4 Field(vec2 p,int level,float owner)
{
 ivec2 size=textureSize(u_SSDMFieldMap,level);
 vec2 t=p/u_SSDMParams.zw*vec2(size)-0.5;
 ivec2 lo=ivec2(floor(t)); vec2 f=fract(t);
 vec4 a=texelFetch(u_SSDMFieldMap,clamp(lo,ivec2(0),size-1),level);
 vec4 b=texelFetch(u_SSDMFieldMap,clamp(lo+ivec2(1,0),ivec2(0),size-1),level);
 vec4 c=texelFetch(u_SSDMFieldMap,clamp(lo+ivec2(0,1),ivec2(0),size-1),level);
 vec4 d=texelFetch(u_SSDMFieldMap,clamp(lo+ivec2(1,1),ivec2(0),size-1),level);
 if (a.w!=owner || b.w!=owner || c.w!=owner || d.w!=owner)
 {
  // At coarse levels a mixed cell keeps one real foreground sample. Use that
  // representative for the search seed, never interpolate its owner with sky.
  if(level>0)
  {
   ivec2 cell=clamp(ivec2(p/u_SSDMParams.zw*vec2(size)),ivec2(0),size-1);
   vec4 representative=texelFetch(u_SSDMFieldMap,cell,level);
   if(representative.w==owner) return representative;
  }
  return vec4(0.0);
 }
 return mix(mix(a,b,f.x),mix(c,d,f.x),f.y);
}
void main()
{
#if defined(SSDM_DOWNSAMPLE)
 ivec2 sz=textureSize(u_SSDMFieldMap,0);
 // Ratio intervals include the last row/column for odd dimensions.
 ivec2 lo=ivec2(floor(gl_FragCoord.xy-0.5))*sz/max(ivec2(1),sz/2);
 ivec2 hi=(ivec2(gl_FragCoord.xy)+1)*sz/max(ivec2(1),sz/2);

 vec4 sum=vec4(0.0),front=vec4(0.0); float count=0.0;
 vec2 sumSeed=vec2(0.0),frontSeed=vec2(0.0);
 float owner=texelFetch(u_SSDMFieldMap,lo,0).w;
 bool same=true;
 for(int y=0;y<3;++y) for(int x=0;x<3;++x)
 {
  ivec2 q=lo+ivec2(x,y);
  if(any(greaterThanEqual(q,hi))) continue;
  q=clamp(q,ivec2(0),sz-1);
  vec4 v=texelFetch(u_SSDMFieldMap,q,0);
  vec2 seed=u_SSDMParams.x<1.5 ? (vec2(q)+0.5) : texelFetch(u_SSDMCoordMap,q,0).xy;
  same=same && v.w==owner;
  sum+=v; sumSeed+=seed; count+=1.0;
  if(v.w>0.0 && (front.w==0.0 || v.z<front.z)) { front=v;frontSeed=seed; }
 }
 // Keep a real source representative in mixed cells: thin objects and silhouette
 // edges survive the hierarchy instead of being averaged into the background.
 out_Color=same && owner>0.0 ? sum/max(count,1.0) : front;
 out_Glow=vec4(same && owner>0.0 ? sumSeed/max(count,1.0) : frontSeed,0.0,0.0);

#elif defined(SSDM_DEPTH)
 ivec2 q=ivec2(gl_FragCoord.xy);
 vec4 hit=texelFetch(u_SSDMHitMap,q,0);
 gl_FragDepth=hit.w>0.0 ? hit.z : texelFetch(u_SSDMDepthMap,q,0).r;
 out_Color=vec4(0.0);
#elif defined(SSDM_VELOCITY)
 vec4 hit=texelFetch(u_SSDMHitMap,ivec2(gl_FragCoord.xy),0);
 if(hit.w<=0.0 || !InView(gl_FragCoord.xy)) discard;
 vec2 screen=(gl_FragCoord.xy-u_SSDMViewport.xy)/u_SSDMViewport.zw;
 float z=u_SSRProjection.w/(2.0*hit.z-1.0+u_SSRProjection.z);
 vec2 xy=(screen*2.0-1.0+u_SSRTexelSize.xy)/u_SSRProjection.xy*z;
 vec4 world=u_SSRWorldToView*vec4(xy,z,1.0);
 vec4 prev=u_previousViewProjectionMatrix*world;
 vec2 motion=screen-(prev.xy/prev.w*0.5+0.5);
 motion-=u_currentJitter*u_SSDMParams.zw;
 motion-=u_previousJitter*u_SSDMParams.zw;
 out_Color=vec4(motion,0.0,1.0);
#else

 int level=int(abs(u_SSDMParams.x));
 vec2 size=vec2(textureSize(u_SSDMFieldMap,level));
 vec2 scale=u_SSDMParams.zw/size;
 vec2 p=gl_FragCoord.xy*scale;
 vec4 base=texelFetch(u_SSDMFieldMap,clamp(ivec2(p),ivec2(0),ivec2(u_SSDMParams.zw)-1),0);
 vec4 best=vec4(p/u_SSDMParams.zw,0.0,0.0);
 float bestDepth=2.0,bestError=1e30;
 if(InView(p) && (base.w>0.0 || u_SSDMControl.x>0.0))
 {
  // Coarsest level: gather all source cells that can project over this pixel.
  // Fine levels: up to four independent parent roots (preserve foreground overlap).
  int radius=u_SSDMParams.x<0.0 ? int(ceil(u_SSDMControl.y/max(scale.x,scale.y)))+1 : 1;
  radius=min(radius,5);
  int span=radius*2+1;
  int candidates=u_SSDMParams.x<0.0 ? span*span : 5;
  for(int candidate=0;candidate<121;++candidate)
  {
   if(candidate>=candidates) break;
   int x=u_SSDMParams.x<0.0 ? candidate%span-radius : (candidate==4 ? -1 : candidate%2);
   int y=u_SSDMParams.x<0.0 ? candidate/span-radius : (candidate==4 ? -1 : candidate/2);
   vec2 source; float owner;
   if(u_SSDMParams.x<0.0)
   {
    ivec2 cell=ivec2(gl_FragCoord.xy)+ivec2(x,y);
    if(any(lessThan(cell,ivec2(0))) || any(greaterThanEqual(cell,ivec2(size)))) continue;
    vec4 field=texelFetch(u_SSDMFieldMap,cell,level);
    owner=field.w;
    source=level>0 ? texelFetch(u_SSDMCoordMap,cell,level-1).xy : (vec2(cell)+0.5);
    if(length(source+field.xy-p)>length(scale)*1.5) continue;
   }
   else if(x==-1 && y==-1)
   {
    owner=base.w; source=p-base.xy;
   }
   else
   {
    ivec2 parentSize=textureSize(u_SSDMHitMap,level+1);
    vec2 parent=p/u_SSDMParams.zw*vec2(parentSize)-0.5;
    ivec2 cell=clamp(ivec2(floor(parent))+ivec2(x,y),ivec2(0),parentSize-1);
    vec4 seed=texelFetch(u_SSDMHitMap,cell,level+1);
    owner=seed.w;
    // Transport a parent's inverse to this pixel before refinement. A constant
    // displacement is exact immediately instead of spending iterations walking
    // from the centre of a different pixel.
    source=seed.xy*u_SSDMParams.zw+p-(vec2(cell)+0.5)*u_SSDMParams.zw/vec2(parentSize);
   }
   if(owner<=0.0 || (u_SSDMControl.x<=0.0 && owner!=base.w)) continue;
   if(best.w==owner && bestError<0.0001 && length(source-best.xy*u_SSDMParams.zw)<0.25) continue;
   vec4 field=Field(source,level,owner);
   if(field.w!=owner && u_SSDMParams.x>=0.0 && x>=0)
   {
    // Transport can leave a very thin footprint. The retained parent is a
    // known source inside it; refine from that instead of losing the object.
    ivec2 ps=textureSize(u_SSDMHitMap,level+1);
    ivec2 cell=clamp(ivec2(floor(p/u_SSDMParams.zw*vec2(ps)-0.5))+ivec2(x,y),ivec2(0),ps-1);
    source=texelFetch(u_SSDMHitMap,cell,level+1).xy*u_SSDMParams.zw;
    field=Field(source,level,owner);
   }
   // Parent cells often describe the same root. Keep distinct folded roots,
   // skip only candidates already converged to the same subpixel source.
   if(best.w==owner && bestError<0.0001 && length(source-best.xy*u_SSDMParams.zw)<0.25) continue;
   bool valid=true;
   for(int i=0;i<8;++i)
   {
    if(i>=int(u_SSDMParams.y)) break;
    if(field.w!=owner) { valid=false; break; }
    vec2 residual=source+field.xy-p;
    if(dot(residual,residual)<1e-8) break;
    source-=residual*0.8;
    if(!InView(source)) { valid=false;break; }
    field=Field(source,level,owner);
   }
   float error=length(source+field.xy-p);
   valid=valid && field.w==owner && InView(source) && error<max(0.75,length(scale)*0.75);
   if(level==0)
   {
    // Only the originally visible layer is available. A displaced source may
    // expand over sky/background, but must never overwrite a nearer occluder.
    float baseDepth=texelFetch(u_SSDMDepthMap,ivec2(p),0).r;
    // Hardware depth is affine on a projected source triangle. Extrapolate
    // its plane to the destination; equal material IDs alone do not make two
    // disconnected walls the same surface (especially at large view depths).
    ivec2 sp=clamp(ivec2(source),ivec2(0),ivec2(u_SSDMParams.zw)-1);
    ivec2 limit=ivec2(u_SSDMParams.zw)-1;
    float sourceFlat=texelFetch(u_SSDMDepthMap,sp,0).r;
    vec2 slope=vec2(texelFetch(u_SSDMDepthMap,min(sp+ivec2(1,0),limit),0).r-sourceFlat,
     texelFetch(u_SSDMDepthMap,min(sp+ivec2(0,1),limit),0).r-sourceFlat);
    float expectedBase=sourceFlat+dot(slope,p-(vec2(sp)+0.5));
    bool ownBase=base.w==owner && abs(baseDepth-expectedBase)<2e-6;
    valid=valid && error<0.75 && (ownBase || field.z<=baseDepth+2e-7);
   }
   if(valid && (field.z<bestDepth-2e-7 || (abs(field.z-bestDepth)<=2e-7 && error<bestError)))
   {
    best=vec4(source/u_SSDMParams.zw,field.z,owner); bestDepth=field.z; bestError=error;
   }
  }
 }
 out_Color=best;

#endif
}
