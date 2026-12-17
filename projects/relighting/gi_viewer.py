"""Pack a camera_gi batch into a local, interactive comparison."""
import base64
import json
import sys
import numpy as np
from .pipeline import WORK, load


def build(folder):
    data = load(folder/"index.json")
    for v in data["views"]:
        with np.load(folder/(v["id"]+".npz")) as frame:
            if (str(frame["lightingHash"])!=data["lightingHash"] or frame["pose"].tolist()!=v["pose"]
                    or int(frame["spp"])!=data["spp"] or int(frame["seed"])!=data["seed"]
                    or frame["layers"].shape!=(data["bounces"]+1,data["width"]*9//16,data["width"],3)):
                raise ValueError("Mixed camera batches")
            v["layers"] = base64.b64encode(frame["layers"].astype("<f4").tobytes()).decode()
            if data.get("materials"):
                for k in ("reflectance","transport"):
                    v[k] = base64.b64encode(frame[k].astype("<f4").tobytes()).decode()
            v["valid"] = base64.b64encode(frame["valid"].astype("u1").tobytes()).decode()
    page = r"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Свет в кадре</title><style>
body{margin:3vh auto;max-width:1320px;padding:0 3vw;background:#0e161f;color:#e1eefa;font:16px/1.5 system-ui}
p,small{color:#abc1d5}h1{font-size:26px;margin-bottom:0}nav{display:flex;gap:20px;align-items:center;flex-wrap:wrap}
select,button{background:#243547;border:1px solid #476179;border-radius:6px;color:inherit;padding:6px 10px;font:inherit}
input{accent-color:#84e5cb;vertical-align:middle}section{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:1em 0}
canvas{width:100%;image-rendering:pixelated;display:block;margin:.5em 0}
b{color:#85ead4}label{white-space:nowrap}#stats{display:flex;gap:12px;flex-wrap:wrap}button{cursor:pointer}
@media(max-width:740px){section{grid-template-columns:1fr}}
</style>
<h1 id="title"></h1><p id="meta"></p>
<nav><select id="camera"></select><select id="mode"></select><label id="slider">Отражение поверхностей <input id="rho" type="range" min="0" max="80" value="36"><b id="percent"></b></label>
<label>Экспозиция <input id="ev" type="range" min="-2" max="8" step=".5" value="3"><b id="gain"></b></label></nav>
<section><div>Прямой свет<canvas id="left"></canvas><b id="a"></b></div>
<div><span id="rightlabel"></span><canvas id="right"></canvas><b id="b"></b></div></section>
<nav id="stats"></nav>
<p>Выберите число отражений для правого кадра. Проценты под изображениями показывают долю видимой геометрии с линейной яркостью освещения ниже 0,002 до экспозиции. Это диагностический порог, он не измеряет видимость в игре.</p>
<p id="description"></p>
<p>Слева прямой свет. Справа добавляется рассеянный свет от поверхностей, в том числе за пределами кадра. Нет глянца, свечения самих текстур, тумана, FX и старой запечки. Тени и геометрия упрощены.</p>
<small id="pose"></small>
<script>
const data=DATA,$=id=>document.getElementById(id),w=data.width,h=w*9/16,N=w*h;
const names=data.map==='hoth3'?{'046':'Обвал','059':'Ледяной тоннель','135':'Пультовая','025':'Служебный коридор'}:{};
$('title').textContent=data.map+' · свет в кадре';
$('meta').textContent=w+' × '+h+' · '+data.spp+' путей на пиксель · подготовка сцены '+data.setup+' с · без запечки';
for(const [i,v] of data.views.entries())$('camera').add(new Option(v.id+'  '+(names[v.id]||''),i));
if(data.materials){
 $('mode').add(new Option('Текстуры и цветные отражения','material'));
 $('mode').add(new Option('Освещение с цветными отражениями','light'));
 $('mode').add(new Option('Текстуры и серые отражения','flat'))
}
$('mode').add(new Option('Нейтральный расчёт','neutral'));
let layers,valid,transport,reflectance,count=data.bounces;
function draw(){
 const mode=$('mode').value,colored=mode==='material'||mode==='light',textured=mode==='material'||mode==='flat';
 const rho=colored?1:+$('rho').value/100,ev=+$('ev').value,scale=2**ev;
 const source=colored?transport:layers;
 $('slider').hidden=colored;
 $('description').textContent=(colored?'На каждом отскоке свет окрашивается базовой текстурой в линейном RGB. ':'На каждом отскоке задаётся единый коэффициент отражения. ')+(textured?'Видимая поверхность тоже окрашена текстурой. Доля ниже порога измеряется до её нанесения.':'Видимая поверхность нейтральна.');
 $('percent').textContent=Math.round(rho*100)+'%';$('gain').textContent=(ev>0?'+':'')+ev+' EV';
 const rgb=new Float64Array(N*3);
 $('stats').replaceChildren();
 for(let k=0;k<=data.bounces;k++){
  let dark=0,n=0;
  for(let j=0;j<N*3;j++)rgb[j]+=source[k*N*3+j]*rho**k;
  for(let i=0;i<N;i++)if(valid[i]){n++;if(.2126*rgb[i*3]+.7152*rgb[i*3+1]+.0722*rgb[i*3+2]<.002)dark++}
  const pct=(100*dark/n).toFixed(2)+'%';
  const bt=document.createElement('button');bt.textContent=(k?'+'+k:'Прямой')+'  ·  '+pct;
  if(count===k)bt.style.borderColor='#85ead4';
  bt.onclick=()=>{count=k;draw()};$('stats').append(bt);
  function paint(id,label){
   const c=$(id);c.width=w;c.height=h;const ctx=c.getContext('2d'),im=ctx.createImageData(w,h);
   for(let i=0;i<N;i++){for(let j=0;j<3;j++){const p=3*i+j,x=scale*rgb[p]*(textured?reflectance[p]:1);im.data[4*i+j]=255*(x/(1+x))**(1/2.2)}im.data[4*i+3]=255}
   ctx.putImageData(im,0,0);$(label).textContent=pct+' ниже порога'
  }
  if(k===0)paint('left','a');if(k===count)paint('right','b')
 }
 $('rightlabel').textContent=count?'Прямой свет и отражения ('+count+')':'Прямой свет'
}
function camera(){
 const v=data.views[$('camera').value],bytes=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
 layers=new Float32Array(bytes(v.layers).buffer);valid=bytes(v.valid);
 if(data.materials){transport=new Float32Array(bytes(v.transport).buffer);reflectance=new Float32Array(bytes(v.reflectance).buffer)}
 $('pose').textContent='fxcam '+v.pose.join(' ')+' · расчёт кадра '+v.seconds+' с';
 draw()
}
$('camera').onchange=camera;$('mode').onchange=$('rho').oninput=$('ev').oninput=draw;camera()
</script></html>"""
    (folder/"compare.html").write_text(page.replace("DATA",json.dumps(data).replace("</","<\\/")),encoding="utf8")


if __name__=="__main__":
    build(WORK/sys.argv[1]/"camera-gi")
