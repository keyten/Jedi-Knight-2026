"""Self-contained interactive layer inspector for an art_review batch."""
import base64
import io
import json
import sys
import numpy as np
from PIL import Image
from .pipeline import WORK, load
from .appearance import composite
from .art_review import tone


def bundle(folder):
    data = load(folder/"index.json")
    sky = data.get("component")=="sky"
    shader = load(folder/"shader.json") if not sky else None
    if shader and any(data[k]!=shader[k] for k in ("lightingHash","width","spp","bounces")):
        raise ValueError("Stale shader contribution")
    reference = {"route":"reference","reviewed":"reference","art3":"previous" if data["map"]=="t3_rift" else "matched"}
    prior = folder.parent/reference.get(folder.name,"matched")
    old = load(prior/"index.json") if folder.name in reference and (prior/"index.json").exists() else None
    if old and old["map"]!=data["map"]:
        raise ValueError("Wrong comparison map")
    if old and old.get("skySamples",10)!=data.get("skySamples",10):
        raise ValueError("Mismatched sky sampling")
    comparison = {v["id"]:v for v in old["views"]} if old and old["width"]==data["width"] and old["spp"]==data["spp"] and old["bounces"]==data["bounces"] else {}
    for v in data["views"]:
        if v["id"] in comparison and comparison[v["id"]]["pose"]==v["pose"]:
            with np.load(prior/(v["id"]+".npz")) as z:
                v["prior"] = base64.b64encode(composite(z["base"],z).astype("<f2").tobytes()).decode()
                v["was"] = comparison[v["id"]]["illumination"][-1]["dark"]
        with np.load(folder/(v["id"]+".npz")) as z:
            if shader or sky:
                with np.load(folder/(v["id"]+("-sky.npz" if sky else "-shader.npz"))) as layer:
                    keys = ("base","gloss","scatter")
                    for key in keys:
                        if not np.all((layer[key]>=0)&(layer[key]<=z[key]*1.0001+1e-6)):
                            raise ValueError((key,v["id"]))
                    contribution = np.column_stack([layer[k].reshape(-1,3) for k in keys])
                    v["shader"] = base64.b64encode(contribution.astype("<f2").tobytes()).decode()
            a = np.column_stack([z[k].reshape(-1,3) for k in ("base","glow","gloss","mirror","scatter")]
                                +[z["tau"].ravel(),z["spill"].reshape(-1,3)])
            assert np.isfinite(a).all() and a.min()>=0 and a.max()<65504
            v["pixels"] = base64.b64encode(a.astype("<f2").tobytes()).decode()
            image = Image.fromarray(tone(composite(z["base"],z)))
            buf = io.BytesIO()
            image.save(buf,"PNG")
            v["thumbnail"] = base64.b64encode(buf.getvalue()).decode()
    return data


def build(folder):
    data = bundle(folder)
    page = r"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>MAPNAME · проверка света</title>
