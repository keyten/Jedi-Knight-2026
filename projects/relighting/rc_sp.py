"""Hidden SP only, isolated campaign19 input and local RC."""
from pathlib import Path
import subprocess,os,shutil,zipfile,json,sys,re
root=Path('build/lighting-rc').resolve()
src=Path('build/campaign19/sp').resolve()
assets=src/'install/base'
mode=sys.argv[1]
assert mode in ('fog','campaign','fire_base','fire_test')
run=root/('fog_lighting' if mode=='fog' else mode)
home=run/'home/base'
base=run/'data/base'
home.mkdir(parents=True,exist_ok=False)
base.mkdir(parents=True)
cache=Path('build/od25/finalbody/home/base/glslcache')
if mode=='campaign' and (root/'fog_lighting/home/base/glslcache').exists():cache=root/'fog_lighting/home/base/glslcache'
shutil.copytree(cache,home/'glslcache')
for f in assets.glob('*.pk3'):
 if f.name.startswith(('assets','improv_1','improv_30')):os.link(f,base/f.name)
pack=root/'improv_20_lightscene.pk3'
os.link(pack,base/pack.name)
if mode=='fire_test':
 extra=Path('build/relighting/rooms19/zz_rooms19_korriban_fx.pk3')
 os.link(extra,base/extra.name)
if mode.startswith('fire_'):
 shutil.copytree(root/'campaign/home/base/glslcache',home/'glslcache',dirs_exist_ok=True)
for name in ['openjk_sp.x86_64.exe','SDL2.dll','rend2_glslc.exe']:shutil.copy2(src/'main'/name,run/name)
shutil.copy2(src/'main/home/base/jagamex86_64.dll',home)
dll=run/'rdsp-rend2_x86_64.dll'
shutil.copy2('build/od25/finalbody/'+dll.name,dll)
exe=run/'openjk_sp.x86_64.exe'
assert b'r_hiddenWindow' in exe.read_bytes()
assert all(x.encode() in dll.read_bytes() for x in ['r_offscreenPresent','r_hiddenWindow','r_lightSceneFogOwner','r_lightSceneGridAuthoritative'])
with zipfile.ZipFile(base/'improv_30_content.pk3') as z:
 cfg=z.read('improv.cfg').decode(errors='ignore')
 assert not re.search(r'(?im)^.*(?:r_hiddenWindow|r_offscreenPresent|r_fullscreen|fs_homepath|vid_restart).*$',cfg)
with zipfile.ZipFile(pack) as z:
 maps=sorted(n.split('/')[1].split('.')[0] for n in z.namelist() if n.endswith('.lightscene.json'))
assert len(maps)==34
if mode.startswith('fire_'):maps=['kor1','kor2']
poses={'hoth2':[6096,-3040,1508,0,-12],'taspir1':[-1456,1960,1336,270,-12],'t1_rail':[5792,0,200,0,-12],'t3_stamp':[-4836,1088,560,155,9],'kor2':[3240,3032,-2528,0,0]}
tour=Path('build/relighting/rooms16/tour.json')
if tour.exists() and 'vjun3' in json.loads(tour.read_bytes()):poses['vjun3']=json.loads(tour.read_bytes())['vjun3'][0][:5]
profile=json.loads(Path('build/od25/finalbody/profile.json').read_bytes())
profile.update(r_lightSceneDirectLayers=0,r_lightSceneObjectSunProjection=0,r_shadowStats=0,r_lightSceneGridAuthoritative=0,r_cameraMode=2,r_autoExposure=1,r_gameplayAutoExposure=1,r_volumetricEmission=1,r_volumetricMultiScatter=1,r_volumetricFogStaticScale=0.1)
for k in ('ShaderAnimation','ShaderStages','CompilerLights','AdditiveLights','PatchLights','ModelLights','BrushLights'):profile['r_volumetric'+k]=1
(run/'profile.json').write_text(json.dumps(profile,indent=2))
cfg=''.join(f'set {k} "{v}"\n' for k,v in profile.items())
(home/'openjk_sp.cfg').write_text(cfg+'\nset r_mode -1\nset r_customwidth 640\nset r_customheight 360\nset r_fullscreen 0\nset r_hiddenWindow 1\nset r_offscreenPresent 1\nset r_picmip 2\nset r_shaderProgramLazy 1\nset r_shaderProgramCache 1\nset r_shaderCompileProcesses 0\nset r_swapInterval 0\nset in_mouse 0\n')
cmd=['set r_mode -1','set r_customwidth 640','set r_customheight 360','set r_fullscreen 0','set r_hiddenWindow 1','set r_offscreenPresent 1','set r_lightSceneGrid 1','set r_lightSceneFogOwner 0','set r_lightSceneGridGuard 0','set r_lightSceneObjectSpotPair 0','set con_notifytime -1','set r_shaderProgramLazy 1','set r_shaderProgramCache 1','set r_shaderCompileProcesses 0','set r_picmip 2','set com_maxfps 125','set com_maxfpsUnfocused 125','set com_maxfpsMinimized 125','set r_swapInterval 0','set in_mouse 0','set in_nograb 1','set r_motionBlur 0','set helpUsObi 1','fixedtime 16','wait 10']
if mode=='fog':
 maps=list(poses)
 cmd+=['r_autoExposure 0','r_gameplayAutoExposure 0','r_cameraMode 1','r_cameraISO 100','r_cameraAperture 8','r_cameraShutterSeconds .016']
