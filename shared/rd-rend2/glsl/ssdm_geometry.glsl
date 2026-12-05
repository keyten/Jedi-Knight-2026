/*[Geometry]*/
layout(triangles) in;
layout(triangle_strip,max_vertices=4) out;
uniform vec4 u_SSDMParams;
uniform vec4 u_SSDMControl;
uniform vec4 u_SSDMViewport;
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
 float radius=u_SSDMParams.z+1.0;
 vec2 lo=max(min(min(p[0],p[1]),p[2])-radius,u_SSDMViewport.xy);
 vec2 hi=min(max(max(p[0],p[1]),p[2])+radius,u_SSDMViewport.xy+u_SSDMViewport.zw);
 // Match the original primitive winding, so ordinary face culling remains valid.
 vec2 a=p[1]-p[0],b=p[2]-p[0];
 if(a.x*b.y-a.y*b.x<0.0) { float temp=lo.x;lo.x=hi.x;hi.x=temp; }
 Put(lo); Put(vec2(hi.x,lo.y)); Put(vec2(lo.x,hi.y)); Put(hi);
 EndPrimitive();
}
