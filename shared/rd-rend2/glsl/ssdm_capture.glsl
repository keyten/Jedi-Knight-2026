// tr_glsl.cpp supplies the production lightall vertex stage and its libraries.
/*[Vertex]*/
void main() { gl_Position=vec4(0.0); }
/*[Fragment]*/
layout(std140) uniform Camera
{
	mat4 u_viewProjectionMatrix;
	vec4 u_ViewInfo;
	vec3 u_ViewOrigin;
	vec3 u_ViewForward;
	vec3 u_ViewLeft;
	vec3 u_ViewUp;
	// Forward+ cluster grid of this view (tr_forwardplus.cpp, CameraBlock)
	ivec4 u_FPlusGrid;    // grid texel base, light texel base, tiles x, tiles y
	vec4 u_FPlusParams;   // tile size, depth slices, slice scale, slice bias
	vec4 u_FPlusParams2;  // viewport x, viewport y, enabled, near slice distance
	vec4 u_FPlusDebug;    // r_forwardPlusDebug, selected light, max lights per cluster, r_ltcDebug
	vec4 u_SunShadowSnap;  // grid steps per NDC unit x/y (0 = off), translation on that grid
	vec4 u_FPlusLtc; // same block as lightall.glsl, one program
};
uniform sampler2D u_NormalMap;
uniform sampler2D u_SSDMDepthMap;
uniform vec4 u_NormalScale;
uniform float u_ParallaxBias;
uniform vec4 u_PomLod;
uniform vec4 u_SSDMParams; // material owner, strength, max pixels, debug
uniform vec4 u_SSDMControl;
uniform vec4 u_SSDMViewport;
in vec4 var_TexCoords;
in vec4 var_ViewDir;
in vec4 var_Normal;
out vec4 out_Color;
void main()
{
 if (u_SSDMParams.x <= 0.0) discard;
 vec2 uv=var_TexCoords.xy;
 vec3 P=u_ViewOrigin-var_ViewDir.xyz;
 vec2 dx=dFdx(uv),dy=dFdy(uv);
 vec3 px=dFdx(P),py=dFdy(P);
 float det=dx.x*dy.y-dx.y*dy.x;
 if (abs(det)<1e-12) discard;
 vec3 pu=(px*dy.y-py*dx.y)/det;
 vec3 pv=(py*dx.x-px*dy.x)/det;
 vec2 size=vec2(textureSize(u_NormalMap,0));
 float aspect=max(size.x/size.y,size.y/size.x);
 float D=u_NormalScale.a*sqrt(max(length(pu)*length(pv)*aspect,0.0));
 float fade=u_PomLod.y>0.0 ? clamp((u_PomLod.x+1.0/u_PomLod.y-length(var_ViewDir.xyz))*u_PomLod.y,0.0,1.0) : 1.0;
 // Same depth convention and explicit-height priority as ordinary POM.
 float h=(u_ParallaxBias-textureGrad(u_NormalMap,uv,dx,dy).r)*D*u_SSDMParams.y*fade;
 vec3 N=normalize(var_Normal.xyz);
 vec4 base=u_viewProjectionMatrix*vec4(P,1.0);
 vec4 hit=u_viewProjectionMatrix*vec4(P+N*h,1.0);
 if (hit.w<=0.0) discard;
 vec2 delta=(hit.xy/hit.w-base.xy/base.w)*0.5*u_SSDMViewport.zw;
 // Bound the displacement before solving, consistently in XY and depth.
 float bound=min(1.0,u_SSDMParams.z/max(length(delta),1e-6));
 vec2 depthSlope=vec2(dFdx(gl_FragCoord.z),dFdy(gl_FragCoord.z));
 if(u_SSDMControl.w>0.5 && h<0.0)
 {
  // Baked model triangles can end abruptly against another surface. Hold
  // their recessed height at a visibility break so the flat footprint
  // does not leave holes where the background was never captured.
  int reach=int(ceil(length(delta)*bound))+2;
  ivec2 texel=ivec2(gl_FragCoord.xy);
  ivec2 lo=ivec2(u_SSDMViewport.xy);
  ivec2 hi=lo+ivec2(u_SSDMViewport.zw)-1;
  const ivec2 directions[4]=ivec2[4](ivec2(-1,0),ivec2(1,0),ivec2(0,-1),ivec2(0,1));
  for(int i=0;i<4;++i)
  {
   ivec2 neighbor=clamp(texel+reach*directions[i],lo,hi);
   float expected=gl_FragCoord.z+dot(depthSlope,vec2(neighbor-texel));
   if(abs(texelFetch(u_SSDMDepthMap,neighbor,0).r-expected)>2e-6)
    bound=0.0;
  }
 }
 hit=u_viewProjectionMatrix*vec4(P+N*h*bound,1.0);
 delta=(hit.xy/hit.w-base.xy/base.w)*0.5*u_SSDMViewport.zw;
 if (hit.z < -hit.w || hit.z>hit.w) discard;
 out_Color=vec4(delta,hit.z/hit.w*0.5+0.5,u_SSDMParams.x);
}
