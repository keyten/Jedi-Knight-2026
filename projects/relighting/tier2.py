"""Tier 2 static lighting and isolated SP review."""
import sys
import numpy as np
from . import route_checks, tier_review
from .tier_review import render, geometry
from .pipeline import WORK,load,unit

MAPS=["t2_dpred","t2_rancor","t2_rogue","t2_trip","t2_wedge"]
SKIES={
 "t2_dpred":([.245,.30,.39],[.464,.381,.799],[.52,.59,.82]),
 "t2_rancor":([.27,.30,.38],[.294,.281,.914],[.57,.59,.70]),
 "t2_rogue":([.145,.185,.28],[.009,.535,.844],[.21,.255,.38]),
 "t2_trip":([.36,.39,.42],[-.021,.267,.963],[.96,.90,.78]),
 "t2_wedge":([.37,.32,.255],[-.525,-.629,.574],[1.18,.91,.43]),
}
PALE=[.71,.86,1]
GOLD=[1,.71,.35]
WHITE=[1,.92,.77]
PANELS={
 "t2_dpred":{"light_blue":(11,PALE),"dpred_stairlight":(5,WHITE),"dpred_striplight":(16,PALE),
             "light_hanger":(26,PALE),"light_prison":(15,[.39,.72,1]),"light_tie":(24,PALE),
             "grate_light":(15,WHITE),"byss_basic1_piller_light":(5,[.33,.55,1])},
 "t2_rancor":{"grate_light":(9,WHITE),"grate_light_amber":(12,GOLD),"rocky_light":(24,WHITE),
              "neon_purple":(5,[.75,.23,1]),"solid_orange":(6,GOLD)},
 "t2_rogue":{"light_trim":(3,[.52,.63,1]),"light_trim2":(3,GOLD),"groundlight":(11,PALE),
             "rooftop_light":(14,WHITE),"light2":(6,[.17,.36,1]),"light":(6,GOLD),
             "lightpost":(12,[.74,1,.51]),"light_vert":(9,PALE),"window2":(10,PALE)},
 "t2_wedge":{"light_hanger":(32,PALE),"pillar_light":(14,GOLD),"trimlight":(11,PALE),
             "lamp_bulb":(26,PALE),"light_prison":(19,PALE),"kej_lights":(26,WHITE),
             "minelamp_on2":(13,PALE),"ceiling_light_new":(21,WHITE)},
}
MODEL={"utilitylight":5,"cell_door_light":12,"light":12,"light_post":30,"lamp":22,
       "archway":10,"imp_light":19,"cell_door_frame_all":12,"utilty_light":6,"light_ceiling":20,
       "floor_light_top":16,"light_wall":18,"light_rancor":80,"floor_light":9,"lamp_rotated":14,
       "lamp_ground":18,"ceiling_light_b":20,"light_post_sm":10,"tank_lamp":32,"w_door":14}
CHECK={m:list(range(1,n,step)) for m,n,step in zip(MAPS,[198,108,150,598,210],[29,17,23,83,31])}


CHECK["t2_dpred"] += [40,45,134,177,197]
CHECK["t2_rancor"] += [7,56,87]
CHECK["t2_wedge"] += [40,72,115,151]
CHECK["t2_trip"] += [170,195,497,498,285,286]


def sky(m):
    dome,axis,rgb=SKIES[m]
    return dict(state="sunny",dome=dome,provisional=True,
                sun=dict(direction=unit(np.array(axis,float)),color=rgb,diameter=.53))


def fills(m):
    if m=="t2_dpred":
        yield "service",[-1792,-2720,376],[0,0,-1],[82,238],16,WHITE
        yield "upper",[2464,-1352,920],[0,0,-1],[90,186],13,PALE
        for x in (2528,3624):
            yield f"grating-{x}",[x,-2740,508],[0,0,-1],[96,208],14,PALE
        for x in (2632,3512):
            yield f"walkway-{x}",[x,-3584,464],[0,0,-1],[146,90],9,WHITE
        yield "bridge",[3317,-3604,1160],[0,0,-1],[208,110],25,PALE
        yield "grid",[3992,-3144,1192],[0,0,-1],[174,180],31,PALE
    if m=="t2_rancor":
        for name,x,y,w,h in [("west",-7004,2696,370,80),("east",-760,4144,180,80),
                             ("north",-2424,6616,80,210),("bend",-2432,6208,80,120),
                             ("gate",-4504,6304,80,180),("turn",-4504,5888,80,120)]:
            yield name,[x,y,1596],[0,0,-1],[w,h],12,[1,.76,.49]
    if m=="t2_trip":
        yield "mountain",[-3192,-2212,1840],[0,0,-1],[410,260],88,[.94,.91,.82]
        yield "passage",[16288,13720,2024],[0,0,-1],[224,684],100,[.89,.90,.94]
        yield "vault",[-18240,-5632,1952],[0,0,-1],[520,192],62,[.91,.88,.79]


def changes(m,b,inv):
    yield from tier_review.changes(m,b,inv,MODEL,PANELS,fills)


def design(m):
    tier_review.design(m,sky,changes,CHECK,{})


def game(names,label):
    tier_review.game(names,label,"tier2-sp")


if __name__=="__main__":
    action,*names=sys.argv[1:]
    if action=="game":
        game(names[1:],names[0])
        sys.exit()
    for m in names or MAPS:
        if action=="design":
            design(m)
        elif action in ("render","reference","reviewed"):
            render(m,["reviewed","reference"] if action=="render" else [action])
        else:
            route_checks.run(WORK/m,load(WORK/m/"checks.json"),None,[action],sky_samples=256,compact=True,small=True)
