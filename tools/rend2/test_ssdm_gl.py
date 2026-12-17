"""Production SSDM GPU checks: mip pyramid, inverse roots, expanded source-triangle shading and depth."""
import ctypes as C
import json
from pathlib import Path
import numpy as np
from test_watersurface_gl import (context, compile_program, gl, SDL, U, I, F, P,
 tex2d, fbo, read_color, read_depth, uloc)
from lightrecon_regression import common_header, sources, stage
from test_lightall_specialization_gl import ATTRS, OUTPUTS, setup
from test_watersurface_gl import vertex_buffer, mipmaps
ROOT=Path(__file__).resolve().parents[2]
def shader(name,part):
 s=(ROOT/f'shared/rd-rend2/glsl/{name}.glsl').read_text()
 return s.split(f'/*[{part}]*/')[1].split('/*[')[0]
def v4(p,n,v):
 loc=uloc(p,n)
 if loc>=0:gl('glUniform4fv',None,I,I,P)(loc,1,(F*4)(*v))
def sampler(p,n,u):
 loc=uloc(p,n)
 if loc>=0:gl('glUniform1i',None,I,I)(loc,u)
def bind(t,u):
 gl('glActiveTexture',None,U)(0x84C0+u);gl('glBindTexture',None,U,U)(0x0DE1,t)
def compile_all():
 programs={}
 for key,define in [('down','SSDM_DOWNSAMPLE'),('inverse',''),('depth','SSDM_DEPTH'),('velocity','SSDM_VELOCITY')]:
  h='#version 150 core\n'+('#define '+define+'\n' if define else '')
  p=compile_program([(0x8B31,h+shader('ssdm','Vertex')),(0x8B30,h+shader('ssdm','Fragment'))],key)
  programs[key]=p
  gl('glUseProgram',None,U)(p)
  for n,u in [('u_SSDMFieldMap',0),('u_SSDMHitMap',1),('u_SSDMCoordMap',2),('u_SSDMDepthMap',3)]:sampler(p,n,u)
  print('PASS compile/link',key,flush=True)
 defs=['USE_LIGHT','USE_LIGHTMAP','USE_NORMALMAP']
 src=sources(dict(program='lightall',defines=defs))
 p=compile_program([(0x8B31,src['vertex']),(0x8B30,common_header(defs)+shader('ssdm_capture','Fragment'))],
  'capture',attributes=ATTRS,outputs=OUTPUTS)
 programs['capture']=p
 print('PASS compile/link capture with production vertex shader',flush=True)
 for extra in [[],['USE_SPECULARMAP','USE_PHYSICAL_PBR'],['USE_SPECULARMAP','USE_SSR','USE_SSGI','USE_SPECULAR_AA'],['USE_SHADOWMAP','USE_SHADOWS2','USE_PRIMARY_LIGHT','r_shadowMapSize 512','r_shadowCascadeZFar 4096.0']]:
  defines=defs+['USE_SSDM']+extra
  src=sources(dict(program='lightall',defines=defines))
  p=compile_program([(0x8B31,src['vertex']),(0x8DD9,common_header(defines)+shader('ssdm_geometry','Geometry')),
   (0x8B30,src['fragment'])],'material '+str(extra),attributes=ATTRS,outputs=OUTPUTS)
  programs['material'+str(extra)]=p
  print('PASS expanded material compile/link',extra,flush=True)
 defs_grid=['USE_LIGHT','USE_LIGHT_VECTOR','USE_NORMALMAP','USE_SPECULARMAP','USE_PHYSICAL_PBR',
  'USE_ENTITY_GRID','USE_ENTITY_GPU_GRID','ENTITY_GRID_LDR_RANGE 4.0','USE_SSDM']
 src_grid=sources(dict(program='lightall',defines=defs_grid))
 compile_program([(0x8B31,src_grid['vertex']),
  (0x8DD9,common_header(defs_grid)+shader('ssdm_geometry','Geometry')),
  (0x8B30,src_grid['fragment'])],'static model with GPU light grid',attributes=ATTRS,outputs=OUTPUTS)
 print('PASS expanded static model material with GPU light grid',flush=True)
 src=sources(dict(program='lightall',defines=defs))
 programs['reference']=compile_program([(0x8B31,src['vertex']),(0x8B30,src['fragment'])],'reference',attributes=ATTRS,outputs=OUTPUTS)
 for kind,defines in [('debug_actual',defs+['USE_SSDM']),('debug_reference',defs)]:
  src=sources(dict(program='lightall',defines=defines))
  marker='\tvec4 diffuse = '
  at=src['fragment'].index('#if defined(USE_SILHOUETTE_POM)\n\tvec4 diffuse')
  debug='out_Color=vec4(texCoords,0.0,1.0); out_Glow=vec4(dFdx(texCoords),dFdy(texCoords)); return;\n'
  src['fragment']=src['fragment'][:at]+debug+src['fragment'][at:]
  stages=[(0x8B31,src['vertex']),(0x8B30,src['fragment'])]
  if 'USE_SSDM' in defines:stages.insert(1,(0x8DD9,common_header(defines)+shader('ssdm_geometry','Geometry')))
  programs[kind]=compile_program(stages,kind,attributes=ATTRS,outputs=OUTPUTS)
 return programs

