"""Run with python -m unittest projects.relighting.test_pipeline."""
import struct
import unittest
import numpy as np

from .pipeline import lamp, ltc_candidate, to_ltc, transform, compose, validate
from .capture import masked_bsp
from .fit import bounded
from .survey import choose
from .camera_gi import hemisphere, paths, metrics
from .albedo import gradients, bilinear, linear, resolve
from .appearance import glow_maps, composite, Appearance
from .review import WORK, camera, smooth, native, shade, pack_lights
from tools.rend2.stock_lights.extract import bsp_lumps
from tools.rend2.relight_probe.pick import ray


class Tests(unittest.TestCase):
    def test_tier1_ltc_geometry(self):
        from .tier1 import MAPS, sky, geometry
        for m in MAPS:
            self.assertAlmostEqual(np.linalg.norm(sky(m)["sun"]["direction"]),1)
        p = [3,4,5]
        for d in ([0,0,-1],[1,0,0]):
            g = geometry(dict(type="spot",center=p,direction=d,radius=5))
            self.assertAlmostEqual(np.dot(g["direction"],g["right"]),0)
            self.assertAlmostEqual(np.linalg.norm(g["right"]),1)
        g = geometry(dict(type="point",center=p,radius=8))
        np.testing.assert_allclose((g["start"]+g["end"])/2,p)

    def test_yavin_daylight(self):
        from .yavin import MAPS, daylight, fills
        self.assertEqual(len(set(MAPS)),9)
        self.assertIsNone(daylight("yavin2")["sun"])
        for group in (MAPS[:2],MAPS[3:]):
            sky = daylight(group[0])
            for name in group:
                item = daylight(name)
                self.assertEqual(item["dome"],sky["dome"])
                np.testing.assert_allclose(item["sun"]["direction"],sky["sun"]["direction"])
                self.assertAlmostEqual(np.linalg.norm(item["sun"]["direction"]),1)
        for name in MAPS[3:]:
            self.assertEqual(list(fills(name))[:3],list(fills("academy2")))

    def test_kor2_embedded_pendant(self):
        from types import SimpleNamespace
        from .kor2 import sources, review
        b = SimpleNamespace(world_first=0,world_surface_count=1,
            shader_names=["models/korriban/torch_hang"],surfs=[dict(shader=0,fv=0,nv=2)],
            verts={"xyz":np.array([[-10,-10,-8],[10,10,8]],float)})
        inv = dict(entries={},references=[dict(index=489,entity=dict(
            fxFile="env/small_fire",spawnflags="4",origin="0 0 0"))])
        light, = sources(b,inv)
        self.assertEqual(light["owner"]["surface"],0)
        edit, = (e for e in review(b,[light]) if e["id"]==light["id"])
        for source in (light,edit["set"]):
            self.assertLess(source["geometry"]["end"][2]+source["geometry"]["radius"],44)
        with self.assertRaises(ValueError):
            list(sources(b,dict(entries={},references=[])))

    def test_kor_fire_ownership(self):
        from .kor1 import fires
        def runner(i,x,flags=4):
            return dict(index=i,entity=dict(fxFile="env/small_fire",spawnflags=str(flags),origin=f"{x} 0 0"))
        fixture = dict(owner=dict(model="models/map_objects/korriban/brazier.md3",entity=10),
                       geometry=dict(type="point",center=[0,0,9],radius=7))
        inv = dict(entries={"fixture":dict(light=fixture)},
                   references=[runner(2,0),runner(3,64),runner(4,90,1),runner(5,128,2)])
        pair,free = list(fires(inv))
        self.assertEqual(pair["owner"]["entity"],10)
        self.assertEqual(free["owner"]["fxEntity"],3)
        self.assertNotIn("entity",free["owner"])
        inv["references"].append(runner(6,1))
        with self.assertRaises(ValueError):
            list(fires(inv))

    def test_taspir2_lava_wall(self):
        from types import SimpleNamespace
        from .taspir2 import lava
        wall = np.array([[0,0,0],[0,1024,0],[0,1024,256],[0,0,256]],float)
        bsp = SimpleNamespace(world_first=0,world_surface_count=1,
            shader_names=["textures/taspir/ore_lightemitting_lavapool"],
            surfs=[dict(shader=0,fv=0,nv=4)],verts={"xyz":wall,"n":np.array([[-1.,0,0]])},
            surface_triangles=lambda i: np.array([[0,1,2],[0,2,3]]))
        tiles = list(lava(bsp))
        self.assertEqual(len(tiles),2)
        for l in tiles:
            g = l["geometry"]
            self.assertAlmostEqual(g["center"][0],-3)
            np.testing.assert_allclose(g["direction"],[-1,0,0])
            self.assertAlmostEqual(to_ltc(l)["intensity"],.24)

    def test_taspir_lava_tiles(self):
        from types import SimpleNamespace
        from .taspir1 import fixtures
        pool = np.array([[0,0,0],[1024,0,0],[1024,512,0],[0,512,0]],float)
        bsp = SimpleNamespace(world_first=0,world_surface_count=1,
            shader_names=["textures/taspir/ore_lightemitting_lavapool"],
            surfs=[dict(shader=0,fv=0,nv=4)],verts={"xyz":pool},
            surface_triangles=lambda i: np.array([[0,1,2],[0,2,3]]))
        tiles = list(fixtures(bsp))
        self.assertEqual(len(tiles),2)
        for light,x in zip(tiles,[256,768]):
            ltc = to_ltc(light)
            np.testing.assert_allclose(ltc["center"],[x,256,3])
            self.assertAlmostEqual(ltc["intensity"],.24)
            self.assertEqual(ltc["halfWidth"],256)

    def test_vjun3_entry_camera(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from . import vjun3
        from .pipeline import save, load
        with TemporaryDirectory() as tmp, patch.object(vjun3, "F", Path(tmp)):
            path = Path(tmp)/"survey/index.json"
            save(path, dict(bspHash="a", views=[dict(id=f"{i:03}") for i in range(1,161)]))
            save(Path(tmp)/"inventory.json", dict(meta=dict(bspHash="a")))
            save(Path(tmp)/"coverage.json", {"entry":dict(waypoints=[568])})
            vjun3.ensure_start()
            vjun3.ensure_start()
            views = load(path)["views"]
            self.assertEqual(len(views),161)
            self.assertEqual(views[-1],dict(id="161",pose=[-8218,-494,1276,180,0],
                                           waypoint=568,zone="entry"))
            save(Path(tmp)/"inventory.json", dict(meta=dict(bspHash="b")))
            with self.assertRaises(ValueError):
                vjun3.ensure_start()

    def test_preview_sky_identity(self):
        from .capture import sky_profile
        from .pipeline import digest
        source = dict(map="room",bspHash=digest(b"original"),colorSpace="linearRGB",
                      sky=dict(state="overcast",dome=[.3,.2,.1]))
        profile = sky_profile(source,"room",b"original",b"masked")
        self.assertEqual(profile["loadedBspHash"],digest(b"masked"))
        self.assertTrue(profile["unbakedPreview"])
        for change in [dict(map="other"),dict(bspHash="bad"),dict(colorSpace="sRGB"),dict(sky=dict(state="unknown"))]:
            with self.assertRaises(ValueError):
                sky_profile({**source,**change},"room",b"original",b"masked")

    def test_panel_area(self):
        from .panels import panel_power
        rule = dict(flux=10,areaRef=2000)
        self.assertEqual([panel_power(rule,size) for size in [(8,8),(50,20),(100,20),(256,64)]],
                         [1.2,5,10,18])
        self.assertEqual(panel_power(dict(flux=10,smallFlux=3),(8,8)),3)

    def test_vjun_roles(self):
        from .glow_catalog import RULES, classify, load
        roles = load(RULES.with_name("glow_roles.json"))
        rules = load(RULES)
        for key,role in [("door1_onoff","dynamic"),("tech","accent"),
                         ("grate_light_amber","lamp"),("lightground","lamp")]:
            self.assertEqual(classify("textures/vjun/"+key,rules,roles)[0],role)

    def test_glow_profiles(self):
        from .glow_catalog import RULES, classify, load
        roles = load(RULES.with_name("glow_roles.json"))
        rules = load(RULES)
        self.assertFalse(roles.keys() & rules.keys())
        for key,expected in [("textures/hoth/h_door_onoff","dynamic"),
                             ("textures/imperial/light_prison","lamp"),
                             ("textures/hoth/ion_screen_02","accent"),
                             ("gfx/misc/flare","effect"),("unknown","review")]:
            self.assertEqual(classify(key,rules,roles)[0],expected)

    def test_panel_clearance(self):
        from .panels import height_power
        self.assertEqual([height_power(10,h,[100,4,60]) for h in (10,100,200,400)],
                         [4,10,40,60])

    def test_arch_support(self):
        from .panels import header_fit,inside
        tri = np.array([[[0.,-50,80],[0.,50,80],[0.,-50,100]],
                        [[0.,50,80],[0.,50,100],[0.,-50,100]]])
        p,right,size = header_fit(tri,np.array([1.,0.,0.]))
        self.assertTrue(inside(tri,p))
        self.assertTrue(inside(tri,p+right*size[0]/2))
        self.assertIsNone(header_fit(tri*np.array([1,.01,1]),np.array([1.,0.,0.])))

    def test_panel_frame_and_segments(self):
        from .panels import frame, segments
        r = np.array([.6,.8,0.])
        u = np.array([-.8,.6,0.])
        points = np.array([a*512*r+b*8*u for a,b in ((1,1),(1,-1),(-1,-1),(-1,1))])
        tris = points[[[0,1,2],[2,3,0]]]
        p,axis,size = frame(tris,[0,0,-1])
        self.assertAlmostEqual(abs(axis@r),1)
        np.testing.assert_allclose(size,[1024,16])
        pieces = list(segments(p,axis,size,dict(segment=256)))
        self.assertEqual(len(pieces),4)
        self.assertAlmostEqual(sum(w*h for _,(w,h) in pieces),1024*16)
        tris[0,0,2] = 2
        self.assertIsNone(frame(tris,[0,0,-1]))

    def test_panel_chips(self):
        from .panels import assign,chip_groups
        n = np.array([0.,0.,1.])
        r = np.array([1.,0.,0.])
        tris = np.array([[[0.,0.,0.],[300,0,0],[0,300,0]]])
        faces = [(4,n,tris,(np.zeros(3),r,[300,300]))]
        chips = [dict(center=[x,10,.25],right=r,up=[0,1,0],litArea=36,halfWidth=3,halfHeight=3)
                 for x in (20,42,90,126)]
        from collections import Counter
        stats = Counter()
        group = assign(faces,chips+[dict(chips[0],animated=True),dict(chips[0],up=[0,-1,0]),
                                   dict(chips[0],center=[250,250,.25])],stats)
        self.assertEqual(stats,dict(unmatched=2,uncertain=1))
        clusters = list(chip_groups(group[4],tris,n))
        self.assertEqual([len(c[-1]) for c in clusters],[3,1])
        self.assertEqual(sum(c[3] for c in clusters),144)

    def test_panel_variation(self):
        from .panels import steady_wave, cylinder
        self.assertTrue(steady_wave("rgbGen wave triangle 1 0.025 1 25"))
        for s in ("rgbGen wave sin .5 .5 1 25","animMap 1 off on","rgbGen wave sin 1 0.02 0 1 tcMod scroll 1 1"):
            self.assertFalse(steady_wave(s))
        controls = np.array([[[x,y,z] for x,y in [(1,0),(1,1),(0,1),(-1,1),(-1,0),
                             (-1,-1),(0,-1),(1,-1),(1,0)]] for z in (-1,0,1)],float)*64
        n,(p,r,size) = cylinder(controls,np.array([[0,160,0]]))
        np.testing.assert_allclose(p,[0,64,0])
        self.assertAlmostEqual(n@r,0)
        self.assertIsNone(cylinder(controls,np.array([[0,900,0]])))

    def test_dome_energy_and_visibility(self):
        from .review import Scene, sky_radiance
        scene = Scene.__new__(Scene)
        scene.has_sky = True
        scene.sky_visible = lambda p,d: p[:,0]>0
        p = np.array([[1.,0.,0.],[-1.,0.,0.],[1.,0.,0.]])
        n = np.array([[0.,0.,1.],[0.,0.,1.],[0.,0.,-1.]])
        for state in ("overcast","sunny","unknown"):
            sky = dict(state=state,dome=[.2,.3,.4],sun=None)
            result = scene.skylight(sky,p,n,128)
            np.testing.assert_allclose(result[0],sky["dome"],atol=1e-5)
            np.testing.assert_array_equal(result[1:],0.)
            radiance = sky_radiance(sky,np.eye(3))
            if state=="overcast":
                np.testing.assert_allclose(radiance[2],3*radiance[0])
        sky.update(dome=[0.,0.,0.],sun=dict(direction=[0.,0.,1.],color=[1.,.9,.8]))
        np.testing.assert_allclose(scene.skylight(sky,p,n,4)[0],sky["sun"]["color"])
        scene.has_sky = False
        np.testing.assert_array_equal(scene.skylight(sky,p,n,4),0.)

    def test_rail_export(self):
        from pathlib import Path
        from .pipeline import load
        folder = Path(__file__).with_name("maps")
        doc = load(folder/"t1_rail.lighting.json")
        validate(doc)
        additions = [e["add"] for e in load(folder/"t1_rail.edits.json") if "add" in e]
        self.assertEqual(sorted(additions,key=lambda l:l["id"]),doc["lights"])
        for l in additions:
            self.assertEqual(l["source"],"shader")
            self.assertIn("surface",l["owner"])
            self.assertIsNotNone(to_ltc(l))

    def test_rift_export(self):
        from pathlib import Path
        from .pipeline import load
        from .rift import entrance, cavern, ledges
        doc = load(Path(__file__).with_name("maps")/"t3_rift.lighting.json")
        validate(doc)
        lights = doc["lights"]
        self.assertTrue(all(to_ltc(l) and l["mode"]=="static" for l in lights))
        self.assertTrue(all(l["owner"]["classname"]=="misc_model_static"
                            for l in lights if l["source"]=="model"))
        self.assertEqual({l["id"] for l in lights if l["source"]=="manual"},
                         {l["id"] for l in [*entrance(),*cavern(),*ledges()]})
        self.assertEqual({l["owner"]["shader"] for l in lights if l["source"]=="shader"},
                         {"textures/rift/"+s for s in ("env_crystal","stone_rim","newcolumn")})

    def test_sky_cull(self):
        from .review import Scene
        scene = Scene.__new__(Scene)
        scene.sky_center = np.array([0.,0.,10.])
        scene.sky_radius = 2.
        scene.sky = np.array([False,True])
        def cast(p,d):
            z = (10-p[:,2])/d[2]
            x,y,_ = (p+z[:,None]*d).T
            return np.where((z>0)&(x*x+y*y<=4),(x>=0).astype(int),-1),z
        scene.cast = cast
        rng = np.random.default_rng(30)
        p = rng.uniform([-5,-5,-8],[5,5,14],(2000,3))
        for d in np.array([[.12,.02,1],[0,0,-1],[0,0,2.]]):
            np.testing.assert_array_equal(scene.sky_visible(p,d),cast(p,d)[0]==1)

    def test_glow_stages(self):
        text = """lamp { { map base } { map $lightmap }
            { map glow1 blendFunc GL_ONE GL_ONE glow rgbGen wave sin .7 .3 0 1 }
            { oneshotanimmap 1 off on blendfunc add }
            { map bad tcGen environment blendFunc add }
            { map heat blendFunc add rgbGen wave sawtooth 0 .5 0 30 }
            { map heat blendFunc add glow rgbGen wave sawtooth 0 .5 .5 30 }
        }"""
        maps = glow_maps(text,{"base.jpg","glow1.tga","off.jpg","on.jpg","bad.jpg","heat.jpg"})
        self.assertEqual(maps,{"glow1.tga":.7,"off.jpg":1,"heat.jpg":.5})

    def test_composite(self):
        base = np.ones((1,1,3))
        fx = dict(glow=base*2,gloss=base*4,mirror=base*8,scatter=base*16,tau=np.array([[np.log(2)]]))
        np.testing.assert_allclose(composite(base,fx),23.5)
        np.testing.assert_allclose(composite(base,fx,False,True,False),5)
        np.testing.assert_allclose(composite(base,fx,True,False,False),3)
        np.testing.assert_allclose(composite(base,fx,False,False,False),1)
        np.testing.assert_allclose(base,1)

    def test_vacuum(self):
        fx = Appearance.__new__(Appearance)
        fx.distance = np.inf
        tau,light = fx.volume(np.zeros(3),np.eye(3),np.ones(3),np.random.default_rng(3),4)
        self.assertFalse(tau.any() or light.any())

    def test_shader_diffuse(self):
        defs = {"ice":[{"text":"""ice {
            { map $lightmap }
            { map wrong_glow glow blendFunc add }
            { map shine tcGen environment }
            { clampMap base.tga blendFunc GL_DST_COLOR GL_ZERO tcMod scale 2 .5 }
        }"""}]}
        files = {"ice.jpg","wrong_glow.jpg","shine.jpg","base.jpg"}
        self.assertEqual(resolve("ice",defs,files),("base.jpg",True,(2,.5)))
        np.testing.assert_allclose(linear([0,128,255]),[0,.21586,1],atol=1e-5)

    def test_triangle_uv(self):
        tri = np.array([[[3,4,5],[7,4,8],[4,6,6]]],float)
        uv = np.array([[[.1,.2],[1.1,-1],[0,2]]])
        weights = [.4,.35,.25]
        p = weights@tri[0]
        np.testing.assert_allclose(uv[0,0]+gradients(tri,uv)[0]@(p-tri[0,0]),weights@uv[0])

    def test_wrap_and_clamp(self):
        tex = np.array([[1,0,0],[0,0,1]],float)
        samples = bilinear(tex,np.zeros(4,int),np.tile([2,1],(4,1)),
                           np.array([[-.25,0],[-.25,0],[.5,.5],[1.25,1]]),
                           np.array([False,True,False,False]))
        np.testing.assert_allclose(samples,[[0,0,1],[1,0,0],[.5,0,.5],[1,0,0]])

    def test_color_transfer(self):
        class Room:
            has_sky = True
            def surface(self,o,d,with_hits):
                return o+d,-d,np.ones(len(o),bool),None,None,np.arange(len(o))
            def lighting(self,doc,p,n,*args):
                return {"manual":np.ones_like(p)}
            def sample(self,hit,p):
                return np.tile([.5,.25,0],(len(hit),1))
        room = Room()
        room.materials = room
        colors = np.zeros((2,1,3))
        neutral = paths(room,{"lights":[]},np.zeros((1,3)),np.array([[0.,0.,1.]]),2,2,1,colors)
        np.testing.assert_allclose(colors[:,0],[[.5,.25,0],[.25,.0625,0]])
        np.testing.assert_allclose(neutral,1)

    def test_diffuse_paths(self):
        class ConstantRoom:
            has_sky = True
            def surface(self,o,d):
                return o+d,-d,np.ones(len(o),bool),None,None
            def lighting(self,doc,p,n,*args):
                return {"manual": np.full_like(p,.01)}
        n = np.eye(3)
        d = hemisphere(n,np.full((3,1),.75),np.arange(3)[:,None])
        np.testing.assert_allclose(np.linalg.norm(d,axis=1),1)
        np.testing.assert_allclose((n*d).sum(1),.5)
        a = paths(ConstantRoom(),{"lights":[]},n,n,8,3,17)
        np.testing.assert_allclose(a,.01,atol=1e-8)
        layers = np.concatenate([np.zeros((1,3,3)),a])
        stats = metrics(layers,np.ones(3,bool),.5)
        self.assertEqual([x["dark"] for x in stats],[1,0,0,0])
        self.assertAlmostEqual(stats[-1]["median"],.01*(.5+.25+.125))

    def test_survey_diversity(self):
        used = set()
        choices = [([0,0,0,a,0],s,{i},i) for i,(a,s) in enumerate([(0,3),(315,2.9),(180,2)])]
        self.assertEqual([x[3] for x in choose(choices,used)],[0,2])
        self.assertEqual(used,{0,2})
        self.assertEqual(choose([],used),[])

    def test_survey_new_surfaces(self):
        options = [([0,0,0,0,0],2,{1},1),([0,0,0,90,0],1.9,set(range(30)),2)]
        self.assertEqual(choose(options,{1})[0][3],2)

    def setUp(self):
        self.panel = dict(type="rect",center=[0,0,3],right=[1,0,0],direction=[0,0,-1],size=[8,16])
        self.light = lamp("a","manual",self.panel,[.3,.6,1],2,dict(surface=1))
        meta = dict(version=1,map="test",bspHash="a"*64,space="JA_world",colorSpace="linearRGB",
                    sky=dict(state="absent",dome=[0,0,0],sun=None))
        self.data = dict(meta=meta,entries=dict(a=dict(active=True,light=self.light)))

    def test_quarter_turn_and_mirror(self):
        m = np.array([[0,-3,0],[2,0,0],[0,0,-4]])
        geo = transform(self.panel,m,[1,2,3])
        np.testing.assert_allclose(geo["center"],[1,2,-9])
        np.testing.assert_allclose(geo["right"],[0,1,0])
        np.testing.assert_allclose(geo["direction"],[0,0,1])
        np.testing.assert_allclose(geo["size"],[16,48])

    def test_ltc(self):
        a = to_ltc(self.light)
        self.assertEqual(a["halfWidth"],4)
        self.assertEqual(a["intensity"],8)
        a.update(review=False,confidence=1,animated=False,range=128)
        b = ltc_candidate(a)
        np.testing.assert_allclose(b["geometry"]["direction"],[0,0,-1])
        self.assertAlmostEqual(b["flux"],2)

    def test_ledger(self):
        e = dict(id="a",reason="test",active=False)
        self.assertEqual(compose(self.data,[e])["lights"],[])
        self.assertEqual(compose(self.data,[])["lights"],[self.light])
        with self.assertRaises(ValueError):
            compose(self.data,[dict(e,id="missing")])

    def test_bad_light(self):
        for change in [dict(units="unknown"),dict(flux=-1),dict(mode="runtime"),
                       dict(geometry=dict(self.panel,type="other")),dict(color=[1,np.nan,1])]:
            doc = compose(self.data,[])
            doc["lights"][0].update(change)
            with self.assertRaises(ValueError):
                validate(doc)

    def test_undo_after_add(self):
        first = dict(id="b",reason="add",add=dict(self.light,id="b"))
        second = dict(id="b",reason="adjust",set=dict(flux=20))
        self.assertEqual(compose(self.data,[first,second])["lights"][1]["flux"],20)
        self.assertEqual(compose(self.data,[first])["lights"][1]["flux"],2)

    def test_camera(self):
        _,rays,_ = camera([1,2,3,22,-17],16,9)
        for x,y in [(0,0),(7,4),(15,8)]:
            np.testing.assert_allclose(rays[y*16+x],ray((16,9),(x,y),22,-17,80))

    def test_fit(self):
        A = np.array([[1.,0],[0,1],[1,1]])
        np.testing.assert_allclose(bounded(A,A@[1.3,.7]),[1.3,.7],atol=.003)

    def test_layers(self):
        self.light["channels"]["indirect"] = False
        doc = dict(lights=[self.light])
        self.assertEqual(pack_lights(doc,"indirect").shape,(0,23))
        row, = pack_lights(doc,"direct")
        np.testing.assert_allclose(row[16:19],[4,8,0])

    def test_filter_boundary(self):
        ids = np.array([[0,0,1,1,1,1,1]])
        p = np.zeros((*ids.shape,3))
        p[:,4:,0] = 150
        n = np.zeros_like(p)
        n[:,:,2] = 1
        image = np.array([[[1],[1],[2],[2],[3],[3],[3]]],float)
        np.testing.assert_array_equal(smooth(image,ids>=0,p,n,ids),image)

    @unittest.skipUnless((WORK/"trace.dll").exists(),"Build trace.dll first")
    def test_panel_integral(self):
        lights = pack_lights(dict(lights=[self.light]),"direct")
        r = lights[0,15]
        pts = [[0,0,0],[0,0,4],[0,0,2-r]]
        result = shade(native(),lights,np.empty(0,np.int32),pts,
                       [[0,0,1],[0,0,-1],[0,0,1]],0)
        # Independent midpoint quadrature for two parallel planes 3 units apart.
        x = (np.arange(256)+.5)/256*8-4
        y = 2*x[:,None]
        integral = (9/(9+x*x+y*y)**2).mean()*128/np.pi
        expected = lights[0,12:15]*integral*(1-(3/r)**4)**2
        np.testing.assert_allclose(result[0,2],expected,rtol=.002)
        self.assertFalse(result[1:].any())
        self.assertFalse(result[:,:2].any())

    @unittest.skipUnless((WORK/"trace.dll").exists(),"Build trace.dll first")
    def test_medium_occlusion(self):
        lib = native()
        lamps = pack_lights(dict(lights=[self.light]),"fog")
        def sample(z):
            tri = np.array([[[-20,-20,z],[20,-20,z],[0,20,z]]],np.float32)
            lib.scene(1,tri)
            return shade(lib,lamps,np.array([1],np.int32),[[0,0,0]],[[0,0,0]],-1)
        self.assertGreater(sample(-1).sum(),0)
        self.assertEqual(sample(1).sum(),0)

    def test_masks(self):
        raw = bytearray(b"RBSP"+struct.pack("<I",1)+bytes(18*8))
        for key,size in [(10,80),(14,21),(15,30)]:
            struct.pack_into("<ii",raw,8+key*8,len(raw),size)
            raw.extend([127]*size)
        result = bsp_lumps(masked_bsp(raw,["lightmap","grid","vertex"]))
        self.assertFalse(any(result[14]))
        self.assertEqual(bytes(result[15]),bytes(24)+bytes([127]*6))
        self.assertEqual(bytes(result[10][64:]),bytes([0,0,0,127])*4)
        self.assertTrue(all(bsp_lumps(raw)[14]))
