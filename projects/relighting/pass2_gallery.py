"""Publish a non-destructive recommended set, measured paired captures and SH audit."""
from pathlib import Path
import csv
import json
import shutil
import numpy as np
from PIL import Image
from .pass2 import OUT, ROOT, signature, check
from .pass2_pairs import targets

PUB=OUT/'review'
HERE=Path(__file__).parent
RUN=ROOT/'spec-review/paired-tourC/home/OpenJK'
NOTES={
    'hoth2':'Холодный свет через лёд оставлен. Линейные плафоны уже представлены в сцене.',
    'hoth3':'Сохранены свет через трещины и реальные терминалы. На светлом фоне мелкие отражения слабо различимы.',
    'kor1':'Убран блик вспомогательной подсветки прохода. Отражения огня и лавы сохранены.',
    'kor2':'В сводах оставил только отражения от видимых источников. Форму подвесных чаш сохранил.',
    't1_danger':'Большая часть вида занята песком и небом. Корпус корабля не превращал в лампу.',
    't1_fatal':'У вспомогательной подсветки ангара и служебного прохода выключил блик. Светящиеся трубки сохранены.',
    't1_inter':'Сохранил мягкие отражения в камне до появления локального IBL. На пробе теряется рисунок поверхности.',
    't1_rail':'Исключил 17 пробных полос и панелей. Поезд движется, в разнице виден сдвиг контуров.',
    't1_sour':'Отключил отражения скрытого заполнения. Посадочные огни оставил с исходной формой.',
    't1_surprise':'Сохранил протяжённые плафоны пещеры. В первом проходе точки не показали явного выигрыша.',
    't2_dpred':'Убрал блики подставного света переходов. Основные световые полосы остались.',
    't2_rancor':'Отделил подсветку маршрута от отражений решёток. Экраны повторно не добавлял.',
    't2_rogue':'Добавил восемь тёплых прямоугольников для отражений окон прохода. Не участвуют в diffuse, SH и тумане.',
    't2_trip':'Сохранил мягкую составляющую в отсутствие отражения окружения. Три вспомогательных лампы составляют весь местный список.',
    't2_wedge':'Панели и потолочные огни оставлены. Движущимся дверям статический блик не назначал.',
    't3_bounty':'Четыре дополнительных белых огня за решёткой почти не видны. Исходный набор оставлен целиком.',
    't3_byss':'Убрал отражение заполнения ангара, сохранил контуры реальных панелей.',
    't3_hevil':'Убрал отражение вспомогательного света моста. Световые рамки не дублировал.',
    't3_rift':'Сохранил протяжённый свет скал. На синем камне мягкие отражения помогают читать рельеф.',
    't3_stamp':'У 17 имитаций отражённого света убрал прямой блик. Вклад в SH сохранён. Недостаток света в цехе требует отдельного решения.',
    'taspir1':'Оставлены трубки, конусы и цветные панели. Ржавый металл не назначал источником.',
    'taspir2':'Сохранены лава и видимые лампы резервуаров. Отдельных статических огней дверям не добавлял.',
    'vjun1':'Янтарные полосы и решётки уже представлены. Подсветку переключателей не запекал.',
    'vjun2':'Семь пробных янтарных полос почти не видны в бюджете 64. Калибровку граней из первого прохода не подмешивал.',
    'vjun3':'Проверены четыре дополнительных прямоугольника консолей. Вблизи вклад неразличим, на расстоянии меняется отбор. Не включал.',
    'yavin1':'Сохранил широкие отражения кабины. Корпус и двери корабля не являются самостоятельными лампами.',
    'yavin1b':'Убрал блик от служебной подсветки прохода, сохранил имеющиеся источники.',
    'yavin2':'Убрал блики вспомогательных сводов и проходов. Свет от огня сохранён.'
}
for i in range(1,7):
    NOTES['academy'+str(i)]='Сохранил мягкую составляющую на ступенях и у окон. Без IBL её удаление обедняет рисунок камня.'
USE=set('kor1 kor2 t1_fatal t1_sour t2_dpred t2_rancor t2_rogue t3_byss t3_hevil t3_stamp yavin1b yavin2'.split())


def validate(old,new,meta):
    assert {k:v for k,v in old.items() if k!='sources'}=={k:v for k,v in new.items() if k!='sources'}
    check(new)
    muted=[]
    for i,s in enumerate(old['sources']):
        t=new['sources'][i]
        if s!=t:
            assert s['channels']['specular'] and t==dict(s,channels=dict(s['channels'],specular=False))
            muted.append(s['id'])
    added=new['sources'][len(old['sources']):]
    assert len(added)==meta['added'] and muted==meta['muted']
    for s in added:
        assert s['channels']==dict(specular=True,objects=True,shadows=False,fog=False,direct=False,indirect=False)