for m in maps:
 lines=['echo START_RC_'+m,'devmap '+m,'wait 85','set helpUsObi 1','cg_draw2D 0','cg_drawGun 0','which maps/'+m+'.lightscene.json','which maps/'+m+'/lighting/grid.bin','r_lightSceneGrid','r_lightSceneInfo']
 if mode=='fog':
  lines+=['cam_disable','lock_disable','exitview','god','notarget','noclip','cg_thirdPerson 0','fx_freeze 2','r_captureShaderTime 1000','developer 1','fxcam '+' '.join(map(str,poses[m])),'wait 60','r_volumetricFogStaticScale','r_volumetricModelLights','r_volumetricBrushLights']
  for lab,owner,model in [('base',0,1),('author',1,0),('repeat',1,0)]:
   lines+=['r_volumetricModelLights '+str(model),'r_volumetricBrushLights '+str(model),'r_lightSceneFogOwner '+str(owner),'r_volumetricFogDebug 0','wait 32','echo RC_'+m+'_'+lab,'r_lightSceneInfo','r_vfogLightStats','screenshot_tga '+m+'-'+lab,'wait 5']
   if lab!='repeat':
    lines+=['echo TIMER_'+m+'_'+lab,'r_speeds 100','wait 48','r_speeds 0','echo TIMER_END']
    for debug in [4,5,3]:lines+=['r_volumetricFogDebug '+str(debug),'wait 18','screenshot_tga '+m+'-'+lab+str(debug),'wait 4']
  lines+=['fx_freeze 0','r_volumetricModelLights 1','r_volumetricBrushLights 1','r_lightSceneFogOwner 0']
 else:
  lines+=['wait 32','r_vfogLightStats','r_lightSceneGridTrace 1','wait 2','r_lightSceneGridTrace 0','screenshot_tga '+m,'wait 6']
 if mode.startswith('fire_'):
  lines+=['which maps/'+m+'.ent','which mapcfg/'+m+'.cfg','r_removeLightsFromFx','wait 215','screenshot_tga '+m+'-late','wait 4',
          'cam_disable','lock_disable','exitview','god','notarget','noclip','cg_thirdPerson 1','cg_thirdPersonRange 70']
  poses_fire={'kor1':[(-480,-32,-3024,0)],'kor2':[(3240,3032,-2527.875,0),(11584,2672,-3064,0),(14483.25,-492.75,-3108.75,0)]}
  for i,(x,y,z,yaw) in enumerate(poses_fire[m]):
   lines+=[f'setviewpos {x} {y} {z+24} {yaw} 0','wait 152','screenshot_tga '+m+'-'+str(i)+'-back','wait 4',
           'cg_thirdPersonAngle 150','wait 92','screenshot_tga '+m+'-'+str(i)+'-face','wait 4','cg_thirdPersonAngle 0']
 lines+=['echo END_RC_'+m]
 if mode=='fog':
  # ICARUS can retake control of the camera during the sequence.
  camera=next(s for s in lines if s.startswith('fxcam '))
  locked=[]
  for s in lines:
   if s in ('wait 32','wait 18'):locked+=['developer 1',camera,'developer 0']
   if s.startswith('screenshot_tga'):locked+=['developer 1',camera,'developer 0','wait 4']
   locked.append(s)
   if s==camera:locked.append('developer 0')
  lines=locked
 (home/(m+'_rc.cfg')).write_text('\n'.join(lines)+'\n')
 cmd+=['exec '+m+'_rc.cfg','wait 3']
if mode=='fog':
 for m in ('t3_stamp','kor2','vjun3'):
  if m not in maps:continue
  x=(home/(m+'_rc.cfg')).read_text().replace('echo START_RC_'+m,'echo START_RECHECK_'+m)
  for marker in ('screenshot_tga ','echo RC_','echo TIMER_'):
   x=x.replace(marker+m,marker+'force-'+m)
  x=x.replace('cam_disable','r_volumetricFogCompare 0\nr_volumetricFogHeight 1\nr_volumetricFogHeightCompare 0\nr_volumetricFogHeightBase auto\ncam_disable').replace('560 155 9','600 335 5')
  (home/('force_'+m+'.cfg')).write_text(x)
  cmd+=['exec force_'+m+'.cfg','wait 3']
(home/'autoexec_sp.cfg').write_text('\n'.join(cmd+['echo COMPLETE_RC','quit'])+'\n')
args=[str(exe)]
for k,v in dict(r_hiddenWindow=1,r_offscreenPresent=1,r_fullscreen=0,cl_renderer='rdsp-rend2',fs_basepath=base.parent,fs_homepath=home.parent,s_initsound=0,com_bootlogo=0,logfile=2,r_mode=-1,r_customwidth=640,r_customheight=360,r_shaderProgramLazy=1,r_shaderProgramCache=1,r_shaderCompileProcesses=0).items():
 args+=['+set',k,str(v)]
si=subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,wShowWindow=subprocess.SW_HIDE)
assert exe.name=='openjk_sp.x86_64.exe' and all(args[args.index(k)+1]==v for k,v in [('r_hiddenWindow','1'),('r_offscreenPresent','1'),('r_fullscreen','0')])
with (run/'stdout.txt').open('w') as log:
 subprocess.run(args,cwd=run,startupinfo=si,creationflags=subprocess.CREATE_NO_WINDOW,stdout=log,stderr=subprocess.STDOUT,timeout=10800,check=True)
assert 'COMPLETE_RC' in (home/'qconsole.log').read_text(errors='replace')
print('completed',mode)
