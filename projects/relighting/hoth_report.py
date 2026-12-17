"""Self-contained hoth3 comparison of matched SP captures and neutral atlas pairs."""
import base64
import io
import json
from PIL import Image
from .pipeline import load, save, digest
from .hoth3 import BASE, F
from .hoth_capture import VIEWS


def encode(im,fmt="JPEG"):
    buf = io.BytesIO()
    im.convert("RGB").save(buf,fmt,quality=95)
    return "data:image/"+fmt.lower()+";base64,"+base64.b64encode(buf.getvalue()).decode()


def main():
    old,new = [load(p/"survey/index.json") for p in (BASE,F)]
    key = digest((F/"hoth3.lighting.json").read_bytes())
    assert new["lightingHash"]==key and old["lightingHash"]==digest((BASE/"hoth3.lighting.json").read_bytes())
    assert len(old["views"])==len(new["views"])==136
    folder = F/"art/hoth3"
    assert digest((folder/"hoth3.lighting.json").read_bytes())==key
    records = []
    for i,(a,b) in enumerate(zip(old["views"],new["views"])):
        assert a["pose"]==b["pose"] and a["id"]==b["id"]
        r = dict(id=b["id"],before=a["dark"],after=b["dark"],pose=b["pose"])
        records.append(r)
    print("dark",*[sum(x[k]>.9 for x in records) for k in ("before","after")])
    print("worst",[(v["id"],v["after"]) for v in sorted(records,key=lambda r:-r["after"])[:8]])
    save(F/"art/change.json",dict(lightingHash=key,views=records))
    for i,r in enumerate(records):
        x,y = i%3*328+160,i%24//3*112+18
        pair = Image.new("RGB",(320,90))
        for j,p in enumerate([BASE,F]):
            with Image.open(p/"survey"/f"{i//24+1:02}.png") as page:
                pair.paste(page.crop((x,y,x+160,y+90)),(160*j,0))
        r["preview"] = encode(pair,"PNG")
        if i+1 in VIEWS:
            r["game"] = []
            for label in ("initial","art2"):
                path = folder/f"{label}-{VIEWS.index(i+1)}.tga"
                meta = load(path.with_suffix(".json"))
                assert meta["camera"]==r["pose"] and set(meta["remove"])=={"grid","vertex","lightmap"}
                with Image.open(path) as frame:
                    r["game"].append(encode(frame))
    page = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Hoth 3 · освещение</title><style>
body{background:#101820;color:#e7f4ff;max-width:1300px;margin:2em auto;padding:0 2%;font:16px/1.55 system-ui}
h1,h2{margin-bottom:0}p,small{color:#b6cbd8}img{display:block;width:100%}
nav{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
button,select{font:inherit;color:inherit;background:#253a4a;border:1px solid #607688;border-radius:6px;padding:5px 11px;cursor:pointer}
#pictures{display:grid;grid-template-columns:1fr 1fr;gap:8px}#pictures.one{grid-template-columns:1fr}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(300px,100%),1fr));gap:8px}
#grid img{image-rendering:pixelated}#grid button{text-align:left;font-size:14px;padding:6px}
b{color:#87edda}#grid button:hover{border-color:#87edda}
</style>
<h1>Hoth 3 · первый художественный проход</h1>
<p>18 игровых ракурсов. В обеих сериях отключены старые лайтмапы, цвета вершин и сетка освещения. Включены FX и прямой свет панелей и трубок. Из 428 источников игра загрузила 414. Новая запечка ещё не выполнена.</p>
<nav><select id="view"></select><button id="prev">←</button><button id="next">→</button>
<button id="both">Рядом</button><button id="old">До</button><button id="now">После</button></nav>
<div id="pictures"><div id="l">До · исходный черновик<img id="a"></div><div id="r"><b>После · второй вариант</b><img id="b"></div></div>
<p id="pose"></p>
<h2>136 расчётных ракурсов</h2>
<p>Слева до правок, справа после. Проценты показывают долю видимой геометрии с прямым светом ниже Y = 0,002 на нейтральной поверхности. Без отражений, материалов и тумана. Номера совпадают с атласом. Нажмите на карточку с пометкой «игра» для перехода к игровым кадрам.</p>
<button id="sort">Сначала самые тёмные</button><p id="count"></p><div id="grid"></div>
<script>
const rows=DATA,$=k=>document.getElementById(k),games=rows.filter(v=>v.game),v=$('view');
const names={7:'Грузовой ангар',13:'Дальний ряд',15:'Снежная шахта',17:'Вход в ангар',25:'Служебный коридор',33:'Обвал',45:'Периметр',59:'Тоннель',69:'Мостик',75:'Ледяная галерея',83:'Распределительный зал',89:'Медблок',93:'Капсулы',99:'Потолочная решётка',109:'Склад',117:'Опоры',125:'Поворот',135:'Пультовая'};
for(const g of games)v.add(new Option(g.id+' · '+names[+g.id],g.id));
function show(i){const g=games[(i+games.length)%games.length];v.value=g.id;$('a').src=g.game[0];$('b').src=g.game[1];$('pose').textContent='fxcam '+g.pose.join(' ')}
function mode(n){$('l').hidden=n===2;$('r').hidden=n===1;$('pictures').className=n?'one':''}
v.onchange=()=>show(v.selectedIndex);$('next').onclick=()=>show(v.selectedIndex+1);$('prev').onclick=()=>show(v.selectedIndex-1);
$('both').onclick=()=>mode(0);$('old').onclick=()=>mode(1);$('now').onclick=()=>mode(2);
let sorted=false;
function grid(){
 $('grid').replaceChildren();
 for(const item of sorted?[...rows].sort((a,b)=>b.after-a.after):rows){
 const box=document.createElement(item.game?'button':'div'),pic=document.createElement('img');
 box.textContent=item.id+'  ·  '+Math.round(item.before*100)+'% → '+Math.round(item.after*100)+'%'+(item.game?'  ·  игра':'');
 pic.src=item.preview;box.append(pic);$('grid').append(box);
 if(item.game)box.onclick=()=>{show(games.indexOf(item));mode(0);window.scrollTo(0,0)}
 }}
$('sort').onclick=()=>{sorted=!sorted;$('sort').textContent=sorted?'По номеру':'Сначала самые тёмные';grid()};
$('count').textContent='Кадров с долей выше 90%  ·  '+rows.filter(r=>r.before>.9).length+' → '+rows.filter(r=>r.after>.9).length;
show(games.findIndex(g=>g.id==='025'));grid()
</script></html>"""
    (F/"art/hoth3.html").write_text(page.replace("DATA",json.dumps(records)),encoding="utf8")


if __name__=="__main__":
    main()
