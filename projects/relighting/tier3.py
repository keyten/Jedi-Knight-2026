"""Tier 3 static lighting, excluding the completed Rift pilot."""
import sys
import numpy as np
from . import route_checks, tier_review
from .pipeline import WORK,load,unit,lamp

MAPS=["t3_bounty","t3_byss","t3_hevil","t3_stamp"]
CHECK={"t3_bounty":[1,31,62,93,13,45,155,213,232],"t3_byss":[1,14,27,40,53,66,79],
       "t3_hevil":[1,16,30,45,56,60,75,81,94],"t3_stamp":[1,23,45,67,89,111,133,155]}
CHECK["t3_stamp"] += [4,7,11,13,19,59,73,80,117]
CHECK["t3_byss"] += [19,25,32,61]
EXTRA={"t3_byss":[[580,1316,65,270,12]],"t3_bounty":[[512,1432,1148,270,55]]}
PALE=[.71,.86,1]
BLUE=[.27,.55,1]
GOLD=[1,.71,.35]
WHITE=[1,.92,.77]
LIME=[1,.92,.48]
MODEL={"light_floor":7,"light_base":17,"light_ledge":13,"light":21,"block_light_ceiling":32,
       "landing_light_b":4,"wall_mech2":12,"s_light_b":310}
PANELS={
 "t3_bounty":{"grate_light":(17,WHITE),"light_white":(20,PALE),"light_blue":(16,BLUE),
              "new_wall1_light":(13,[.55,.61,1]),"rocky_light":(24,WHITE)},
 "t3_byss":{"brace_light":(17,PALE),"light_white":(28,PALE),"biglight":(38,BLUE),
            "biglight_2":(32,BLUE),"byss_light":(33,PALE),"byss_light2":(24,BLUE),
            "stairs_front":(3,BLUE),"lights":(23,BLUE),"byss_basic1_piller_light":(10,PALE),
            "lightpanel":(25,WHITE),"flatwhite":(9,WHITE)},
 "t3_hevil":{"light2":(18,LIME),"light3":(5,GOLD),"light4":(14,WHITE),"lamp2_bulb":(18,LIME),
             "crawl_frame_lights":(13,PALE),"ring_e":(9,[.46,.37,1])},
 "t3_stamp":{"light_hanger":(33,PALE),"tracklight":(21,GOLD),"trimlight":(12,[.53,.55,1]),
             "wallliner":(12,BLUE)},
}


def sky(m):
    if m=="t3_stamp":
        return dict(state="absent",dome=[0,0,0],sun=None,provisional=False)
    if m=="t3_byss":
        return dict(state="overcast",dome=[.10,.14,.21],sun=None,provisional=True)
    dome,axis,rgb=([.17,.20,.34],[.329,-.809,.487],[.26,.34,.63]) if m=="t3_bounty" else (
        [.29,.32,.37],[.321394,-.55667,.766044],[1.08,.99,.79])
    return dict(state="sunny",dome=dome,provisional=True,
                sun=dict(direction=unit(np.array(axis,float)),color=rgb,diameter=.53))


def fills(m):
    if m=="t3_hevil":
        yield "bridge",[512,1312,700],[0,0,-1],[112,206],16,[.58,.62,1]
    if m=="t3_bounty":
        yield "arch",[-3808,1264,284],[0,0,-1],[404,166],32,WHITE
        yield "west-grille",[-9192,-808,165],[0,0,-1],[358,42],14,WHITE
        yield "bend",[-5344,1112,140],[0,0,-1],[100,64],6,GOLD
    if m=="t3_byss":
        yield "bay",[480,1080,384],[0,0,-1],[260,185],80,PALE
    if m=="t3_stamp":
        yield "desk",[-7968,0,276],[0,0,-1],[164,380],39,PALE
        yield "entry",[-7628,0,624],[0,0,-1],[320,510],110,WHITE
        yield "transfer",[-7628,-1460,456],[0,0,-1],[300,680],95,PALE
        yield "rail",[-7628,-2770,680],[0,0,-1],[264,920],138,PALE
        yield "console",[-7472,-3970,492],[0,0,-1],[380,260],84,WHITE
        yield "steps",[-7872,-3828,304],[0,0,-1],[160,120],18,GOLD
        yield "upper",[-8180,-3152,656],[0,0,-1],[280,650],80,PALE
        yield "lower",[-8304,-3160,536],[0,0,-1],[202,620],39,WHITE
        for x in (-3584,-4608):
            yield f"crane-{x}",[x,1088,1296],[0,0,-1],[560,260],236,PALE
            for y in (80,-1430,-2630):
                yield f"beam-{x}-{y}",[x,y,1096],[0,0,-1],[398,804],284,WHITE
        yield "corner",[864,1416,726],[0,0,-1],[300,264],110,PALE


def changes(m,b,inv):
    yield from tier_review.changes(m,b,inv,MODEL,PANELS,fills)
    if m=="t3_bounty":
        for i in range(b.world_first,b.world_first+b.world_surface_count):
            s=b.surfs[i]
            shader=b.shader_names[s["shader"]]
            if shader!="textures/impdetention/light_white_flare":
                continue
            p=b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]].astype(float).mean(0)
            if p[2]<240 or p[0]>-7200:
                continue
            g=dict(type="rect",center=p-[0,0,8],direction=[0,0,-1],right=[1,0,0],size=[32,32])
            l=lamp(f"downlight-{i}","shader",g,PALE,86,dict(surface=i,shader=shader,range=1350),"fill")
            yield dict(id=l["id"],add=l,reason="Use flare position as the anchor for the high vault lamp.")
    if m=="t3_stamp":
        for i in range(b.world_first,b.world_first+b.world_surface_count):
            s=b.surfs[i]
            shader=b.shader_names[s["shader"]]
            if shader!="textures/factory/pipe_current":
                continue
            a=b.verts["xyz"][s["fv"]:s["fv"]+s["nv"]].astype(float)
            span=np.ptp(a,axis=0)
            if span.max()<400:
                continue
            p=(a.min(0)+a.max(0))/2
            h=np.eye(3)[span.argmax()]*(span.max()/2-56)
            g=dict(type="line",start=p-h,end=p+h,radius=34)
            l=lamp(f"current-{i}","shader",g,[.23,.41,1],60,dict(surface=i,shader=shader,range=1450),"fill")
            yield dict(id=l["id"],add=l,reason="Steady blue spill from large conduits, without pulsing.")
    if m=="t3_byss":
        # The two curved vertical banks cannot be fitted by a single planar face.
        for i,x in [(19,736),(20,864)]:
            assert b.shader_names[b.surfs[i]["shader"]]=="textures/kejim/lightpanel"
            g=dict(type="line",start=[x,2736,344],end=[x,2736,680],radius=22)
            l=lamp(f"bank-{i}","shader",g,WHITE,95,dict(surface=i,shader="textures/kejim/lightpanel",range=1190),"fill")
            yield dict(id=l["id"],add=l,reason="Steady white light from the curved panel bank.")


if __name__=="__main__":
    action,*names=sys.argv[1:]
    if action=="game":
        tier_review.game(names[1:],names[0],"tier3-sp")
        sys.exit()
    for m in names or MAPS:
        if action=="design":
            tier_review.design(m,sky,changes,CHECK,EXTRA)
        elif action in ("render","reference","reviewed"):
            tier_review.render(m,["reviewed","reference"] if action=="render" else [action])
        else:
            route_checks.run(WORK/m,load(WORK/m/"checks.json"),None,[action],sky_samples=256,compact=True,small=True)
