"""Bundle contact sheets as one searchable, local file."""
import base64
import json
from .pipeline import PILOT, WORK, digest, load


def bundle(name):
    folder = WORK/name
    path = folder/"survey"
    data = load(path/"index.json")
    if data["lightingHash"]!=digest((folder/f"{name}.lighting.json").read_bytes()):
        raise ValueError("Lighting changed: "+name)
    data["pages"] = [base64.b64encode((path/f"{i//24+1:02}.png").read_bytes()).decode()
                     for i in range(0,len(data["views"]),24)]
    for i,v in enumerate(data["views"]):
        v.update(index=i,level=int(v["zone"].split("_")[-1]))
        report = load(path/(v["id"]+".json"))
        if report and report["lightingHash"]==data["lightingHash"] and report["view"]["pose"]==v["pose"]:
            v["detail"] = dict(direct=report["direct"],total=report["total"],
                               image=base64.b64encode((path/(v["id"]+".png")).read_bytes()).decode())
    return data


def main():
    data = {k:bundle(k) for k in PILOT}
    page = r"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Обход карт · Relighting</title>
<style>
body{background:#0f161f;color:#e2ebf2;font:15px/1.5 system-ui;max-width:1460px;margin:25px auto;padding:0 2%}
h1{font-size:24px}small,p,summary{color:#b4c8dc}nav{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
select,input,button{background:#1b2a38;border:1px solid #40566a;color:inherit;padding:7px;border-radius:6px;font:inherit}
button,summary{cursor:pointer}button:hover,button:focus{border-color:#6ddacb}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,325px),1fr));gap:12px}
#grid button{text-align:left;overflow:hidden}#grid small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tile{display:block;aspect-ratio:320/90;background-repeat:no-repeat;margin:6px 0;image-rendering:pixelated}
#plan{width:100%;height:230px;background:#172330}circle{cursor:pointer;stroke:#172330;stroke-width:1}
dialog{background:#152330;color:inherit;width:min(90vw,1000px);border:1px solid #435b74;border-radius:10px}
dialog::backdrop{background:#000b}pre{white-space:pre-wrap;overflow-wrap:anywhere}b{color:#83ecd9}
</style>
<h1>Обход карт · геометрия и прямой свет</h1>
<nav><select id="map"></select><select id="level"></select>
<select id="filter"><option value="all">Все виды</option><option value="dark">Темно больше 90%</option>
<option value="emit">Есть кандидаты</option><option value="check">Проверить камеру</option>
<option value="detail">С отражением</option></select>
<input id="search" type="search" placeholder="Номер, ячейка, материал"></nav>
<p id="status"></p>
<details open><summary>Положения камер · вверх +Y · оранжевым отмечены тёмные виды · размер точки зависит от числа видов</summary>
<svg id="plan"></svg></details>
<p>Слева геометрия. <b>Мята</b> — материал или модель из активного списка, <span style="color:#ffbb64">янтарь</span> — кандидат или glow, <span style="color:#8dbafa">синий</span> — другие модели. Цвет относится ко всему ресурсу, состояние экземпляра нужно проверить.
Справа прямой свет и небо при +3 EV. Процент темноты показывает долю видимой геометрии с Y &lt; 0,002. Без старой запечки, отражений, текстур и FX. Нажмите на пару для разбора.</p>
<div id="grid"></div>
<dialog id="detail"><nav><button id="back">←</button><button id="next">→</button><button id="close">Закрыть</button></nav>
<h3 id="title"></h3><div id="big" class="tile"></div><section id="extra"><p id="caption"></p>
<img id="bounce" style="width:100%;image-rendering:pixelated" alt="Слои света"></section><pre id="text"></pre></dialog>
<script>
const data=DATA,$=s=>document.getElementById(s),map=$('map'),level=$('level'),detail=$('detail');
let m,list,at;
function questionable(v){return v.near>.25||v.valid<.45||v.materials.length<2}
function tile(el,v){
 const i=v.index%24;
 el.style.backgroundImage='var(--sheet'+Math.floor(v.index/24)+')';
 el.style.backgroundSize=(984/320*100)+'% '+(896/90*100)+'%';
 el.style.backgroundPosition=100*(i%3)*328/(984-320)+'% '+100*(Math.floor(i/3)*112+18)/(896-90)+'%'
}
function openView(index){
 at=(index+list.length)%list.length;const v=list[at];
 $('title').textContent=map.value+' / '+v.id+' · ячейка '+v.zone+' · '+(at+1)+' из '+list.length;
 tile($('big'),v);
 $('extra').hidden=!v.detail;
 if(v.detail){
 $('caption').textContent='Прямой свет · первое отражение · сумма. Доля тёмных пикселей '+percent(v.detail.direct)+' → '+percent(v.detail.total);
 $('bounce').src='data:image/png;base64,'+v.detail.image
 }
 $('text').textContent=['fxcam '+v.pose.join(' ')+'   ·   waypoint '+v.waypoint,
 'Темно '+percent(v.dark)+'   ·   геометрия '+percent(v.valid)+'   ·   ближе 52 ед. '+percent(v.near),
 questionable(v)?'Проверить обзор камеры':'',
 'Основные материалы и модели',...v.materials,'','Совпадения с каталогом и выгрузкой света',...v.emitters].join('\n');
 if(!detail.open)detail.showModal()
}
function percent(v){return v==null?'—':Math.round(v*100)+'%'}
function draw(){
 const q=$('search').value.trim().toLowerCase(),f=$('filter').value;
 list=m.views.filter(v=>(level.value==='all'||v.level===+level.value)&&
 (f==='all'||f==='dark'&&v.dark>.9||f==='emit'&&v.emitters.length||f==='check'&&questionable(v)||f==='detail'&&v.detail)&&
 [v.id,v.zone,...v.materials,...v.emitters].join(' ').toLowerCase().includes(q));
 $('status').textContent='Видов '+list.length+' / '+m.views.length+' · ячеек '+new Set(list.map(v=>v.zone)).size+' / '+m.cells+' · точек маршрута '+m.waypoints+' · пропущено ячеек '+m.missing.length;
 const grid=$('grid'),plan=$('plan');grid.replaceChildren();plan.replaceChildren();
 const xs=m.views.map(v=>v.pose[0]),ys=m.views.map(v=>-v.pose[1]);
 const x=Math.min(...xs),y=Math.min(...ys),w=Math.max(...xs)-x,h=Math.max(...ys)-y,r=Math.max(w/110,h/42,1);
 plan.setAttribute('viewBox',[x-3*r,y-3*r,w+6*r,h+6*r].join(' '));
 const positions=new Map();
 list.forEach((v,i)=>{
 const el=document.createElement('button'),pic=document.createElement('span'),sub=document.createElement('small');
 el.textContent=v.id+'   ·   '+v.zone+'   ·   темно '+percent(v.dark)+(questionable(v)?'   ⚑':'')+(v.detail?'   + отражение':'');
 pic.className='tile';tile(pic,v);sub.textContent=v.emitters.join(' · ')||v.materials[0]||'—';
 el.append(pic,sub);el.onclick=()=>openView(i);grid.append(el);
 const k=v.pose.slice(0,2).join();if(!positions.has(k))positions.set(k,[]);positions.get(k).push(i)
 });
 for(const group of positions.values()){
 const i=group[0],v=list[i],p=document.createElementNS('http://www.w3.org/2000/svg','circle');
 for(const [k,val] of Object.entries({cx:v.pose[0],cy:-v.pose[1],r:r*Math.sqrt(group.length),fill:v.dark>.9?'#ffb968':'#7debd7'}))p.setAttribute(k,val);
 p.onclick=()=>openView(i);plan.append(p)
 }
}
function change(){
 m=data[map.value];level.replaceChildren(new Option('Все высоты','all'));
 m.pages.forEach((s,i)=>document.documentElement.style.setProperty('--sheet'+i,'url("data:image/png;base64,'+s+'")'));
 for(const z of [...new Set(m.views.map(v=>v.level))].sort((a,b)=>a-b))level.add(new Option('Z '+z*384+' … '+(z+1)*384,z));
 $('search').value='';draw()
}
for(const k in data)map.add(new Option(k,k));
map.onchange=change;level.onchange=$('filter').onchange=$('search').oninput=draw;
$('back').onclick=()=>openView(at-1);$('next').onclick=()=>openView(at+1);$('close').onclick=()=>detail.close();
detail.onkeydown=e=>{if(e.key==='ArrowLeft')openView(at-1);if(e.key==='ArrowRight')openView(at+1)};change()
</script></html>"""
    (WORK/"atlas.html").write_text(page.replace("DATA",json.dumps(data).replace("</","<\\/")),encoding="utf8")


if __name__=="__main__":
    main()
