"""Hidden SP integration test for LightScene local lights. Run from repository root."""
import argparse, subprocess, shutil, json, struct, re, statistics
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('out',type=Path)
p.add_argument('--bin',type=Path,required=True)
p.add_argument('--engine',type=Path,required=True)
p.add_argument('--game',type=Path,required=True)
p.add_argument('--maps',type=Path,default=Path('build/relighting/lightscene/maps'))
p.add_argument('--install',type=Path,default=Path('C:/Program Files (x86)/Steam/steamapps/common/Jedi Academy/GameData'))
p.add_argument('--mode',type=int,default=2)
p.add_argument('--physical',type=int,default=0)
p.add_argument('--budget',type=int,default=64)
p.add_argument('--fog',type=int,default=0)
p.add_argument('--forward',type=int,default=1)
p.add_argument('--case',choices=['campaign','empty','missing','diffuse','cookie-off','unbaked'],default='campaign')
p.add_argument('--maps-list',nargs='+',default=['hoth3','taspir1','vjun3'])
args=p.parse_args()
if args.case!='campaign': args.maps_list=['t2_rogue']
if 't2_rogue' in args.maps_list and args.maps_list[-1]!='t2_rogue': p.error('Place the cookie fixture last')
run=args.out.resolve()
home=run/'home/OpenJK'
(home/'maps').mkdir(parents=True,exist_ok=False)
for f in ['rend2_glslc.exe','rdsp-rend2_x86_64.dll']:
    shutil.copy2(args.bin/f,run)
shutil.copy2('lib/SDL2/bin/x64/SDL2.dll',run)
shutil.copy2(args.game,home)
shutil.copy2(args.game,run)
engine=run/'openjk_sp.x86_64.exe'
shutil.copy2(args.engine,engine)
settings=dict(r_hiddenWindow=1,s_initsound=0,cl_renderer="rdsp-rend2",r_lightScene=args.mode,
    r_lightSceneLocal=1,r_lightSceneCookies=int(args.case!='cookie-off'),r_spotLights=1,r_spotLightCookies=2,
    r_ltcAreaLights=1,r_ltcMaxLights=args.budget,r_forwardPlus=args.forward,
    r_pbrPhysical=args.physical,r_mode=-1,r_customwidth=640,r_customheight=360,
    r_fullscreen=0,r_swapInterval=0,com_maxfps=0,com_maxfpsMinimized=0,com_maxfpsUnfocused=0,
    com_bootlogo=0,in_mouse=0,logfile=2,r_volumetricFog=args.fog,r_volumetricAreaLights=1,
    r_specularMapping=int(args.case!='diffuse'),r_offscreenPresent=1,cg_thirdPerson=0,cg_draw2D=0,cg_drawGun=0,
    r_hdr=1,r_picmip=2,r_shaderProgramLazy=1,r_shaderCompileProcesses=0,
    r_captureShaderTime=0,r_autoExposure=0,con_notifytime=-1,
    cg_bobup=0,cg_bobpitch=0,cg_bobroll=0,cg_runpitch=0,cg_runroll=0)
if args.case=='unbaked':
    settings.update(r_linearLighting=1,r_ssgi=0,r_diffuseIBL=0,r_lightReconUse=0,r_fullbright=0,
                    r_ltcAutoAreaLights=0,r_forceSun=0,r_sunlightMode=0,r_atmosphere=0)
