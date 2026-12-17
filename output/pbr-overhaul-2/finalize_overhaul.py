"""Cross-check the finished archive against the previous queue and compile audit results."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import zipfile

EMISSIVE_INPUTS = {
    'textures/korriban/k_floorlava_glow': 'textures/korriban/k_floorlava',
    'textures/taspir/lamp2_bulb_glow': 'textures/taspir/lamp2_bulb',
    'textures/yavin/stone_tile2_glow': 'textures/yavin/stone_tile2',
}
STAGE_REVIEW = {'legacy_path_review','lighting_unverified','glass','lava','water_or_slime','fog','sky',
                'partial','missing_maps','no_surface_texture'}

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def write(path, data):
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def short_reason(why):
    groups = {
        'character_icon':'Портреты и UI',
        'emission_or_overlay':'Glow, emissive, пульсирующие стадии и вспомогательные слои',
        'emission_mask':'Маски emissive',
        'shader_data_input':'Технические входы действующих шейдеров',
        'environment_lookup':'Текстуры отражения legacy-шейдеров',
        'decal_or_detail':'Декали и слои детализации',
        'translucent_shading_review':'Полупрозрачные стадии',
        'animated_fx':'Анимированные и экранные эффекты',
        'glass':'Стекло',
        'water_or_slime':'Вода, охлаждающие жидкости и слизь',
        'lava':'Стадии лавы',
        'sky':'Небо',
        'fog':'Туман',
        'compiler_or_collision':'Метки компилятора и коллизии',
        'engine_helper':'Служебные текстуры движка',
        'existing_explicit_map':'Явная PBR-карта уже указана в действующем шейдере',
        'empty_or_mask_only':'Пустые изображения или отдельные маски',
        'special_pass_only':'Данные для специализированного прохода',
        'fx_ui':'Интерфейс или эффект',
    }
    return groups.get(why,why)

def pk3_hash(path):
    with path.open('rb') as file:
        result=hashlib.sha256()
        for block in iter(lambda:file.read(1024*1024),b''):
            result.update(block)
        return result.hexdigest()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('receipts',type=Path,nargs='*')
    parser.add_argument('--package',type=Path)
    args=parser.parse_args()
    out=args.out
    base=read(out/'reviewed-coverage.json')
    after=read(out/'after'/'coverage.json')
    data=read(out/'material-manifest.json')
    textures=data['textures']
    exceptions=data['exceptions']
    for key,shader in EMISSIVE_INPUTS.items():
        exceptions.setdefault(key,dict(reason='emission_mask',shaders=[shader],
            files=base['textures'][key]['files'],references=[]))
    original_queue={key for key,row in base['textures'].items() if row['scope']=='world_or_model_candidate'
                    and row['status']=='missing'}
    overlaps=original_queue & textures.keys() & exceptions.keys()
    missing=sorted(original_queue-textures.keys()-exceptions.keys())
    if overlaps or missing:
        raise ValueError({'overlaps':sorted(overlaps),'missing':missing})
    package=args.package or (out/'assets9_pbr_overhaul_2.pk3')
    with zipfile.ZipFile(package) as archive:
        names=set(archive.namelist())
        if json.loads(archive.read('pbr_sources/manifest.json')) != data:
            raise ValueError('External manifest does not match the packed manifest')
        descriptions={path for row in textures.values() for path in row['output']}
        packed={name for name in names if name.endswith('.png')}
        if descriptions != packed:
            raise ValueError(f'Manifest/PNG mismatch: {len(packed-descriptions)} extra, {len(descriptions-packed)} missing')
        for key,row in textures.items():
            if not set(row['output'])<=names:
                raise ValueError('Missing packed material '+key)
            if row.get('rmo_path',key+'_rmo.png') not in row['output']:
                raise ValueError('No matching companion filename '+key)
            if 'mask' in row and (len(row['profiles'])!=2 or row['mask'] not in names):
                raise ValueError('Incomplete two-profile material '+key)
        for key,owner in EMISSIVE_INPUTS.items():
            name='shaders/'+owner.split('/')[1]+'.mtr'
            if not re.search(r'(?im)^\s*emissiveMap\s+'+re.escape(key)+r'\s*$',archive.read(name).decode('latin1')):
                raise ValueError('Expected emission channel '+key)
    statuses=Counter()
    dispositions={}
    for key in sorted(original_queue):
        if key in textures:
            statuses['added_map']+=1
            row=textures[key]
            dispositions[key]=dict(disposition='added_map',profiles=row['profiles'],mask=row.get('mask'),
                                   evidence=row.get('evidence','previous_visual_review'))
        else:
            disposition=exceptions[key]['reason']
            statuses[disposition]+=1
            dispositions[key]=dict(disposition=disposition, shaders=exceptions[key]['shaders'])
    write(out/'stock-queue-closure.json',dict(total=len(original_queue),rows=dispositions,
                                             counts=dict(statuses),unresolved=missing))
    write(out/'renderer-exceptions.json',exceptions)
    grouped=Counter(row['reason'] for row in exceptions.values())
    lookup={key for key in original_queue if key in textures}
    records=[]
    for shader,defs in sorted(after['shaders'].items()):
        for variant in defs:
            if variant['status'] in STAGE_REVIEW or (variant.get('blockers') and variant.get('references')):
                relevant={key for row in variant['stages'] for key in row['textures']}
                records.append(dict(shader=shader,status=variant['status'],file=variant['script'],
                    blockers=variant['blockers'],references=variant['references'],
                    expansion_maps=sorted(relevant&textures.keys()),
                    relevant_exceptions=sorted(relevant&exceptions.keys())))
    write(out/'renderer-stage-audit.json',records)
    lines=['СВОДКА ПО ОЧЕРЕДИ ВТОРОГО OVERHAUL','',
           f'Предыдущая очередь: {len(original_queue)} стоковых текстур.',
           f'Добавлены карты: {len(lookup)}. По остальным есть указанный путь или исключение: {len(original_queue)-len(lookup)}.',
           f'Остались без решения в статическом учёте: {len(missing)}.',
           f'Всего новых RMO в пакете: {len(textures)}.',
           f'Двухпрофильных масок в пакете: {sum("mask" in r for r in textures.values())}.',
           f'Привязки emissiveMap: {len(data["emissive"])}.','',
           'Количества по исключениям']
    lines += [f'{count:5}  {short_reason(reason)}' for reason,count in grouped.most_common()]
    lines += ['', 'Статический учёт раздельно проверяет карты поверхности и вспомогательные слои.',
              'Доступность карты не гарантирует вызов lightall конкретным проходом.',
              'Для статических смесей после подготовки маска сведена в roughness и metalness.',
              'AO оставлена нейтральной у процедурных карт.',
              'Автоматические профили и маски отмечены в material-manifest.json.',
              'Индивидуальная визуальная проверка всех автоматически обработанных карт ещё не завершена.',
              '', 'Подробности по текстурам и стадиям находятся в renderer-exceptions.json и renderer-stage-audit.json.']
    (out/'coverage-summary.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    if args.receipts:
        registered=set()
        rendered=set()
        g=Counter()
        proof=[]
        run_lines=['Rend2. Закрытые проверки однопользовательских карт.','']
        for file in args.receipts:
            run_lines.extend(['',file.stem])
            for map_name, rows in read(file).items():
                found=set()
                used=set()
                for row in rows:
                    m=re.search(r'\(map ((?:textures|models)/.*?)_rmo_ORMS\)',row)
                    if m and m[1] in textures:
                        found.add(m[1])
                        if re.search(r'\*\s+\S+',row):
                            used.add(m[1])
                            proof.append(row)
                    if 'GOURAUD' in row:
                        g[map_name]+=1
                registered |= found
                rendered |= used
                run_lines.append(f'{map_name}  карт привязано {len(found):4}  карт замечено на экране {len(used):4}')
        run_lines+=['',f'Уникальных привязанных карт дополнения: {len(registered)}.',
                     f'Уникальных карт в отрисованных стадиях на проверенных ракурсах: {len(rendered)}.',
                     'Оставшиеся пути GOURAUD в этих дампах: '+str(dict(g))+'.',
                     'Проверки с именами converted, release и final используют совместимую legacy-конверсию.',
                     'Проверки default и package выполнены с legacy-конверсией, выключенной по умолчанию.',
                     'Запись package получена на итоговом архиве. Остальные записи получены на промежуточных сборках.',
                     'Загрузка сцен и привязка карт не измеряют качество roughness и масок.',
                     '',f'PK3 SHA-256: {pk3_hash(package)}.']
        (out/'runtime-validation.txt').write_text('\n'.join(run_lines)+'\n',encoding='utf-8')
        (out/'runtime-drawn-materials.txt').write_text('\n'.join(proof)+'\n',encoding='utf-8')
    print('\n'.join(lines[:8]))

if __name__=='__main__':
    main()