def run():
    proposals=json.loads((OUT/'manifest.json').read_bytes())
    assert set(proposals)==set(NOTES)
    (PUB/'maps').mkdir(parents=True,exist_ok=True)
    (PUB/'frames').mkdir(exist_ok=True)
    log=(RUN/'qconsole.log').read_text(errors='replace')
    assert 'SPEC_DONE' in log
    blocks={v.splitlines()[0].strip():v.split('Wrote screenshots/')[0] for v in log.split('POSE_')[1:]}
    manifest={}
    rows=[]
    cards=[]
    for m,meta in proposals.items():
        name=m+'.lightscene.json'
        raw=(ROOT/'lightscene/maps'/name).read_bytes()
        trial=(OUT/'maps'/name).read_bytes()
        assert signature(raw)==meta['original'] and signature(trial)==meta['sha256']
        validate(json.loads(raw),json.loads(trial),meta)
        accept=m in USE
        data=trial if accept else raw
        (PUB/'maps'/name).write_bytes(data)
        changed=raw!=trial
        manifest[m]=dict(sha256=signature(data),original=signature(raw),trial=signature(trial),
            decision='apply' if accept else 'retain',added=meta['added'] if accept else 0,
            muted=meta['muted'] if accept else [],note=NOTES[m])
        views=[]
        for i,_ in targets(m,meta['added']):
            stem=f'{m}-{i}'
            def read(v,digest):
                key=stem+'-'+v
                section=blocks[key]
                if 'scene='+digest not in section or 'localDirect=legacy' not in section:
                    raise ValueError(key)
                with Image.open(RUN/'screenshots'/(key+'.tga')) as image:
                    return np.array(image.convert('RGB'),dtype=np.int16)
            a=read('before',meta['original'])
            b=read('after',meta['sha256']) if changed else a
            delta=np.abs(a-b)
            rows.append(dict(map=m,view=i,paired=changed,applied=accept,
                mae=float(delta.mean()) if changed else '',peak=int(delta.max()) if changed else ''))
            img=np.concatenate([a*2,b*2,delta*6],axis=1) if changed else a*2
            Image.fromarray(np.minimum(255,img).astype('uint8')).save(PUB/'frames'/(stem+'.png'))
            views.append(f'<figure><figcaption>{m} · {i}</figcaption><img loading="lazy" alt="{stem}" src="frames/{stem}.png"></figure>')
        status='Принято' if accept else 'Сохранён исходный вариант' if changed else 'Без правок'
        legend='Исходный ×2　 /　 Проба ×2　 /　 Разница ×6' if changed else 'Исходный specular ×2'
        cards.append(f'<article id="{m}"><h2>{m} · {status}</h2><p>{NOTES[m]}</p><small>{legend}</small>'+''.join(views)+'</article>')
    (PUB/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf8')
    with (PUB/'views.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    nav=' '.join(f'<a href="#{m}">{m}</a>' for m in proposals)
    (PUB/'index.html').write_text("""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jedi Academy · Блики на 34 картах</title>
<style>body{max-width:960px;margin:4vh auto;color:#e3e7ed;background:#10141b;font:16px/1.55 system-ui;padding:0 16px}
a{color:#9fcceb;display:inline-block;padding:3px 7px}article{margin:44px 0;border-top:1px solid #55616f}small,figcaption{color:#adc0cb}
figure{margin:14px 0}img{max-width:100%;height:auto}h2{font-size:21px}nav{position:sticky;top:0;background:#10141bf7;font-size:13px}article{scroll-margin-top:150px}
@media(max-width:700px){nav{position:static}}</style>
<h1>Jedi Academy · Проверка бликов</h1>
<p>Скрытый SP, штатные карты, диагностический вывод specular. Указано усиление после вывода на экран. Справа абсолютная разница. Анимация и движение сцены тоже попадают в разницу. На картах без пробной правки показан один вариант. Решение относится к файлам в maps.</p>""" +'<nav>'+nav+'</nav>'+''.join(cards)+'</html>',encoding='utf8')
    for n in ['cells.csv','receivers.csv','stamp.json']:
        shutil.copyfile(OUT/n,PUB/n)
    for n in ['GRID_REVIEW.md','PASS2.md']:
        shutil.copyfile(HERE/'lightscene'/n,PUB/n)
    print(len(rows),sum(v['paired'] for v in rows),sum(len(v['muted']) for v in manifest.values()))


if __name__=='__main__':
    run()