commands=['set helpUsObi 1','fixedtime 40','wait 60']
for name in args.maps_list:
    scene=home/f'maps/{name}.lightscene.json'
    shutil.copy2(args.maps/scene.name,scene)
    doc=json.loads(scene.read_bytes())
    if name=='t2_rogue':
        a,b=doc['sources'][:2]
        for s in (a,b):
            s['rangeWorld']=900
            s['channels'].update(fog=True,objects=True,specular=True)
        a['emitter']=dict(kind='spot',center=[1872,-2040,-476],radius=8,peakCandela=900000,
            direction=[0,1,0],cosInner=.94,cosOuter=.72,falloff='linearCosine',
            cookie=dict(path='textures/ls_test.tga',mode='rgb',up=[0,0,1]))
        b['emitter']=dict(kind='point',center=[1800,-1950,-490],radius=8,peakCandela=24000)
        doc['sources']=[a,b]
        scene.write_text(json.dumps(doc))
        (home/'textures').mkdir()
        (home/'textures/ls_test.tga').write_bytes(struct.pack('<BBB9xHHBB',0,0,2,2,2,24,32)+bytes([0,0,255,0,255,0,255,0,0,0,0,0]))
    if args.case=='unbaked':
        import sys
        sys.path.insert(0,str(Path('tools/rend2').resolve()))
        from capture_sky_diffuse import masked_bsp, read_bsp, sha
        original,_=read_bsp(args.install/'base',f'maps/{name}.bsp')
        assert sha(original)==doc['bspSha256']
        masked=masked_bsp(original)
        (home/f'maps/{name}.bsp').write_bytes(masked)
        doc['bspSha256']=sha(masked)
        scene.write_text(json.dumps(doc))
    if args.case in ('empty','missing','diffuse','cookie-off'):
        legacy=dict(type='rect',center=[1872,-2020,-480],right=[1,0,0],up=[0,0,1],
                    halfWidth=25,halfHeight=25,color=[1,0,0],intensity=10)
        (home/f'maps/{name}.arealights.json').write_text(json.dumps(dict(lights=[legacy])))
    if args.case=='empty':
        doc['sources']=[]
    if args.case=='missing':
        doc['sources'][0]['emitter']['cookie']['path']='textures/ls_absent.tga'
    if args.case in ('empty','missing'):
        scene.write_text(json.dumps(doc))
    pos={'hoth3':'8670 -2349 -60 164','t2_rogue':'1872 -2064 -499 90'}.get(name)
    if not pos:
        s=next((x for x in doc['sources'] if x['emitter']['kind']=='spot'),doc['sources'][0])
        e=s['emitter']
        c=e.get('center',e.get('start'))
        pos=' '.join(str(round(x)) for x in c)+' 90'
    commands+=['devmap '+name,'wait 120','set helpUsObi 1','fixedtime 40','exitview','cam_disable','lock_disable',
        'god','notarget','noclip','cg_thirdPerson 0','setviewpos '+pos,'wait 60','fx_freeze 2',
        'r_drawentities 0','setviewpos '+pos,'wait 45','viewpos','r_lightSceneInfo','r_pbrInfo',
        'screenshot_tga '+name,'wait 10','echo BENCH_'+name,'com_speeds 1','r_speeds 100','wait 150',
        'r_speeds 0','com_speeds 0','echo END_'+name,'r_lightSceneInfo','r_lightSceneInfo']
    for cap in ((8,2,0,64) if args.case=='campaign' and name!='t2_rogue' else ()):
        tag=name+'_'+str(cap)
        commands += ['r_ltcMaxLights '+str(cap),'wait 60','screenshot_tga '+tag,'wait 10','echo BENCH_'+tag,'r_speeds 100','wait 180','r_speeds 0','echo END_'+tag,'r_lightSceneInfo']
    commands+=['r_drawentities 1','fx_freeze 0']
if name=='t2_rogue' and args.case in ('campaign','cookie-off','unbaked'):
    commands+=['r_drawentities 0','r_spotLightCookieDebug 2','wait 15','screenshot_tga cookie','wait 10',
        'r_spotLightCookieDebug 0','r_lightSceneReload','wait 15','r_lightSceneInfo',
        'r_spotLights 0','wait 10','r_lightSceneInfo','screenshot_tga nospot','wait 10']
if args.case=='empty':
    commands+=['r_lightSceneLocal 0','vid_restart','wait 150','r_lightSceneInfo','echo ROLLBACK_DONE']
