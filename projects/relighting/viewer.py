"""Package the pilot review as self-contained local HTML. No server or external assets."""
import base64
import json

import numpy as np
from .pipeline import WORK, PILOT, load, center, digest


def encode(a):
    return base64.b64encode(a).decode()


def bundle(name):
    folder = WORK/name
    lights = folder/f"{name}.lighting.json"
    doc = load(lights)
    items = [dict(id=l["id"],source=l["source"],xyz=center(l["geometry"]).round(2).tolist(),
                  shape=l["geometry"]["type"],flux=round(l["flux"],5)) for l in doc["lights"]]
    views = []
    for i,pose in enumerate(load(folder/"cameras.json",PILOT[name])):
        with np.load(folder/f"view-{i}.npz") as a:
            if str(a["lightingHash"])!=digest(lights.read_bytes()) or a["camera"].tolist()!=pose:
                raise ValueError("Stale review: "+name)
            h,w = a["ids"].shape
            layers = {key:encode(a[key].astype("<f4").tobytes())
                      for key in ("sky","shader","model","manual","bounce_sky","bounce_shader",
                                  "bounce_model","bounce_manual","xyz","normal")}
            layers["id"] = encode(a["ids"].astype("<i4").tobytes())
            views.append(dict(w=w,h=h,layers=layers,pose=pose,spp=int(a["spp"])))
    comparison = folder/"compare.jpg"
    caption = folder/"caption.txt"
    return dict(lights=items,views=views,sky=doc["sky"]["state"],
                caption=caption.read_text(encoding="utf8") if caption.exists() else "",
                image=encode(comparison.read_bytes()) if comparison.exists() else "")