def miptex(data,levels):
 h,w=data.shape[:2];t=tex2d(w,h,data=data)
 for l in range(1,levels):gl('glTexImage2D',None,U,I,I,I,I,I,U,U,P)(0x0DE1,l,0x8814,max(1,w>>l),max(1,h>>l),0,0x1908,0x1406,None)
 gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813D,levels-1)
 gl('glTexParameteri',None,U,U,I)(0x0DE1,0x2801,0x2700)
 return t

def pipeline(programs,w,h,field,levels=4,silhouette=True,occluder=False,benchmark=False):
 gl('glActiveTexture',None,U)(0x84C0+7)
 source=miptex(field,levels)
 seed=miptex(np.zeros((max(1,h//2),max(1,w//2),4),np.float32),max(1,levels-1))
 hits=[miptex(np.zeros_like(field),levels) for _ in range(2)]
 flat=tex2d(w,h,internal=0x822E,fmt=0x1903,data=np.full((h,w),.8,np.float32),linear=True)
 # Source object is at .5, background at .8.
 d=np.full((h,w),.8,np.float32);d[field[:,:,3]>0]=.5
 if occluder:d[:,70:80]=.2
 bind(flat,7);gl('glTexSubImage2D',None,U,I,I,I,I,I,U,U,P)(0x0DE1,0,0,0,w,h,0x1903,0x1406,d.ctypes.data_as(P))
 fb=fbo([source])
 queries=[]
 def target(t,l):
  gl('glBindFramebuffer',None,U,U)(0x8D40,fb)
  gl('glFramebufferTexture2D',None,U,U,U,U,I)(0x8D40,0x8CE0,0x0DE1,t,l)
  gl('glViewport',None,I,I,I,I)(0,0,max(1,w>>l),max(1,h>>l))
 def draw(key,l,coarse=False):
  p=programs[key];gl('glUseProgram',None,U)(p)
  v4(p,'u_SSDMParams',(-l-.25 if coarse else l,6,w,h))
  v4(p,'u_SSDMViewport',(0,0,w,h));v4(p,'u_SSDMControl',(int(silhouette),16,0,0))
  if benchmark:
   query=U();gl('glGenQueries',None,I,P)(1,C.byref(query));gl('glBeginQuery',None,U,U)(0x88BF,query);queries.append(query)
  gl('glDrawArrays',None,U,I,I)(4,0,3)
  if benchmark:gl('glEndQuery',None,U)(0x88BF)
 gl('glDisable',None,U)(0x0B71);gl('glDisable',None,U)(0x0C11)
 for l in range(1,levels):
  bind(source,0)
  gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813C,l-1);gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813D,l-1)
  bind(seed if l>1 else flat,2)
  if l>1:
   gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813C,l-2);gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813D,l-2)
  target(source,l)
  gl('glFramebufferTexture2D',None,U,U,U,U,I)(0x8D40,0x8CE1,0x0DE1,seed,l-1)
  gl('glDrawBuffers',None,I,P)(2,(U*2)(0x8CE0,0x8CE1))
  draw('down',l)
 bind(source,0)
 gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813C,0);gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813D,levels-1)
 bind(seed,2)
 gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813C,0);gl('glTexParameteri',None,U,U,I)(0x0DE1,0x813D,max(0,levels-2))
 gl('glFramebufferTexture2D',None,U,U,U,U,I)(0x8D40,0x8CE1,0x0DE1,0,0)
 gl('glDrawBuffer',None,U)(0x8CE0)
 bind(flat,3)
 for l in reversed(range(levels)):
  bind(source,0);bind(hits[1-(l&1)],1);target(hits[l&1],l);draw('inverse',l,l==levels-1)
 target(hits[0],0)
 result=read_color(fb,w,h)
 depth=tex2d(w,h,internal=0x88F0,fmt=0x84F9,kind=0x84FA)
 df=fbo([],depth)
 gl('glDrawBuffer',None,U)(0);gl('glReadBuffer',None,U)(0)
 gl('glEnable',None,U)(0x0B71);gl('glDepthFunc',None,U)(0x0203);gl('glDepthMask',None,U)(1)
 gl('glClearDepth',None,C.c_double)(1);gl('glClear',None,U)(0x100)
 bind(hits[0],1);bind(flat,3);draw('depth',0)
 depths=read_depth(df,w,h)
 expected=np.where(result[:,:,3]>0,result[:,:,2],d)
 print('depth stats',w,h,float(depths.min()),float(depths.max()),float(expected.min()),float(expected.max()),'hits',int((result[:,:,3]>0).sum()),'gl',hex(gl('glGetError',U)()),flush=True)
 assert np.max(abs(depths-expected))<2e-7,('depth disagreement',np.max(abs(depths-expected)))
 assert gl('glGetError',U)()==0,'GL error'
 if benchmark:
  times=[]
  for query in queries:
   ns=C.c_uint64();gl('glGetQueryObjectui64v',None,U,U,P)(query,0x8866,C.byref(ns));times.append(ns.value/1e6)
   gl('glDeleteQueries',None,I,P)(1,C.byref(query))
  print('BENCH SSDM GPU passes ms',w,h,levels,'sum',round(sum(times),3),'passes',[round(t,3) for t in times],flush=True)
 return result

