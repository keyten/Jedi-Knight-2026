"""Collect one hidden SP material dump for every stock campaign BSP."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile

def main():
    src,pkg,run,output=map(Path,sys.argv[1:5])
    output.mkdir(parents=True,exist_ok=True)
    maps=set()
    for i in range(4):
        with ZipFile(src/'base'/f'assets{i}.pk3') as archive:
            maps.update(m[5:-4] for m in archive.namelist() if re.fullmatch(r'maps/[^/]+\.bsp',m,re.I))
    maps=sorted(maps)
    checker=Path(__file__).with_name('runtime_check.py')
    passes={}
    failures={}
    for start in range(0,len(maps),5):
        group=maps[start:start+5]
        chunk=output/f'campaign-{start//5+1:02}.json'
        command=[sys.executable,str(checker),str(src),str(pkg),str(run),*group,
                 '--report',str(chunk),'--wait-frames','36','--quiet-engine','--timeout','200']
        attempt=subprocess.run(command,check=False)
        log=run/'home'/'base'/'qconsole.log'
        if log.exists():
            shutil.copyfile(log,chunk.with_suffix('.log'))
        found=json.loads(chunk.read_text(encoding='utf-8')) if chunk.exists() else {}
        passes.update({name: rows for name,rows in found.items() if rows})
        for name in group:
            if name in passes:
                continue
            individual=output/f'retry-{name}.json'
            attempt=subprocess.run([sys.executable,str(checker),str(src),str(pkg),str(run),name,
                '--report',str(individual),'--wait-frames','60','--quiet-engine','--timeout','90'],check=False)
            if log.exists():
                shutil.copyfile(log,individual.with_suffix('.log'))
            found=json.loads(individual.read_text(encoding='utf-8')) if individual.exists() else {}
            if attempt.returncode==0 and found.get(name):
                passes[name]=found[name]
            else:
                failures[name]=attempt.returncode
        data=dict(expected=maps, maps=passes,failures=failures,pending=[n for n in maps if n not in passes and n not in failures])
        (output/'campaign-dumps.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
        print(f'{len(passes)}/{len(maps)} campaign maps dumped, {len(failures)} failed',flush=True)
    return bool(failures)

if __name__=='__main__':
    sys.exit(main())