<style>
body{background:#101720;color:#edf4f8;max-width:1240px;margin:2em auto;padding:0 2%;font:16px/1.5 system-ui}
small,p{color:#b5c8d9}b{color:#83e9cc}nav{display:flex;flex-wrap:wrap;gap:14px;align-items:center}
select,button{background:#213141;color:inherit;font:inherit;padding:6px 10px;border-radius:6px;border:1px solid #486074;cursor:pointer}
button:hover,button:focus{border-color:#83e9cc}input{accent-color:#83e9cc;vertical-align:middle}
section{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:14px 0}
canvas,img{width:100%;display:block;image-rendering:pixelated;margin:6px 0}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(183px,1fr));gap:10px;margin-top:12px}
#grid button{padding:6px;font-size:14px;text-align:left}h1{font-size:25px;margin:0}h2{font-size:21px}
@media(max-width:730px){section{grid-template-columns:1fr}}
</style>
<h1 id="title"></h1><p id="meta"></p>
<nav><select id="camera"></select><button id="prev">←</button><button id="next">→</button>
<label><input id="em" type="checkbox" checked>Свечение</label>
<label><input id="spec" type="checkbox" checked>Глянец</label>
<label><input id="fog" type="checkbox" checked>Объёмный свет</label>
<label SPILLUI><input id="spill" type="checkbox" checked>Отсвет пультов</label></nav>
<div id="tuning" hidden><label>Свет от материалов <input type="range" id="power" min="0" max="3" step=".1" value="1"><b id="mult"></b></label>
<button id="resetPower">Вернуть ×1</button>
<small>Меняет только правый кадр. Мощность полос и кристаллов в геометрии карты с учётом переотражений. Замеры ниже даны при ×1.</small></div>
<section><div><span id="caption">Рассеянный свет с переотражениями</span><canvas id="base"></canvas></div>
<div><b>Выбранные слои</b><canvas id="result"></canvas></div></section>
<nav><label>Экспозиция <input type="range" id="ev" min="-2" max="8" step=".5" value="3"><b id="gain"></b></label>
<select id="meter"><option value="fixed">Фиксированная</option><option value="split">Ручная / авто</option><option value="shared">Авто для обоих</option></select>
<label>Предел авто <input type="range" id="limit" min="3" max="10" step=".5" value="6"><b id="ceiling"></b></label>
<label>Плотность <input type="range" id="density" min="0" max="2" step=".1" value="1"><b id="factor"></b></label>
<select id="solo"><option value="all">Итог</option><option value="em">Только свечение</option>
<option value="spec">Только отражения</option><option value="fog">Только рассеяние в воздухе</option>
<option SPILLUI value="spill">Пульты медблока ×100</option></select></nav>
<p id="reading"></p><p id="info"></p>
<button id="compare" hidden>Сравнить с прежним списком</button>
<p>Свечение меняет вид поверхности и её отражение. Лампы из списка остаются включены. MAPNOTES Глянец рассчитан по отражённым лучам, объёмный свет учитывает затухание и однократное рассеяние. Изменение плотности приближённое. Без запечки и динамических FX.</p>
<h2>Все камеры</h2>
<nav><select id="order"><option value="id">По номеру</option><option value="dark">По доле тёмных пикселей</option>
<option value="bright">По яркости светлых участков</option><option value="emissive">По площади свечения</option>
<option value="scatter">По рассеянию в воздухе</option><option value="gloss">По глянцу</option></select>
<small>Миниатюры со всеми слоями при +3 EV. Проценты показывают долю геометрии с освещённостью ниже 0,002 до текстур и эффектов.</small></nav>
<div id="grid"></div><script>
const data=DATA,rows=data.views,$=id=>document.getElementById(id),cam=$('camera'),w=data.width,h=w*9/16;
$('title').textContent=data.map+' · проверка света';
$('meta').textContent=rows.length+' камер · '+w+' × '+h+' · '+data.spp+' путей на пиксель · отражений '+data.bounces;
const dark=v=>v.illumination[data.bounces].dark,percent=x=>(100*x).toFixed(1)+'%';
for(const [i,v] of rows.entries())cam.add(new Option('Камера '+v.id,i));
let pixels,prior,shader,compare=['t3_rift','hoth2','vjun1','vjun2','vjun3','taspir1','taspir2','kor1','kor2'].includes(data.map)||/^(academy|yavin|t1_|t2_|t3_)/.test(data.map);
const half=Float32Array.from({length:31744},(_,x)=>x<1024?x*2**-24:(1+(x%1024)/1024)*2**((x>>10)-15));
function exposure(rgb,limit){
 let sum=0;
 for(let i=0;i<rgb.length;i+=3){
  const y=.2126*rgb[i]+.7152*rgb[i+1]+.0722*rgb[i+2];
  sum+=Math.log2(Math.max(1e-6,y))
 }
 // Physical camera reference K=12.5, calibration=1.2. Preview has relative units.
 const target=Math.log2(.125/1.2)-sum/(rgb.length/3);
 return {target,ev:Math.max(-3,Math.min(limit,target))}
}
function draw(){
 const s=$('solo').value,all=s==='all',mode=$('meter').value,split=mode==='split',shared=mode==='shared';
 const limit=+$('limit').value,manual=+$('ev').value;
 $('ceiling').textContent=limit+' EV';
 $('limit').disabled=!split&&!shared;$('ev').disabled=shared;
 $('compare').disabled=split;
 $('gain').textContent=$('ev').value+' EV';
 const density=+$('density').value;
 const power=+$('power').value;
 $('mult').textContent=power.toFixed(1)+'×';
 $('factor').textContent=density.toFixed(1)+'×';
 $('caption').textContent=compare?'Прежний список со всеми слоями':shader?'Те же слои при мощности ×1':'Рассеянный свет с переотражениями';
 $('compare').textContent=compare?'Вернуть базовый кадр':'Сравнить с прежним списком';
 if(split)$('caption').textContent='Те же слои при ручной экспозиции';
 let right,reading;
 for(const name of ['result','base']){
 const c=$(name);c.width=w;c.height=h;
 const ctx=c.getContext('2d'),img=ctx.createImageData(w,h);
 const rgb=split&&name==='base'?right:new Float32Array(w*h*3);
 if(rgb!==right)for(let i=0;i<w*h;i++){
 const p=i*19,tau=pixels[p+15],tr=Math.exp(-tau*density);
 const scatterScale=tau>0?(1-tr)/(1-Math.exp(-tau)):0;
 for(let j=0;j<3;j++){
 const k=p+j;
 let f=compare&&name==='base'?prior[3*i+j]:pixels[k];
 if(name==='result'||(shader&&!compare)){
 const delta=offset=>shader&&name==='result'?(power-1)*shader[i*9+j+offset]:0;
 f=Math.max(0,f+delta(0));
 const glow=pixels[k+3],spec=Math.max(0,pixels[k+6]+delta(3))+($('em').checked?pixels[k+9]:0),fog=Math.max(0,pixels[k+12]+delta(6))*scatterScale,spill=pixels[k+16];
 if(!all)f=s==='em'?glow:s==='spec'?spec:s==='spill'?100*spill:fog;
 else{
 if($('em').checked)f+=glow;
 if($('spill').checked)f+=spill;
 if($('spec').checked)f+=spec;
 if($('fog').checked)f=f*tr+fog
 }}
 rgb[3*i+j]=f
 }}
 if(name==='result'){
  right=rgb;reading=exposure(rgb,limit);
  $('reading').textContent=split||shared?'Замер справа '+reading.target.toFixed(2)+' EV · применено '+reading.ev.toFixed(2)+' EV'+(reading.ev!==reading.target?' · достигнут предел':'')+' · статическая оценка по линейной яркости, без адаптации во времени. Проценты освещённости не меняются.':''
 }
 const gain=2**(shared||split&&name==='result'?reading.ev:manual);
 for(let i=0;i<w*h;i++){
  for(let j=0;j<3;j++){
   const x=gain*rgb[3*i+j];img.data[4*i+j]=255*(x/(1+x))**(1/2.2)
  }img.data[4*i+3]=255
 }ctx.putImageData(img,0,0)
 }}
function show(i){
 i=(i+rows.length)%rows.length;cam.value=i;
 const v=rows[i],bytes=Uint8Array.from(atob(v.pixels),c=>c.charCodeAt(0));
 pixels=Float32Array.from(new Uint16Array(bytes.buffer),x=>half[x]);
 $('tuning').hidden=!v.shader;
 shader=v.shader?Float32Array.from(new Uint16Array(Uint8Array.from(atob(v.shader),c=>c.charCodeAt(0)).buffer),x=>half[x]):null;
 compare=compare&&!!v.prior;$('compare').hidden=!v.prior;
 if(v.prior)prior=Float32Array.from(new Uint16Array(Uint8Array.from(atob(v.prior),c=>c.charCodeAt(0)).buffer),x=>half[x]);
 $('info').textContent='fxcam '+v.pose.join(' ')+' · ниже порога при прямом свете '+percent(v.illumination[0].dark)+' · с отражениями '+percent(dark(v))+(v.prior?' · раньше с отражениями '+percent(v.was):'');
 if(data.component==='sky')$('info').textContent+=' · без купола '+percent(v.darkWithoutDome)+' · доля купола в рассеянном свете '+percent(v.domeShare);
 draw()
}
function grid(){
 const key=$('order').value,score=v=>key==='dark'?dark(v):key==='bright'?v.p95:v[key];
 const order=[...rows.keys()];if(key!=='id')order.sort((i,j)=>score(rows[j])-score(rows[i]));
 $('grid').replaceChildren();
 for(const i of order){
 const v=rows[i],bt=document.createElement('button'),img=document.createElement('img');
 bt.textContent=v.id+'  ·  '+percent(dark(v));img.src='data:image/png;base64,'+v.thumbnail;
 bt.append(img);bt.onclick=()=>{show(i);window.scrollTo(0,0)};$('grid').append(bt)
 }}
$('compare').onclick=()=>{compare=!compare;if(compare){$('solo').value='all';$('density').value=1;for(const id of ['em','spec','fog','spill'])$(id).checked=true}draw()};
cam.onchange=()=>show(+cam.value);$('prev').onclick=()=>show(+cam.value-1);$('next').onclick=()=>show(+cam.value+1);
$('resetPower').onclick=()=>{$('power').value=1;draw()};
for(const name of ['ev','em','spec','fog','solo','spill','density','power','meter','limit'])$(name).oninput=draw;
$('order').onchange=grid;
if(data.component==='sky')$('power').value=0;
show(data.component==='sky'?0:Math.max(0,rows.findIndex(v=>v.id===({t3_rift:'119',t1_rail:'009',hoth2:'071',vjun1:'083',vjun2:'009',vjun3:'012',taspir1:'014',taspir2:'031',kor1:'007',kor2:'086'}[data.map]||'028'))));grid()
</script></html>"""
    hoth = data["map"]=="hoth3"
    notes = ""
    if data.get("component")=="sky":
        page = page.replace("Свет от материалов","Свет от неба").replace(
            "Мощность полос и кристаллов в геометрии карты с учётом переотражений.",
            "Слева купол ×1, справа изначально выключен. Фон, солнце и локальные лампы остаются.")
        notes = "Доля купола измеряется по сумме RGB на поверхностях после двух отражений без глянца и видимого фона. Для сравнения оставьте фиксированную экспозицию."
    elif hoth:
        notes = "Дополнительный отсвет от девяти пультов медблока можно проверить в видах 092–094. Он не входит в основной список."
    elif data["map"].startswith(("academy","yavin")) or (data["map"].startswith(("t1_","t2_","t3_")) and data["map"] not in ("t1_rail","t3_rift")):
        checks = load(folder.parent/"checks.json")
        notes = "В обоих вариантах одинаковое небо. Игровые камеры " + ", ".join(f"{i:03}" for i in checks) + "."
        page = page.replace("Прежний список со всеми слоями","Свет из каталога и небо")
        page = page.replace("||'028'",f"||'{checks[0]:03}'")
    elif data["map"]=="kor2":
        notes = "Старт 124, мост 039, спуск 057–064, галерея 099, финальный зал 086 и 104, медблок 081, корабль 189. Анимация огня видна в игре."
        page = page.replace("Прежний список со всеми слоями","Модели, одинаковый огонь и лава")
    elif data["map"]=="kor1":
        notes = "Подвесные чаши 007, лава 030, нижний проход 073–076, вход 134. Видимое пламя есть только на игровых снимках. В трассировке учтён его постоянный свет."
        page = page.replace("Прежний список со всеми слоями","Одинаковый свет всех огней и лава")
    elif data["map"]=="taspir2":
        notes = "Зал с баками 001, струи лавы 031, трубы 039, переход 067, старт 105. Анимация струй видна только в игре. Здесь учтён постоянный отсвет."
        page = page.replace("Прежний список со всеми слоями","Модели, знакомые панели и горизонтальная лава")
    elif data["map"]=="taspir1":
        notes = "Старт 009, поток лавы 014, мостки 055, генератор 166, галерея 212 и верхний бассейн 245. Одинаковое пасмурное небо. Разряды и игровой замер проверяйте по кадрам SP."
        page = page.replace("Прежний список со всеми слоями","Модели и купол до разбора Taspir")
    elif data["map"]=="vjun3":
        notes = "Старт у трубы 161, верхняя площадка 012, окна галереи 019 и 136. Игровой экспозамер и купол дополнительно проверены в SP. В этом просмотре замер статический."
        page = page.replace("Прежний список со всеми слоями","Библиотека после Vjun 2")
    elif data["map"]=="vjun2":
        notes = "Проверьте шахту 009, красные лампы 014, верхнее кольцо 044, пресс 055 и окно 069. Офлайн-замер экспозиции статический. Игровая адаптация проверена отдельно в SP."
        page = page.replace("Прежний список со всеми слоями","Библиотека после Vjun 1")
    elif data["map"]=="vjun1":
        notes = "В обоих вариантах одно пасмурное небо. Проверьте проход 083, решётки 103 и 108, пульты 169 и каньон 193. Для узких разрывов между скалами точнее замеры на полу с 256 направлениями неба."
        page = page.replace("Прежний список со всеми слоями","Модели и синие маркеры до разбора Vjun")
    elif data["map"]=="hoth2":
        notes = "Пещеры 049, 071 и 105, склад 231, пульт 239 и нижний ярус 269. В обоих вариантах одно пасмурное небо."
        page = page.replace("Прежний список со всеми слоями","Автоматический список до разбора голубых рамок")
    elif data["map"]=="t1_rail":
        notes = "Сравните вагон 009, крышу 017 и грузовой отсек 032. Для замера вместо фона города подставлен цвет купола неба."
    elif data["map"]=="t3_rift":
        notes = "Вход в кадре 133, лестница в 119, нижние уступы в 069 и 073, разлом в 026."
        if any("prior" in v for v in data["views"]):
            notes += " При сравнении слева всегда показаны все эффекты при исходной плотности."
    page = page.replace("MAPNAME",data["map"]).replace("MAPNOTES",notes).replace("SPILLUI","" if hoth else "hidden disabled")
    (folder/"review.html").write_text(page.replace("DATA",json.dumps(data).replace("</","<\\/")),encoding="utf8")


if __name__=="__main__":
    build(WORK/sys.argv[1]/(sys.argv[2] if len(sys.argv)>2 else "art3"))