def material_replay(programs):
 w,h=97,65
 field=np.zeros((h,w,4),np.float32);field[12:53,20:65]=[12,0,.55,1]
 roots=pipeline(programs,w,h,field)
 mask=roots[:,:,3]>0
 gl('glActiveTexture',None,U)(0x84C0+29)
 hit=tex2d(w,h,data=roots.astype(np.float32))
 flat=np.full((h,w),.8,np.float32);flat[12:53,20:65]=.55
 flattex=tex2d(w,h,internal=0x822E,fmt=0x1903,data=flat,linear=True)
 colors=[tex2d(w,h) for _ in range(2)]
 depth=tex2d(w,h,internal=0x88F0,fmt=0x84F9,kind=0x84FA)
 fb=fbo(colors,depth)
 pix=np.array([[20,12],[65,12],[20,53],[20,53],[65,12],[65,53]],np.float32)
 rows=np.zeros((6,21),np.float32)
 rows[:,:2]=pix/np.array([w,h])*2-1;rows[:,2]=.1
 rows[:,3:6]=[.5,.5,1];rows[:,6:10]=1
 rows[:,10:12]=(pix-[20,12])/[45,41];rows[:,12:14]=rows[:,10:12]
 rows[:,14:18]=[1,.5,.5,1];rows[:,18:21]=[.5,.5,1]
 def render(prog,translated=False,silhouette=True,prepass=False):
  values=rows.copy()
  if translated:values[:,0]+=24/w
  vertex_buffer(values,[3,3,4,2,2,4,3])
  setup(prog)
  v4(prog,'u_SSDMParams',(1,1,16,0));v4(prog,'u_SSDMControl',(int(silhouette),16,0,0));v4(prog,'u_SSDMViewport',(0,0,w,h))
  sampler(prog,'u_SSDMHitMap',30);sampler(prog,'u_SSDMDepthMap',31)
  bind(hit,30);bind(flattex,31)
  # Use the production filtering for baked lighting; nearest sampling is discontinuous at UV .5.
  for name in ['u_LightMap','u_DeluxeMap']:
   loc=uloc(prog,name)
   if loc>=0:
    unit=I();gl('glGetUniformiv',None,U,I,P)(prog,loc,C.byref(unit));gl('glActiveTexture',None,U)(0x84C0+unit.value)
    gl('glTexParameteri',None,U,U,I)(0x0DE1,0x2800,0x2601);gl('glTexParameteri',None,U,U,I)(0x0DE1,0x2801,0x2601)
  unit=I();gl('glGetUniformiv',None,U,I,P)(prog,uloc(prog,'u_DiffuseMap'),C.byref(unit))
  gl('glActiveTexture',None,U)(0x84C0+unit.value)
  yy,xx=np.mgrid[:512,:512];checker=((xx//5+yy//7)%2).astype(np.float32)
  image=np.ones((512,512,4),np.float32);image[:,:,:3]=(.1+.8*checker)[:,:,None]
  texture=tex2d(512,512,data=image,linear=True);mipmaps(texture)
  gl('glBindFramebuffer',None,U,U)(0x8D40,fb);gl('glViewport',None,I,I,I,I)(0,0,w,h)
  gl('glEnable',None,U)(0x0B71);gl('glDepthFunc',None,U)(0x0203);gl('glDepthMask',None,U)(1)
  gl('glDisable',None,U)(0x0B44)
  gl('glClearColor',None,F,F,F,F)(0,0,0,0);gl('glClearDepth',None,C.c_double)(.55 if prepass else 1);gl('glClear',None,U)(0x4100)
  if prepass:gl('glDepthMask',None,U)(0)
  gl('glDrawArrays',None,U,I,I)(4,0,6)
  return read_color(fb,w,h),read_depth(fb,w,h)
 uv_a,_=render(programs['debug_actual'])
 uv_r,_=render(programs['debug_reference'],True)
 print('UV max error',float(np.max(abs(uv_a[mask,:2]-uv_r[mask,:2]))),flush=True)
 actual,ad=render(programs['material[]'],prepass=True)
 reference,rd=render(programs['reference'],True)
 assert np.all(np.isfinite(actual)),'nonfinite material'
 assert np.all(actual[mask,3]>.9),'material missing at reconstructed hits'
 error=float(np.max(abs(actual[mask]-reference[mask])))
 print('material comparison full/mean',error,float(np.mean(abs(actual[mask]-reference[mask]))),flush=True)
 interior=mask.copy()
 for dx,dy in [(1,0),(-1,0),(0,1),(0,-1)]:interior &= np.roll(mask,(dy,dx),(0,1))
 interior_error=float(np.max(abs(actual[interior]-reference[interior])))
 print('material interior max',interior_error,'worst',np.unravel_index(np.argmax(abs(actual-reference)),actual.shape),flush=True)
 pos=np.unravel_index(np.argmax(np.where(interior[:,:,None],abs(actual-reference),0)),actual.shape)
 print('interior worst',pos,'actual/reference',actual[pos[:2]],reference[pos[:2]],'UV',uv_a[pos[:2]],uv_r[pos[:2]],flush=True)
 assert interior_error<.005,('original texture resampling differs inside surface',interior_error)
 assert float(np.mean(abs(actual[mask]-reference[mask])))<.001,'material detail lost'
 assert np.max(abs(ad[mask]-rd[mask]))<2e-7,'material and shared depth disagree'
 # Disabling external silhouettes must still transport material across the
 # original quad's internal diagonal. Both triangles need conservative proxies.
 restricted=pipeline(programs,w,h,field,silhouette=False)
 bind(hit,30);values=restricted.astype(np.float32)
 gl('glTexSubImage2D',None,U,I,I,I,I,I,U,U,P)(0x0DE1,0,0,0,w,h,0x1908,0x1406,values.ctypes.data_as(P))
 no_silhouette,_=render(programs['material[]'],silhouette=False,prepass=True)
 retained=restricted[:,:,3]>0
 assert np.all(no_silhouette[retained,3]>.9),'silhouette off opened an internal triangle seam'
 assert not np.any((no_silhouette[:,:,3]>.9)&(field[:,:,3]==0)),'silhouette off extended external coverage'
 print('PASS silhouette-off keeps internal triangle material transport',flush=True)
 expanded=mask&(field[:,:,3]==0)
 assert np.all(actual[expanded,3]>.9),'expanded pixels were depth only'
 print('PASS real lightall material beyond old silhouette, fresh 512px texture, barycentrics and depth:',error,flush=True)
 assert gl('glGetError',U)()==0,'material GL error'
 # Tiny standalone PNG for visual inspection; no image dependencies.
 import struct,zlib
 def png(name,data):
  rgb=np.clip(data[:,:,:3]*255,0,255).astype(np.uint8)[::-1]
  def chunk(kind,payload):return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload)&0xffffffff)
  raw=b''.join(b'\0'+row.tobytes() for row in rgb)
  out=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
  (ROOT/'build'/name).write_bytes(out)
 png('ssdm-material.png',actual);png('ssdm-reference.png',reference)


