/*[Geometry]*/
layout(triangles) in;
layout(triangle_strip,max_vertices=4) out;
uniform vec4 u_SSDMParams;
uniform vec4 u_SSDMControl;
uniform vec4 u_SSDMViewport;
uniform sampler2D u_NormalMap;
uniform vec4 u_NormalScale;
uniform float u_ParallaxBias;
layout(std140) uniform Camera
{
 mat4 u_viewProjectionMatrix;
 vec4 u_ViewInfo;
 vec3 u_ViewOrigin;
 vec3 u_ViewForward;
 vec3 u_ViewLeft;
 vec3 u_ViewUp;
 ivec4 u_FPlusGrid;
 vec4 u_FPlusParams;
 vec4 u_FPlusParams2;
 vec4 u_FPlusDebug;
 vec4 u_SunShadowSnap;
 vec4 u_FPlusLtc; // same block as lightall.glsl, one program
};
flat out vec4 ssdm_Clip[3];
in vec4 var_TexCoords[];
flat out vec4 ssdm_TexCoords[3];
in vec4 var_Color[];
flat out vec4 ssdm_Color[3];
in vec4 var_Normal[];
flat out vec4 ssdm_Normal[3];
in vec4 var_Tangent[];
flat out vec4 ssdm_Tangent[3];
in vec4 var_ViewDir[];
flat out vec4 ssdm_ViewDir[3];
in vec4 var_LightDir[];
flat out vec4 ssdm_LightDir[3];
in float var_LeafFlutter[];
flat out float ssdm_LeafFlutter[3];

void Put(vec2 screen)
{
 // Raster coordinates only. Fragment attributes are reconstructed exactly from source barycentrics.
 vec2 ndc=(screen-u_SSDMViewport.xy)/u_SSDMViewport.zw*2.0-1.0;
 gl_Position=vec4(ndc,0.0,1.0);
 for(int i=0;i<3;++i) ssdm_Clip[i]=gl_in[i].gl_Position;
 for(int i=0;i<3;++i) ssdm_TexCoords[i]=var_TexCoords[i];
 for(int i=0;i<3;++i) ssdm_Color[i]=var_Color[i];
 for(int i=0;i<3;++i) ssdm_Normal[i]=var_Normal[i];
 for(int i=0;i<3;++i) ssdm_Tangent[i]=var_Tangent[i];
 for(int i=0;i<3;++i) ssdm_ViewDir[i]=var_ViewDir[i];
 for(int i=0;i<3;++i) ssdm_LightDir[i]=var_LightDir[i];
 for(int i=0;i<3;++i) ssdm_LeafFlutter[i]=var_LeafFlutter[i];
 EmitVertex();
}
// r_ssdmTightBounds: the most pixels this triangle's displacement can cover,
// from the same height field scale as ssdm_capture.glsl
float Reach(vec2 p[3])
{
 vec3 e1=var_ViewDir[0].xyz-var_ViewDir[1].xyz, e2=var_ViewDir[0].xyz-var_ViewDir[2].xyz;
 vec2 a=var_TexCoords[1].xy-var_TexCoords[0].xy, b=var_TexCoords[2].xy-var_TexCoords[0].xy;
 float det=a.x*b.y-a.y*b.x;
 if(abs(det)<1e-20) return u_SSDMParams.z;
 vec3 pu=(e1*b.y-e2*a.y)/det, pv=(e2*a.x-e1*b.x)/det;
 vec2 size=vec2(textureSize(u_NormalMap,0));
 float aspect=max(size.x/size.y,size.y/size.x);
 float H=max(abs(u_ParallaxBias),abs(u_ParallaxBias-1.0))*u_NormalScale.a*
  sqrt(length(pu)*length(pv)*aspect)*u_SSDMParams.y;
 float most=0.0, depth=1e30;
 for(int i=0;i<3;++i)
 {
  vec4 c=u_viewProjectionMatrix*vec4(normalize(var_Normal[i].xyz)*H,0.0);
  vec2 ndc=gl_in[i].gl_Position.xy/gl_in[i].gl_Position.w;
  most=max(most,length((c.xy-ndc*c.w)*0.5*u_SSDMViewport.zw));
  depth=min(depth,gl_in[i].gl_Position.w-abs(c.w));
 }
 return depth>0.0 ? min(most/depth,u_SSDMParams.z) : u_SSDMParams.z;
}
void main()
{
 vec2 p[3];
 for(int i=0;i<3;++i) p[i]=(gl_in[i].gl_Position.xy/gl_in[i].gl_Position.w*0.5+0.5)*u_SSDMViewport.zw+u_SSDMViewport.xy;

 // Preserve hardware clipping for ineligible or near-plane-crossing triangles.
 // Eligible draws keep a conservative proxy even with silhouettes disabled:
 // sources can cross internal triangle edges while staying inside the object.
 if(u_SSDMParams.x<=0.0 ||
  gl_in[0].gl_Position.w<=0.0 || gl_in[1].gl_Position.w<=0.0 || gl_in[2].gl_Position.w<=0.0)
 {
  for(int j=0;j<3;++j)
  {
   for(int i=0;i<3;++i) ssdm_Clip[i]=gl_in[i].gl_Position;
   for(int i=0;i<3;++i) ssdm_TexCoords[i]=var_TexCoords[i];
   for(int i=0;i<3;++i) ssdm_Color[i]=var_Color[i];
   for(int i=0;i<3;++i) ssdm_Normal[i]=var_Normal[i];
   for(int i=0;i<3;++i) ssdm_Tangent[i]=var_Tangent[i];
   for(int i=0;i<3;++i) ssdm_ViewDir[i]=var_ViewDir[i];
   for(int i=0;i<3;++i) ssdm_LightDir[i]=var_LightDir[i];
   for(int i=0;i<3;++i) ssdm_LeafFlutter[i]=var_LeafFlutter[i];

   gl_Position=gl_in[j].gl_Position; EmitVertex();
  }
  EndPrimitive(); return;
 }
 float radius=u_SSDMControl.w>0.5 ? Reach(p)+2.0 : u_SSDMParams.z+1.0;
 vec2 lo=max(min(min(p[0],p[1]),p[2])-radius,u_SSDMViewport.xy);
 vec2 hi=min(max(max(p[0],p[1]),p[2])+radius,u_SSDMViewport.xy+u_SSDMViewport.zw);
 // Match the original primitive winding, so ordinary face culling remains valid.
 vec2 a=p[1]-p[0],b=p[2]-p[0];
 if(a.x*b.y-a.y*b.x<0.0) { float temp=lo.x;lo.x=hi.x;hi.x=temp; }
 Put(lo); Put(vec2(hi.x,lo.y)); Put(vec2(lo.x,hi.y)); Put(hi);
 EndPrimitive();
}
