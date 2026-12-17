"""Build an offline report with switchable sky scenarios."""
from html import escape
from .campaign_audit import OUT, load

PERIOD={"day":"День","twilight":"Сумерки","night":"Ночь","space":"Орбита","interior":"Без неба"}
BEAM={"sun":"Солнце","moon":"Луна","none":"—"}


def number(v):
    return f"{v:,.3f}".rstrip("0").rstrip(".").replace(","," ").replace(".",",")


def run():
    audit=load(OUT/"campaign.json")
    sensitivity=load(OUT/"sensitivity.json")
    maps=audit["maps"]
    html=['''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Ревизия света · Jedi Academy</title>
<style>
body{max-width:1160px;margin:auto;padding:35px 4%;background:#101720;color:#e6edf6;font:16px/1.55 system-ui}
h1{font-size:clamp(35px,5vw,60px);letter-spacing:-.04em;margin:.15em 0}h2{margin:1.65em 0 .45em}
a{color:#8dd6ff;text-underline-offset:4px}strong,.warm{color:#ffd395}p{max-width:92ch}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
td,th{padding:9px 10px;border-bottom:1px solid #334050;text-align:right;white-space:nowrap}
td:first-child,th:first-child{text-align:left}tr:hover{background:#1c2a36}
th,small{color:#acbdd1}.scroll{overflow-x:auto}select{background:#1b2c3d;color:white;padding:9px;border:1px solid #596b7e;border-radius:6px;font:inherit}
.controls{display:flex;gap:18px;flex-wrap:wrap;margin:20px 0}.sky{color:#8dd6ff}
#maps td:last-child a{margin-left:10px}.list{display:flex;gap:20px;flex-wrap:wrap}
</style><strong>JEDI ACADEMY / ПЕРЕД ЗАПЕКАНИЕМ</strong>
<h1>Ревизия освещения</h1>
<p>34 карты · 9 920 источников · 3 дубля исключены. Файлы ниже собраны отдельно от проверенных игровых версий. Исходные галереи относятся к прежним спискам.</p>
<div class="list"><a href="#sky">Небо</a><a href="#risk">Проверка маршрутов</a><a href="#library">Библиотеки</a><a href="campaign.json">Данные</a><a href="METHOD.md">Методика</a></div>
<h2 id="sky">Небо и локальный свет</h2>
<p>Купол даёт рассеянный свет на горизонтали. Для прямого света указана освещённость плоскости, обращённой к источнику. Итог на открытой горизонтали учитывает высоту солнца или луны. Затенение и переотражения в эту таблицу не входят.</p>
<div class="controls"><label>Группа <select id="period"><option value="">Все карты</option>''']
    html.extend(f'<option value="{k}">{v}</option>' for k,v in PERIOD.items())
    html.append('''</select></label><label>Освещённость <select id="scenario"><option value="base">Эквивалент предпросмотра</option><option value="trial">Пробные значения</option></select></label></div>
<p id="hint">Эквивалент по шкале движка. Числа не получены измерением реального света.</p>
<div class="scroll"><table id="maps"><thead><tr><th>Карта</th><th>Среда</th><th>Луч</th><th class="sky">Купол, лк</th><th class="warm">Прямой, лк</th><th>Итого, лк</th><th>Ламп</th><th>Из них spot</th><th>Файлы</th></tr></thead><tbody>''')
    for m,r in maps.items():
        s=r["sky"]
        links="".join(f'<a href="{m}.{suffix}.json">{label}</a>' for suffix,label in
                      [("lighting","Список"),("edits","Правки"),("photometry","Единицы"),("arealights","LTC")])
        cells=""
        for k,style in zip(("diffuseHorizontalLux","directNormalLux","globalHorizontalLux"),("sky","warm","")):
            a,b=[number(s[x][k]) for x in ("previewEquivalent","studyOnly")]
            cells+=f'<td class="{style}" data-base="{a}" data-trial="{b}">{a}</td>'
        html.append(f'<tr data-period="{s["period"]}"><td>{m}</td><td>{PERIOD[s["period"]]}</td><td>{BEAM[s["beam"]]}</td>{cells}<td>{r["count"]}</td><td>{r["spots"] or "—"}</td><td>{links}</td></tr>')
    html.append('''</tbody></table></div>
<p><b>Список</b> содержит все формы в исходных относительных единицах. <b>Единицы</b> связывает каждый ID с фотометрическим эквивалентом. <b>LTC</b> содержит только прямоугольники и линии с luminanceNits. 41 конус сохранён отдельно внутри фотометрических данных. При запекании брать за основу полный список.</p>
<h2 id="risk">Если изменить только небо</h2>
<p>Точки пола ниже 0,002 после двух отражений, до автоэкспозиции. Мощность локальных источников фиксирована. Это проверка чувствительности к изменению неба. О видимости в движении по ней судить нельзя.</p>
<div class="scroll"><table><tr><th>Карта</th><th>Проверено</th><th>Сейчас</th><th>Проба</th><th>Медиана сейчас</th><th>Медиана пробы</th></tr>''')
    for m,r in sensitivity.items():
        html.append(f'<tr><td>{m}</td><td>{r["tested"]}</td><td>{r["before"]}</td><td class="warm">{r["after"]}</td><td>{number(r["medians"][0])}</td><td>{number(r["medians"][1])}</td></tr>')
    html.append('''</table></div><p><a href="sensitivity.json">Номера точек для повторной проверки</a></p>
<h2 id="library">Разброс мощности</h2>
<p>Проверены 722 записи индекса моделей, 84 профиля, 97 шаблонов и 380 материалов с правилами или свечением. Ниже показаны отношения медиан от 5× для одного ресурса на разных картах. У моделей сравнивается номинальный поток на источник, у материалов — яркость излучающей площади. Разная геометрия или назначение могут объяснять разницу.</p>
<div class="scroll"><table><tr><th>Ресурс</th><th>Мин.</th><th>Макс.</th><th>Разница</th></tr>''')
    for k,r in sorted(audit["usage"].items(),key=lambda kv:-kv[1]["ratio"]):
        if r["ratio"]<5:continue
        v=r["medians"]
        unit="лм" if r["metric"]=="nominalLumens" else "кд/м²"
        cells="".join(f"<td>{m} · {number(round(v[m]))} {unit}</td>" for m in [min(v,key=v.get),max(v,key=v.get)])
        html.append(f'<tr><td>{escape(k)}</td>{cells}<td class="warm">{r["ratio"]:.1f}×</td></tr>')
    html.append('''</table></div><p><a href="libraries.json">Политики и исключения</a></p>
<script>
const period=document.querySelector('#period'),scenario=document.querySelector('#scenario'),hint=document.querySelector('#hint'),original=hint.textContent;
function update(){
 document.querySelectorAll('#maps tbody tr').forEach(row=>row.hidden=!!period.value&&row.dataset.period!==period.value);
 document.querySelectorAll('[data-base]').forEach(cell=>cell.textContent=cell.dataset[scenario.value]);
 hint.textContent=scenario.value==='base'?original:'Художественные пробы в люксах. Изменяется только таблица. Файлы освещения и настройки игры сохраняют прежнюю шкалу.';
}
period.onchange=scenario.onchange=update;update();
</script></html>''')
    (OUT/"index.html").write_text("\n".join(html),encoding="utf8")


if __name__=="__main__":
    run()