def main():
 window,ctx=context(b'SSDM production GPU regression')
 try:
  print('GPU',gl('glGetString',C.c_char_p,U)(0x1F01).decode(),flush=True)
  programs=compile_all()
  vao=U();gl('glGenVertexArrays',None,I,P)(1,C.byref(vao));gl('glBindVertexArray',None,U)(vao)
  for w,h in [(96,64),(97,65),(17,13)]:
   yy,xx=np.mgrid[:h,:w];field=np.zeros((h,w,4),np.float32)
   field[:,:,3]=1;field[:,:,2]=.4
   out=pipeline(programs,w,h,field,levels=min(4,int(np.log2(min(w,h)))+1))
   assert np.all(out[3:-3,3:-3,3]==1),'identity rejected'
   assert np.max(abs(out[3:-3,3:-3,:2]-np.stack(((xx+.5)/w,(yy+.5)/h),axis=-1)[3:-3,3:-3]))<1e-5
   print('PASS identity + exact shared depth',w,h,flush=True)
  w,h=97,65;field=np.zeros((h,w,4),np.float32)
  field[12:53,20:65,:]=[12,0,.4,1]
  on=pipeline(programs,w,h,field)
  off=pipeline(programs,w,h,field,silhouette=False)
  expanded=(on[:,:,3]>0)&(field[:,:,3]==0)
  assert expanded.sum()>100,('external silhouette missing',expanded.sum())
  assert not np.any((off[:,:,3]>0)&(field[:,:,3]==0)),'silhouette off expanded'
  y,x=np.where(expanded)
  assert np.max(abs(on[y,x,0]*w-(x+.5-12)))<.75,'wrong source coordinate'
  print('PASS external silhouette, source coordinates, optional disable:',expanded.sum(),'new pixels',flush=True)
  blocked=pipeline(programs,w,h,field,occluder=True)
  assert not np.any(blocked[:,70:80,3]>0),'SSDM overwrote nearer geometry'
  print('PASS nearer occluder rejects expanded relief',flush=True)
  for levels in [1,2,4]:
   thin=np.zeros((h,w,4),np.float32);thin[12:53,40:43]=[2,0,.4,7]
   result=pipeline(programs,w,h,thin,levels=levels)
   assert (result[:,:,3]>0).sum()>20,('thin surface lost',levels)
   print('PASS thin surface preserved, levels',levels,flush=True)
  material_replay(programs)
  import sys
  if '--bench' in sys.argv:
   w,h=1280,720
   dense=np.zeros((h,w,4),np.float32);dense[:]=[12,0,.4,1]
   sparse=dense.copy();sparse[:,:w//3]=0;sparse[:,2*w//3:]=0
   for field in [sparse,dense]:
    pipeline(programs,w,h,field,benchmark=True)
  print('SSDM GPU checks passed',flush=True)
 finally:
  SDL.SDL_GL_DeleteContext(ctx);SDL.SDL_DestroyWindow(window);SDL.SDL_Quit()
if __name__=='__main__':main()