commands+=['echo LOCAL_DONE','wait 5','quit']
(home/'autoexec_sp.cfg').write_text('\n'.join([f'set {k} "{v}"' for k,v in settings.items()]+commands)+'\n')
si=subprocess.STARTUPINFO()
si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
si.wShowWindow=0
cmd=[str(engine),'+set','r_hiddenWindow','1','+set','s_initsound','0','+set','fs_basepath',str(args.install.resolve()),'+set','fs_homepath',str(run/'home'),'+set','fs_game','OpenJK']
with (run/'console.txt').open('w') as out:
    result=subprocess.run(cmd,cwd=run,startupinfo=si,stdout=out,stderr=out,timeout=240)
log=(home/'qconsole.log').read_text(errors='replace')
print('\n'.join(l for l in log.splitlines() if 'Local ' in l or 'LightScene mode' in l or 'ERROR' in l)[-1900:])
assert result.returncode==0 and 'LOCAL_DONE' in log,run

if args.mode==2:
    if args.case=='missing':
        assert 'status=unavailable' in log and 'Local owner=legacy' in log
        assert 't2_rogue.arealights.json: 1 area lights' in log
    elif args.case=='empty':
        assert 'status=empty' in log and 'Local owner=LightScene' in log and 'ROLLBACK_DONE' in log
        assert log.count('t2_rogue.arealights.json: 1 area lights')==1
    else:
        assert 'Local owner=LightScene' in log and '.arealights.json: 1 area lights' not in log
        if 'hoth3' in args.maps_list: assert 'rect=402 tube=14 spot=14 point=0' in log
        if 'taspir1' in args.maps_list: assert 'spot=12 point=0' in log
        if 'vjun3' in args.maps_list and args.forward: assert re.search(r'Local rect total=1130 .*dropped=[1-9]',log)
        if 't2_rogue' in args.maps_list:
            if args.case=='cookie-off':
                assert 'cookiesFailed=1' in log and 'Local spot total=1 eligible=1' not in log
            elif args.case=='diffuse':
                assert 'Local point total=1 eligible=1' not in log and 'Local spot total=1 eligible=1' not in log
            else:
                if args.case=='unbaked':
                    assert 'localDirect=unbaked' in log and 'reason=required spot disabled' in log
                else:
                    assert 'localDirect=unbaked' not in log
                assert 'Local spot total=1 eligible=1 submitted=1' in log
                assert 'Local point total=1 eligible=1 submitted=1' in log
                assert 'Local spot total=1 eligible=0 submitted=0 culled=0 dropped=0 unsupported=1' in log
                assert f'generation={len(args.maps_list)+1} ' in log
                image=(home/'screenshots/cookie.tga').read_bytes()
                assert image[16:18]==bytes([24,0])
                if args.case=='unbaked':
                    def bridge_mean(name):
                        data=(home/f'screenshots/{name}.tga').read_bytes()
                        rows=[data[18+3*(640*y+180):18+3*(640*y+460)] for y in range(14,74)]
                        return statistics.mean(b''.join(rows))
                    assert bridge_mean('t2_rogue') > bridge_mean('nospot')+2
                # Bottom-left blue, bottom-right black. The green corner
                # above it contributes more on the right at this footprint.
                def sample(x):
                    offset=18+3*((359-304)*640+x)
                    return image[offset:offset+3]
                left,right=sample(235),sample(395)
                assert left[0]>right[0] and left[1]<right[1],(left,right)
        for row in re.findall(r'Local \w+ total=(\d+) eligible=(\d+) submitted=(\d+) culled=(\d+) dropped=(\d+) unsupported=(\d+)',log):
            total,eligible,submitted,culled,dropped,unsupported=map(int,row)
            assert total==eligible+culled+unsupported and eligible==submitted+dropped,row
else:
    assert 'Local owner=' not in log
for tag in re.findall(r'BENCH_(\w+)',log):
    segment=log.split('BENCH_'+tag)[1].split('END_'+tag)[0]
    timings=sorted(float(t) for t in re.findall(r'Main View 0: ([0-9.]+)ms',segment))
    if timings:
        print(tag,len(timings),'median',round(statistics.median(timings),3),'p95',timings[int(.95*len(timings))])
