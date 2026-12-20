"""Exercise each froxel packing branch and live reload in a disposable SP home."""
import json
import shutil
import subprocess
import time

from fog_scale_review import ROOT, MAPS, SCALES, settings, command
from projects.relighting import bake_grid as bg


def prepare():
    files = bg.bsp.archive_view()
    for kind in ('rect', 'point', 'spot', 'cookie', 'tube'):
        hashes = set()
        for scale in (SCALES if kind == 'rect' else [0, .3, 1]):
            tag = kind + str(scale)
            name = 'hoth2.lightscene.json'
            scene = json.loads((ROOT/'i1/maps'/name).read_bytes())
            lamp = scene['sources'][0]
            lamp['fogScale'] = scale
            lamp['channels'].update(objects=False, direct=False, indirect=False)
            e = lamp['emitter']
            if kind == 'rect':
                e['luminanceNits'] *= 16
            elif kind == 'tube':
                lamp['emitter'] = dict(kind=kind, start=[6198,-3100,1630], end=[6198,-2980,1630],
                                       radius=6, luminanceNits=500000)
            else:
                light = dict(kind='point', center=[6198,-3040,1630], radius=8, peakCandela=150000)
                if kind != 'point':
                    light.update(kind='spot', direction=[0,0,-1], cosOuter=.3, cosInner=.8,
                                 falloff='linearCosine')
                if kind == 'cookie':
                    light['cookie'] = dict(mode='rgb', up=[1,0,0], path='textures/kejim/flatwhite.jpg')
                lamp['emitter'] = light
            bg.ROOT = ROOT/'shapes'/tag/'maps'
            bg.ROOT.mkdir(parents=True, exist_ok=True)
            (bg.ROOT/name).write_text(json.dumps(scene))
            bg.generate('hoth2', files, True, pilot_points=[MAPS['hoth2'][:3]], output=bg.ROOT)
            hashes.add(bg.sha((bg.ROOT/'hoth2/lighting/grid.bin').read_bytes()))
            yield tag
        assert len(hashes) == 1


def run(tags, label, temporal):
    run = ROOT/label
    home = run/'home/OpenJK'
    home.mkdir(parents=True)
    seed = ROOT/'iso1'
    for f in seed.iterdir():
        if f.suffix in ('.exe', '.dll'):
            shutil.copy2(f,run)
    shutil.copy2(ROOT.parent/'vs/Release/rdsp-rend2_x86_64.dll',run)
    shutil.copy2(run/'jagamex86_64.dll',home)
    shutil.copytree(seed/'home/OpenJK/glslcache',home/'glslcache')
    def install(tag):
        src = ROOT/'shapes'/tag/'maps'
        shutil.copytree(src,home/'maps',dirs_exist_ok=True)

    install(tags[0])
    cfg=settings('i1',label)
    cfg['r_volumetricFogTemporal']=temporal
    (home/'openjk_sp.cfg').write_text(''.join(f'set {k} "{v}"\n' for k,v in cfg.items()))
    commands=(seed/'home/OpenJK/hoth2.cfg').read_text().split('echo SAMPLE_')[0]
    for i,tag in enumerate(tags):
        if i:
            commands+=f'echo SWAP_{tag}\nwait 45\nr_lightSceneReload\nwait 26\n'
        if tag=='cookie1':
            commands+='r_vfogLightVerify\nwait 6\n'
        commands+=f'echo READ_{tag}\nr_lightSceneInfo\nr_vfogLightStats\nr_lightSceneMeter 50\nwait 4\nr_lightSceneMeter 0\n'
    (home/'hoth2.cfg').write_text(commands+'echo CHECK_DONE\nquit\n')
    (home/'autoexec_sp.cfg').write_text('wait 15\nexec hoth2.cfg\n')
    cmd,si=command(run,home,2)
    log=home/'qconsole.log'
    with (run/'console.txt').open('w') as out:
        process=subprocess.Popen(cmd,cwd=run,startupinfo=si,stdout=out,stderr=subprocess.STDOUT)
        for tag in tags[1:]:
            deadline=time.monotonic()+90
            while not log.exists() or ('SWAP_'+tag+'\n') not in log.read_text(errors='replace'):
                assert process.poll() is None and time.monotonic()<deadline,tag
                time.sleep(.02)
            install(tag)
        assert process.wait(timeout=90)==0
    text=log.read_text(errors='replace')
    assert 'CHECK_DONE' in text
    for tag in tags:
        raw=(ROOT/'shapes'/tag/'maps/hoth2.lightscene.json').read_bytes()
        report=text.split('READ_'+tag+'\n')[1].split('SWAP_')[0]
        assert bg.sha(raw) in report and 'cookiesFailed=0' in report,tag
        print(tag,report.split('SceneMeter ')[1].splitlines()[0],flush=True)


if __name__=='__main__':
    tags=list(prepare())
    run(tags,'packing',0)
    run(['rect1','rect0.15','rect0'],'temporal',1)