def main():
    data = {name:bundle(name) for name in PILOT}
    page = r'''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Relighting · обзор</title>
<style>
body{background:#121820;color:#e6eef8;max-width:1180px;margin:2em auto;padding:0 18px;font:16px/1.5 system-ui}
h1{font-size:25px;margin:0 0 12px} header,nav{display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
select,button{background:#253545;color:inherit;font:inherit;border:1px solid #556575;border-radius:6px;padding:5px 10px}
section{display:grid;grid-template-columns:minmax(0,2fr) minmax(275px,1fr);gap:20px}
aside{background:#1e2a35;padding:15px;border-radius:10px} pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#a8ebdd}
canvas,img{width:100%;display:block}canvas{cursor:crosshair;image-rendering:pixelated}input{accent-color:#72d5c1}
small{color:#b7cbd9} #near{font:13px/1.8 monospace}label{white-space:nowrap}
@media(max-width:800px){section{display:block}}
</style><h1>Разбор света · три пилотные карты</h1>
<header><select id="map"></select><select id="view"></select><small id="info"></small></header>
<nav id="layers"><label><input type="checkbox" checked id="direct">Прямой свет</label>
<label><input type="checkbox" checked id="bounce">Отражение</label> · </nav>
<section><div><canvas></canvas><p><label>Экспозиция <input type="range" min="-3" max="9" step=".5" value="3" id="ev"></label>
<button id="grey">Геометрия</button></p>
<small>Выберите точку для разбора света без старой запечки. Отключите прямой свет, чтобы увидеть только первое отражение от серых поверхностей. Переключатели групп управляют обоими вкладами. Модели статичны.</small></div>
<aside><strong>Точка и ближайшие источники</strong><pre id="hit"></pre><div id="near"></div></aside></section>
<h2>Кадры из игры до калибровки</h2><p id="caption"></p><img id="compare" alt="Сравнение игровых кадров">
<p>В диагностическом варианте старые лайтмапы, цвета вершин и сетка обнулены.
В игре загружены прямоугольники и линии. Вклад нового неба и отражённого света пока доступен только в расчётном кадре.</p>
<script>
const data=DATA, $=s=>document.querySelector(s), map=$('#map'),view=$('#view'),c=$('canvas'),ctx=c.getContext('2d');
const labels={sky:'Небо',shader:'Материалы',model:'Модели',manual:'Вручную'};
let v,b,geo=false,point;
for(const k in data)map.add(new Option(k,k));
for(const k in labels)$('#layers').insertAdjacentHTML('beforeend','<label><input type="checkbox" checked id="'+k+'">'+labels[k]+'</label>');
function change(){
 const m=data[map.value];view.length=0;m.views.forEach((a,i)=>view.add(new Option('Камера '+(i+1),i)));
 $('#compare').src='data:image/jpeg;base64,'+m.image;
 $('#caption').textContent=m.caption||{hoth3:'Оригинал · тестовая панель · панель после подгонки',t1_rail:'Оригинал · прямой свет без неба',t3_rift:'Оригинал · базовый список · включён один кристалл'}[map.value];
 camera()
}
function camera(){
 const m=data[map.value];v=m.views[view.value];b={};c.width=v.w;c.height=v.h;
 for(const [k,s] of Object.entries(v.layers)){
  const bytes=Uint8Array.from(atob(s),x=>x.charCodeAt(0));b[k]=k==='id'?new Int32Array(bytes.buffer):new Float32Array(bytes.buffer)
 }
 $('#info').textContent=m.lights.length+' источников · '+m.sky+' · '+v.spp+' лучей на отражение · fxcam '+v.pose.join(' ');
 pick(v.w>>1,v.h>>1)
}
function draw(){
 const img=ctx.createImageData(v.w,v.h), gain=2**Number($('#ev').value);
 const active=[];
 for(const k in labels)if($('#'+k).checked){
  if($('#direct').checked)active.push(k);
  if($('#bounce').checked)active.push('bounce_'+k)
 }
 for(let i=0;i<b.id.length;i++){
  for(let j=0;j<3;j++){
   const p=3*i+j;let f=0;
   for(const k of active)f+=b[k][p]*gain;
   img.data[4*i+j]=geo?(b.id[i]===-1?0:100+90*b.normal[p]):255*(f/(1+f))**(1/2.2)
  }img.data[4*i+3]=255
 }
 ctx.putImageData(img,0,0);ctx.strokeStyle='#ffb142';ctx.strokeRect(point[0]-2.5,point[1]-2.5,6,6)
}
function pick(x,y){
 point=[x,y];draw();const i=y*v.w+x,id=b.id[i],vec=k=>Array.from(b[k].slice(3*i,3*i+3)),p=vec('xyz');
 $('#near').textContent='';
 if(id===-1){$('#hit').textContent='Нет пересечения';return}
 $('#hit').textContent=(id<0?'Entity '+(-id-2):'BSP surface '+id)+'\nXYZ  '+p.map(z=>z.toFixed(1)).join(' ')+'\nN    '+vec('normal').map(z=>z.toFixed(2)).join(' ');
 const Y=k=>vec(k).reduce((s,z,i)=>s+z*[.2126,.7152,.0722][i],0).toPrecision(3);
 $('#hit').textContent+='\n\nВклад Y до фильтров и экспозиции\n           прямой / отражённый';
 for(const k in labels)$('#hit').textContent+='\n'+labels[k].padEnd(11)+Y(k)+' / '+Y('bounce_'+k);
 const close=data[map.value].lights.map(l=>[Math.hypot(...p.map((z,j)=>z-l.xyz[j])),l]).sort((a,b)=>a[0]-b[0]);
 for(const [d,l] of close.slice(0,5)){
 const a=document.createElement('div');a.textContent=l.id+' · '+Math.round(d)+' wu · '+l.shape+' × '+l.flux;$('#near').appendChild(a)
 }
}
c.onclick=e=>pick(Math.floor(e.offsetX*v.w/c.clientWidth),Math.floor(e.offsetY*v.h/c.clientHeight));
map.onchange=change;view.onchange=camera;$('#ev').oninput=draw;$('#layers').onchange=draw;
$('#grey').onclick=()=>{geo=!geo;draw()};change()
</script></html>'''
    (WORK/"review.html").write_text(page.replace("DATA",json.dumps(data)),encoding="utf8")


if __name__=="__main__":
    main()
