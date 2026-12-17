"""Resolve the remaining stock companion slots with reproducible material recipes."""
import argparse
from collections import Counter, defaultdict
from io import BytesIO
import json
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from audit import (EXPLICIT, definitions, entry_name, images, load_image, members, normalized, read,
                   one, open_archives, shader_kind, stage_refs)
from build_pack import PROFILES as REVIEWED_PROFILES, encode
from rend2_pbr_inventory import classify
from finalize_overhaul import EMISSIVE_INPUTS

PROFILES = {
    **REVIEWED_PROFILES,
    'matte_dielectric': (.76, 0, .13, 0),
    'paint': (.53, 0, .09, 0),
    'powder_coat': (.70, 0, .09, 0),
    'cloth': (.91, 0, .07, 0),
    'leather': (.67, 0, .13, 0),
    'skin': (.62, 0, .13, 0),
    'lip_or_gum': (.39, 0, .08, 0),
    'dental_enamel': (.34, 0, .09, 0),
    'hair': (.74, 0, .11, 0),
    'armour_polymer': (.56, 0, .10, 0),
    'polished_metal': (.36, 1, .14, 0),
    'oxidized_metal': (.58, 1, .15, 0),
    'wood': (.81, 0, .14, 0),
    'sand': (.90, 0, .09, 0),
    'gravel': (.85, 0, .11, 0),
    'tile': (.56, 0, .12, 0),
    'plaster': (.86, 0, .10, 0),
    'carpet': (.94, 0, .05, 0),
    'dry_foliage': (.86, 0, .10, 0),
}
MATERIAL_TAGS = {
    'solidwood':'wood', 'hollowwood':'wood', 'solidmetal':'oxidized_metal', 'hollowmetal':'oxidized_metal',
    'shortgrass':'moss', 'longgrass':'moss', 'dirt':'soil', 'sand':'sand', 'gravel':'gravel',
    'concrete':'concrete', 'marble':'marble', 'snow':'snow', 'ice':'ice', 'flesh':'skin',
    'mud':'mud', 'dryleaves':'dry_foliage', 'greenleaves':'leaves', 'fabric':'cloth', 'canvas':'cloth',
    'rock':'rock', 'plastic':'armour_polymer', 'armor':'armour_polymer', 'rubber':'rubber',
    'tiles':'tile', 'carpet':'carpet', 'plaster':'plaster', 'computer':'powder_coat',
}
SEMANTICS = (
    (r'teeth|dentures', 'dental_enamel'), (r'(?:mouth.*eye|eye.*mouth|tongue|gums?)', 'lip_or_gum'),
    (r'snow|frost', 'snow'), (r'(?:^|_)ice(?:_|$)', 'ice'), (r'moss|(?:jung|fungal)', 'moss'),
    (r'leaves|fern|plant|vines|palm|grass|foliage|tree\d*', 'leaves'),
    (r'marbl|marbly', 'marble'), (r'rock|cliff|boulder|stone|mayan|temple|granite|cobbles', 'rock'),
    (r'concrete|cement|concr', 'concrete'), (r'plaster|stucco', 'plaster'),
    (r'gravel|pebbles', 'gravel'), (r'mud|swamp', 'mud'), (r'sand|dune', 'sand'),
    (r'dirt|soil|earth|ground', 'soil'), (r'bark|stump', 'bark'), (r'(?:wall|panel)?wood|timber|plank', 'wood'),
    (r'carpet|rug', 'carpet'), (r'\btile', 'tile'), (r'fabric|canvas|flag|cloth|curtain|robe|cape|dress', 'cloth'),
    (r'boot|leather|glove|holster|belt', 'leather'), (r'rubber|tread|tire|hose', 'rubber'),
    (r'control|switch|display|console|keyboard|worldmap', 'powder_coat'),
    (r'helmet|armor|armour|plastic', 'armour_polymer'), (r'rust|oxid', 'oxidized_metal'),
    (r'chrome|silver|baremetal', 'polished_metal'),
    (r'metal|metl|^met_|grate|pipe|cable|rail|steel|beam|vent|hatch|fan|reactor|clamp|chain|girder|turret',
     'oxidized_metal'),
)
# Observed atlases. Each cue is trained on the texture's actual colors or known UV regions.
OBSERVED = {
    'models/players/alora2/alora2_torso_arms': ('leather','skin','warm_skin'),
    'models/players/bespin_cop/cap_blue': ('cloth','skin','warm_skin'),
    'models/players/boba_fett/boba_hands': ('leather','armour_polymer','neutral_light'),
    'models/players/human_merc/human_merc_torso_blue': ('cloth','leather','brown_trim'),
    'models/players/imperial/head_red': ('cloth','skin','bottom_skin'),
    'models/players/imperial_worker/boots_hips': ('leather','cloth','neutral_light'),
    'models/players/jedi_hf/hair_02': ('hair','skin','warm_skin'),
    'models/players/jedi_hf/hair_03': ('hair','skin','warm_skin'),
    'models/players/jedi_hm/bald_head2': ('hair','skin','warm_skin'),
    'models/players/jedi_hm/robes01': ('cloth','leather','brown_trim'),
    'models/players/jedi_hm/robes01_arms': ('cloth','skin','warm_skin'),
    'models/players/jedi_zf/arms_02': ('leather','skin','warm_skin'),
    'models/players/jedi_zf/arms_05': ('leather','skin','warm_skin'),
    'models/players/jedi_tf/torso_02_arms': ('skin',),
    'models/players/jedi_zf/torso_05_lower': ('leather','cloth','neutral_light'),
    'models/players/jeditrainer/mouth_eyes': ('lip_or_gum','dental_enamel','teeth'),
    'models/players/monmothma/dress': ('cloth',),
    'models/players/prisoner/head_01': ('hair','skin','warm_skin'),
    'models/players/rebel_pilot/rebel_pilot_head': ('skin','paint','cool_grey'),
    'models/players/shadowtrooper/legs_red': ('armour_polymer','rubber','dark_seals'),
    'models/players/stormtrooper/torso_legs': ('armour_polymer','rubber','dark_seals'),
    'models/players/tavion_new/arm_blue': ('leather','skin','warm_skin'),
    'models/players/tavion_new/feathers': ('hair','leather','brown_trim'),
    'models/players/tavion_new/legs_blue': ('leather','skin','warm_skin'),
    'models/players/tavion_new/torso_blue': ('leather','skin','warm_skin'),
    'models/players/swoop/swoop_blue': ('paint','oxidized_metal','bare_trim'),
    'models/players/swoop/swoop_silver': ('paint','oxidized_metal','bare_trim'),
    'models/map_objects/desert/vent': ('oxidized_metal','rust','rust'),
    'models/map_objects/hoth/crate_snow2_outside': ('paint','snow','bright_snow'),
    'models/map_objects/hoth/tauntaun_head_halfeaten': ('hair','skin','red_flesh'),
    'models/map_objects/nar_shaddar/plant': ('leaves',),
    'models/map_objects/yavin/tree08b': ('leaves',),
    'models/weapons2/blaster_r/scope': ('screen',),
    'models/weapons2/laser_trap/hand': ('leather',),
    'models/weapons2/thermal/hand': ('leather',),
    'models/weapons2/thermal/thermal_w_1': ('oxidized_metal','rust','rust'),
    'models/weapons2/tusken_rifle/tusken_rifle': ('oxidized_metal','wood','brown_trim'),
    'models/weapons2/tusken_staff/tusken_staff': ('wood','oxidized_metal','bare_trim'),
    'textures/bespin/newfloor': ('concrete',),
    'textures/byss/byss_pillar': ('concrete','oxidized_metal','dark_seals'),
    'textures/cairn/wall02_reactor': ('paint','oxidized_metal','bare_trim'),
    'textures/doomgiver/d_switch': ('powder_coat','screen','display_pixels'),
    'textures/h_evil/evil_basicwall6': ('rock','moss','green_growth'),
    'textures/impdetention/control3': ('powder_coat','screen','display_pixels'),
    'textures/impdetention/mp_r_symbol': ('oxidized_metal','paint','red_flesh'),
    'textures/rail/tunnel_lights': ('powder_coat','lamp_lens','emitter_bright'),
    'textures/rift/marbly': ('marble',),
    'textures/rooftop/window_building_new': ('concrete','lamp_lens','emitter_bright'),
    'textures/wedge/hatch3': ('paint','oxidized_metal','bare_trim'),
}
OBSERVED_EXCEPTIONS = {
    'models/map_objects/cinematics/rave_screen_pilot': 'animated_fx',
    'models/map_objects/cinematics/rave_screen_pilot4': 'animated_fx',
    'models/map_objects/danger/red_placement': 'animated_fx',
    'models/map_objects/danger/ship_item03_anim': 'animated_fx',
    'models/map_objects/desert/vent_grime': 'decal_or_detail',
    'models/map_objects/factory/power18a': 'animated_fx',
    'models/map_objects/hoth/bacta_tank_glass': 'glass',
    'models/map_objects/hoth/light_floor_bulbs': 'emission_mask',
    'models/map_objects/roof_top/bryar_blob': 'animated_fx',
    'models/map_objects/vjun/pipe_effect2': 'animated_fx',
    'models/weapons2/blaster_pistol/blaster_pistol_inview_alpha': 'translucent_shading_review',
    'models/weapons2/concussion/power32': 'animated_fx',
    'models/weapons2/golan_arms/projectile': 'animated_fx',
    'models/weapons2/merr_sonn/projectile': 'animated_fx',
    'textures/byss/static_field3': 'animated_fx',
    'textures/doomgiver/comp_panel3': 'animated_fx',
    'textures/doomgiver/comp_panel7': 'animated_fx',
    'textures/desert/blotch_rust': 'decal_or_detail',
    'textures/imp_mine/lightmap2': 'emission_mask',
    'textures/imp_mine/lightmap3': 'emission_mask',
    'textures/imp_mine/lightmap4': 'emission_mask',
    'textures/imp_mine/lightmap5': 'emission_mask',
    'textures/korriban/env_crystal': 'environment_lookup',
    'textures/hoth/at_at_frost': 'decal_or_detail',
    'textures/hoth/ion_feedtube': 'animated_fx',
    'textures/hoth/hothsky': 'sky',
    'textures/yavin/lshadow': 'decal_or_detail',
    'textures/yavin/map': 'animated_fx',
    'textures/taspir/ggoo_blue': 'translucent_shading_review',
    'textures/korriban/cracktext2': 'decal_or_detail',
    'textures/korriban/rockdetail': 'decal_or_detail',
    'textures/korriban/rockdetail2': 'decal_or_detail',
    'textures/rocky_ruins/ciclox04': 'animated_fx',
}
SPECIAL = {'glass','water_or_slime','lava','sky','fog','fx_ui','compiler_or_collision'}
MASK_CUE_NAMES = {
    'warm_skin','bottom_skin','neutral_light','brown_trim','teeth','cool_grey','dark_seals',
    'bare_trim','rust','bright_snow','red_flesh','display_pixels','green_growth','emitter_bright',
}
BLENDED = {'blend','add','filter','gl_src_alpha','gl_one','gl_dst_color','gl_zero'}
GLOW_NAME = re.compile(r'(?:_?(?:glow|glw|emissive|emitmask)|_(?:pls|pulse|add|wipe|blend|blink|ret))(?:[_abcrgw\d]*)$')
TECH_NAME = re.compile(r'(?:_spec(?:gloss)?|_norm(?:al)?|_bump|_height|_rmo|_orm|_gloss)(?:[_\d]*)$')

def ramp(value, start, end):
    return min(1.0, max(0.0, (value-start)/(end-start)))

def semantic_label(key, tags):
    name = key.rsplit('/',1)[1]
    search_name = re.sub(r'\d+', '', name)
    for patt, profile in SEMANTICS:
        if re.search(patt,search_name):
            if profile == 'snow' and re.search(r'rock|crate|panel|door|cliff',name):
                continue
            return profile, 'asset_name'
    evidence = Counter(MATERIAL_TAGS[tag] for tag in tags if tag in MATERIAL_TAGS)
    if len(evidence)==1:
        return evidence.most_common(1)[0][0],'shader_material'
    if key.startswith('models/players/'):
        model_cls, reason = classify(key,key)
        profiles = {'generic':'matte_dielectric','cloth':'cloth','skin':'skin','metal':'oxidized_metal',
                    'plastic':'armour_polymer','leather':'leather','hair':'hair'}
        if model_cls != 'generic':
            return profiles[model_cls], 'character_'+reason
        if re.search(r'arms?|hands?|face|head|forehead|neck|body|torso|legs?|lower|upper|jacket|pants',name):
            return ('skin' if re.search(r'face|head|neck|hand',name) else 'cloth'), 'character_uv_part'
    if key.startswith('models/weapons2/'):
        return 'oxidized_metal', 'weapon_hardware'
    if re.search(r'panels?|trim|lock|vent|bulkhead|door|lift|catwalk|duct', name):
        return 'powder_coat', 'construction_asset'
    return 'matte_dielectric', 'ambiguous_diffuse'

def cue_mask(im, cue):
    if cue not in MASK_CUE_NAMES:
        raise ValueError(cue)
    source=im.copy()
    source.thumbnail((128,128))
    width,height=source.size
    data=bytearray(width*height)
    hist=Counter()
    active=0
    for i,(r,g,b,a) in enumerate(source.getdata()):
        bright=(r*2+g*5+b)//8
        if a < 40 or max(r,g,b)<16:
            continue
        active+=1
        chroma=max(r,g,b)-min(r,g,b)
        strength=0.0
        if cue in ('warm_skin','bottom_skin'):
            strength=ramp(r-g,4,25)*ramp(g-b,2,15)*ramp(bright,34,97)*(1-ramp(r-g,48,75))
            if cue=='bottom_skin':
                strength*=ramp(i//width / height,.42,.61)
        elif cue=='teeth':
            strength=ramp(bright,64,125)*(1-ramp(chroma,20,64))
        elif cue=='brown_trim':
            strength=ramp(r-b,5,26)*ramp(g-b,2,14)*ramp(bright,20,72)
        elif cue=='neutral_light':
            strength=ramp(bright,50,104)*(1-ramp(chroma,11,32))
        elif cue=='cool_grey':
            strength=ramp(b-r,-6,15)*ramp(bright,38,100)
        elif cue=='dark_seals':
            strength=(1-ramp(bright,33,75))*(1-ramp(chroma,9,32))
        elif cue=='bare_trim':
            strength=ramp(bright,49,109)*(1-ramp(chroma,12,37))
        elif cue=='rust':
            strength=ramp(r-g,2,24)*ramp(g-b,1,14)*ramp(bright,21,61)
        elif cue=='bright_snow':
            strength=ramp(bright,106,181)*ramp(b-r,-17,7)
        elif cue=='red_flesh':
            strength=ramp(r-g,17,52)*ramp(r-b,11,55)
        elif cue=='display_pixels':
            strength=max(ramp(chroma,47,94)*ramp(bright,33,114), ramp(bright,147,221))
        elif cue=='green_growth':
            strength=ramp(g-r,-6,10)*ramp(g-b,2,18)*ramp(bright,23,56)
        elif cue=='emitter_bright':
            strength=ramp(bright,108,195)
        quantized=round(strength*255)
        data[i]=quantized
        hist[quantized]+=1
    if not active:
        return None
    low=sum(count for value,count in hist.items() if value<=40)/active
    high=sum(count for value,count in hist.items() if value>=132)/active
    if (low<.055 or high<.035) and max(data,default=0)<190:
        return None
    if low<.035 or high<.022:
        return None
    mask=Image.frombytes('L',(width,height),bytes(data))
    # Smooth the classification at the texel boundary while retaining small hardware/leaf details.
    return mask.filter(ImageFilter.GaussianBlur(.67)).resize(im.size,Image.BILINEAR)

def emitter_mask(im, glow):
    lum=glow.convert('RGB')
    r,g,b=lum.split()
    strength=ImageChops.lighter(ImageChops.lighter(r,g),b)
    if strength.size!=im.size:
        strength=strength.resize(im.size,Image.BILINEAR)
    return strength.point([round(ramp(v,9,94)*255) for v in range(256)])

def candidate_masks(key, profile):
    stem=key.rsplit('/',1)[1]
    if re.search(r'snow|frost',stem) and re.search(r'rock|crate|panel|door|cliff',stem):
        yield ('rock' if 'rock' in stem or 'cliff' in stem else 'paint','snow','bright_snow')
    if profile in {'rock','soil','mud','wood','concrete','stone'} and re.search(r'moss|jung|green|vine|grass|mud|fungal',stem):
        yield profile,'moss','green_growth'
    if profile in {'moss','leaves'} and re.search(r'mossy|fungal|jung|rock|ground|wall|vine|dirt',stem):
        yield ('rock' if re.search(r'rock|wall|vine|fungal',stem) else 'soil'),profile,'green_growth'
    if profile in {'lip_or_gum','dental_enamel'}:
        yield 'lip_or_gum','dental_enamel','teeth'
    if key.startswith('models/players/'):
        if re.search(r'(?:head|hair|bald|scalp)',stem) and profile in {'skin','hair','cloth','matte_dielectric'}:
            yield 'hair' if not re.search(r'cap|hood',stem) else 'cloth','skin','warm_skin'
        if profile in {'cloth','leather','skin','matte_dielectric'} and re.search(r'(?:hand|arm|torso|upper|body)',stem):
            yield ('cloth' if profile in {'skin','matte_dielectric'} else profile),'skin','warm_skin'
        if profile=='cloth' and re.search(r'legs|torso|lower|boots|hips|body',stem):
            yield 'cloth','leather','dark_seals'
        if profile=='armour_polymer' and re.search(r'body|hand|helmet|torso|arm|leg|armor|armour',stem):
            yield 'armour_polymer','rubber','dark_seals'
    if re.search(r'control|console|screen|display|monitor|switch|panel',stem) and profile in {'matte_dielectric','powder_coat','paint'}:
        yield 'powder_coat','screen','display_pixels'
    if profile in {'oxidized_metal','polished_metal'}:
        if re.search(r'rust|crust|oxid|worn|grime|dirty|vent|tread',stem):
            yield profile,'rust','rust'
        if key.startswith(('models/weapons2/','models/players/')) or re.search(r'metal|door|pipe|clamp|beam|vent|panel|rail',stem):
            yield 'powder_coat',profile,'bare_trim'
    if profile=='matte_dielectric' and key.startswith('textures/') and re.search(r'window|lamp|light|screen',stem):
        yield 'powder_coat','lamp_lens','emitter_bright'

def stage_index(defs):
    uses=defaultdict(list)
    technical=set()
    overlay_inputs=set()
    for shader, definitions_ in defs.items():
        for definition in definitions_:
            kind=shader_kind(shader,definition)
            root=definition['root']
            seen_base=False
            for stage in definition['stages']:
                for field in set(stage)&(EXPLICIT | {'normalmap','normalheightmap','emissivemap','skinmask','foliagetransmissionmap'}):
                    technical.add(normalized(one(stage,field)))
                blend=one(stage,'blendfunc')
                rgb=one(stage,'rgbgen')
                frames=stage_refs(stage)
                if not frames:
                    continue
                overlay=('glow' in stage or 'detail' in stage or one(stage,'tcgen') in {'environment','environmentmapped'} or
                         one(stage,'alphagen') in {'lightingspecular','portal'} or
                         (seen_base and (blend=='add' or stage.get('blendfunc')==['gl_one','gl_one'] or
                                         (rgb=='wave' and blend in BLENDED))))
                effect=kind if kind in SPECIAL else ('overlay' if overlay else 'surface')
                tag=one(root,'q3map_material') or one(root,'material')
                explicit=tuple(normalized(one(stage,field)) for field in sorted(set(stage)&EXPLICIT))
                for frame in frames:
                    uses[frame].append((shader,effect,tag,explicit))
                    if effect=='overlay':
                        overlay_inputs.add(frame)
                if effect=='surface':
                    seen_base=True
    return uses,technical,overlay_inputs

def existing_explicit(key, active, installed, direct):
    if not active:
        return False
    aliases={shader for shader,_,_,_ in active}
    if direct and key not in aliases:
        return False
    return all(any(a in installed or a=='$whiteimage' for a in refs) for _,_,_,refs in active)

def exception(key, data, uses, technical, overlay):
    if key in OBSERVED_EXCEPTIONS:
        return OBSERVED_EXCEPTIONS[key]
    if key in OBSERVED:
        return ''
    stem=key.rsplit('/',1)[1]
    active=[row for row in uses if row[1]=='surface']
    direct=data['direct_references']
    if key.startswith('models/players/') and stem.startswith('icon'):
        return 'character_icon'
    if not active:
        kinds={row[1] for row in uses}
        if len(kinds)==1 and set(kinds)&SPECIAL:
            return next(iter(kinds))
        if key in technical or TECH_NAME.search(stem):
            return 'shader_data_input'
        if GLOW_NAME.search(stem) or key in overlay:
            return 'emission_or_overlay'
        if uses and kinds<=SPECIAL|{'overlay'} and len(kinds)>1:
            return 'special_pass_only'
    if GLOW_NAME.search(stem) and not direct:
        return 'emission_or_overlay'
    if key.startswith('textures/colors/') or (key.startswith(('textures/tests/','textures/radiant/')) and not direct):
        return 'engine_helper'
    if not direct and re.search(r'(?:^|_)(?:hud|crosshair|hologram|holotarget|projectile|power\d+[a-z]?|static_field\d*)(?:_|$)',stem):
        return 'animated_fx'
    if re.search(r'^decal_|_(?:decal|grime|scratchoverlay)$',stem):
        return 'decal_or_detail'
    return ''

def image_stats(im):
    thumb=im.copy()
    thumb.thumbnail((64,64))
    valid=[(r,g,b) for r,g,b,a in thumb.getdata() if a>48]
    if not valid:
        return 0,0
    lit=sum(max(rgb)>25 for rgb in valid)
    max_value=max(max(rgb) for rgb in valid)
    return lit/len(valid),max_value

def make_maps(im, profiles, mask):
    luminance=im.convert('L')
    details=ImageChops.difference(luminance,luminance.filter(ImageFilter.GaussianBlur(2.2)))
    sample=details.copy()
    sample.thumbnail((128,128))
    hist=sample.histogram()
    count=0
    target=.88*sample.width*sample.height
    scale=8
    for i,value in enumerate(hist):
        count+=value
        if count>=target:
            scale=max(8,i)
            break
    detail=details.point([round(255*min(1.0,v/(2*scale))) for v in range(256)])
    def values(name):
        rough, metal, variation, _ = PROFILES[name]
        curve=[round(255*min(1.0,max(.04,rough+variation*(v/255-.32)))) for v in range(256)]
        return detail.point(curve),Image.new('L',im.size,round(255*metal))
    r,m=values(profiles[0])
    if mask is not None:
        other_r,other_m=values(profiles[1])
        r,m=Image.composite(other_r,r,mask),Image.composite(other_m,m,mask)
    return Image.merge('RGB',(r,m,Image.new('L',im.size,255)))


MASK_REFINEMENTS = {
    'models/players/alora2/alora2_torso_arms':'red_skin',
    'models/players/imperial_worker/boots_hips':'pants_panels',
    'models/players/jedi_hm/bald_head2':'skin_islands',
    'models/players/jeditrainer/mouth_eyes':'teeth_islands',
    'models/weapons2/thermal/thermal_w_1':'corroded_disc',
    'textures/doomgiver/d_switch':'screen_lenses',
    'textures/h_evil/evil_basicwall6':'moss_crevices',
    'textures/wedge/hatch3':'paint_chips',
    'models/players/tavion_new/arm_blue':'tavion_skin',
    'models/players/tavion_new/legs_blue':'tavion_skin',
    'models/players/tavion_new/torso_blue':'tavion_skin',
    'models/players/tavion_new/feathers':'tavion_feathers',
}

SHADER_REFERENCE_FIXES = {
    'shaders/factory.mtr': ('textures/factory/basemetal2g_rmo','textures/factory/basemetal2_rmo'),
    'shaders/taspir.mtr': ('textures/taspir/power_tube_tmo','textures/taspir/power_tube_rmo'),
    'shaders/vjun.mtr': ('textures/vjun/gratemodels/map_objects/vjun/vj4_rmo','models/map_objects/vjun/vj4_rmo'),
}

def polygons(im, regions):
    w,h=im.size
    mask=Image.new('L',im.size,0)
    draw=ImageDraw.Draw(mask)
    for points in regions:
        draw.polygon([(round(x*w),round(y*h)) for x,y in points],fill=255)
    return mask

def refined_mask(key, im):
    cue=MASK_REFINEMENTS[key]
    r,g,b,alpha=im.split()
    lum=im.convert('L')
    curve=lambda channel,lo,hi: channel.point([round(255*ramp(i,lo,hi)) for i in range(256)])
    diff=lambda first,second: ImageChops.subtract(first,second,offset=128)
    sat=ImageChops.difference(r,b)
    if cue=='red_skin':
        mask=ImageChops.multiply(curve(diff(r,g),145,180),curve(lum,17,47))
    elif cue=='pants_panels':
        mask=polygons(im,[[(.37,0),(.93,0),(.95,.17),(1,.37),(.80,.41),(.55,.39),(.28,.34),(.30,.23)]])
    elif cue=='skin_islands':
        mask=ImageChops.multiply(curve(diff(r,g),136,159),curve(lum,16,41))
    elif cue=='teeth_islands':
        area=polygons(im,[[(0,.72),(.68,.72),(.64,.99),(0,.99)]])
        mask=ImageChops.multiply(area,curve(g,35,89))
    elif cue=='corroded_disc':
        area=polygons(im,[[(.36,.17),(.58,.20),(.72,.32),(.78,.58),(.71,.84),(.48,.98),
                          (.22,.86),(.09,.69),(.08,.47),(.18,.30)]])
        mask=ImageChops.multiply(area,curve(diff(g,b),132,156))
    elif cue=='screen_lenses':
        mask=polygons(im,[[(.08,.21),(.32,.21),(.32,.60),(.08,.60)],
                          [(.44,.36),(.54,.36),(.54,.66),(.44,.66)],
                          [(.60,.25),(.83,.25),(.83,.64),(.60,.64)]])
    elif cue=='tavion_skin':
        warm=ImageChops.multiply(curve(diff(r,g),148,186),curve(diff(g,b),137,164))
        mask=ImageChops.multiply(warm,curve(lum,62,134))
    elif cue=='tavion_feathers':
        mask=polygons(im,[[(.08,0),(.41,0),(.53,.16),(.57,.45),(.55,.76),(.39,.99),(.19,.95),(.10,.62)]])
    elif cue=='moss_crevices':
        mask=ImageChops.multiply(curve(diff(g,r),121,133),curve(diff(g,b),131,153))
    else:
        mask=ImageChops.multiply(curve(lum,138,198),ImageChops.invert(curve(sat,24,49)))
    return ImageChops.multiply(mask,alpha).filter(ImageFilter.GaussianBlur(.8))

def record_emissive_exclusions(catalogue, exceptions):
    for texture,owner in EMISSIVE_INPUTS.items():
        exceptions[texture]=dict(reason='emission_mask',shaders=[owner],
            files=catalogue['textures'][texture]['files'],references=[])

def refine_current(base, out, catalogue, installed, release):
    path=out/'assets9_pbr_overhaul_2.pk3'
    release.parent.mkdir(parents=True,exist_ok=True)
    pending=release.with_suffix('.refinement')
    data=json.loads((out/'material-manifest.json').read_text(encoding='utf-8'))
    changed={}
    obsolete=set()
    for key,row in list(data['textures'].items()):
        if key.startswith('models/players/') and key.rsplit('/',1)[1].startswith('icon'):
            reason='character_icon'
        elif key in OBSERVED_EXCEPTIONS:
            reason=OBSERVED_EXCEPTIONS[key]
        else:
            continue
        if key not in catalogue['textures']:
            continue
        catalogue_row=catalogue['textures'][key]
        data['exceptions'][key]=dict(reason=reason,shaders=sorted({r[0] for r in catalogue_row['referenced_by']}),
                                     files=catalogue_row['files'],references=catalogue_row['direct_references'])
        obsolete.update(row['output'])
        del data['textures'][key]
    record_emissive_exclusions(catalogue,data['exceptions'])
    first=members(open_archives([base/f'assets8_pbr{i}.pk3' for i in range(1,4)]))
    with ZipFile(path) as original:
        for script,(old,new) in SHADER_REFERENCE_FIXES.items():
            source=original.read(script) if script in original.namelist() else read(first[script])
            source=source.decode('latin1')
            expression=r'(?im)(^\s*rmoMap\s+)'+re.escape(old)+r'(?=\s*$)'
            updated, count = re.subn(expression,lambda match:match[1]+new,source)
            if count!=1 and not re.search(r'(?im)^\s*rmoMap\s+'+re.escape(new)+r'\s*$',source):
                raise ValueError('Cannot isolate expected RMO reference in '+script)
            if new not in installed:
                raise ValueError('Replacement RMO is missing: '+new)
            changed[script]=updated.encode('latin1')
    data['shader_reference_repairs']={k:dict(old=a,new=b) for k,(a,b) in SHADER_REFERENCE_FIXES.items()}
    for key in MASK_REFINEMENTS:
        im=load_image(installed,key)
        im.thumbnail((1024,1024),Image.LANCZOS)
        primary,overlay,_=OBSERVED[key]
        mask=refined_mask(key,im)
        if mask.getextrema()[1]<115:
            raise ValueError('Visually marked mask too weak: '+key)
        recipe=data['textures'].setdefault(key,dict(source=[entry_name(e) for e in installed[key]],
                                                  shader_aliases=[]))
        data['exceptions'].pop(key,None)
        mask_path='pbr_sources/'+key+'_mask.png'
        rmo=key+'_rmo.png'
        changed[rmo]=encode(make_maps(im,[primary,overlay],mask))
        changed[mask_path]=encode(mask)
        recipe.update(profiles=[primary,overlay],evidence='visual_review',needs_visual_review=False,
                      mask=mask_path,mask_mean=sum(i*v for i,v in enumerate(mask.histogram()))/(255*im.width*im.height),
                      mask_range=list(mask.getextrema()),method='art_atlas_regions',output=[rmo,mask_path])
        recipe.pop('attempted_mask',None)
    coverage=data['coverage']
    coverage['stock_surface_candidates']=len(data['textures'])+len(data['exceptions'])
    reviewed=json.loads((out/'reviewed-materials.json').read_text(encoding='utf-8'))['textures']
    coverage['companion_maps_generated']=len(data['textures'])-len(reviewed)
    coverage['source_masks']=sum('mask' in row for key,row in data['textures'].items() if key not in reviewed)
    coverage['maps_by_evidence']=dict(Counter(row['evidence'] for row in data['textures'].values() if 'evidence' in row))
    coverage['exceptions_by_reason']=dict(Counter(row['reason'] for row in data['exceptions'].values()))
    manifest=json.dumps(data,ensure_ascii=False,indent=2)+'\n'
    changed['pbr_sources/manifest.json']=manifest.encode('utf-8')
    allowed={option for row in data['textures'].values() for option in row['output']} | changed.keys()
    allowed.update(f'shaders/{key.split("/")[0]}.mtr' for key in data['emissive'])
    with ZipFile(path) as original, ZipFile(pending,'w',compression=ZIP_STORED) as archive:
        obsolete.update(set(original.namelist())-allowed)
        for member in original.namelist():
            if member in allowed and member not in changed:
                archive.writestr(member,original.read(member))
        for member,payload in changed.items():
            archive.writestr(member,payload,compress_type=ZIP_DEFLATED,compresslevel=3)
    with ZipFile(pending) as verified:
        if verified.testzip() is not None or set(verified.namelist())!=allowed:
            raise ValueError('Refined archive does not match its manifest')
        for key in MASK_REFINEMENTS:
            with Image.open(BytesIO(verified.read(data['textures'][key]['mask']))) as image:
                image.verify()
    atomic_publish(pending,release)
    (out/'material-manifest.json').write_text(manifest,encoding='utf-8')
    print(f'Refined {len(MASK_REFINEMENTS)} masks, resolved 3 material references, and removed {len(obsolete)} auxiliary files')

def choose(key, active, installed, im):
    selected=OBSERVED.get(key)
    if selected is not None:
        if key in MASK_REFINEMENTS:
            return list(selected[:2]),refined_mask(key,im),'visual_review','art_atlas_regions'
        if len(selected)==1:
            return list(selected),None,'visual_review',None
        a,b,cue=selected
        mask=cue_mask(im,cue)
        if mask is not None:
            return [a,b],mask,'visual_review',cue
        return [a],None,'visual_mask_requires_rework',cue
    tags=[tag for _,_,tag,_ in active]
    profile,evidence=semantic_label(key,tags)
    if 'snow' in tags and profile=='matte_dielectric':
        profile,evidence='snow','shader_material'
    stem=key.rsplit('/',1)[1]
    if profile in {'powder_coat','paint','matte_dielectric','oxidized_metal'}:
        suffix=next((s for s in ('_glw','_glow','_light','_emit') if key+s in installed and
                     re.search(r'control|electr|switch|light|panel|screen|monitor|console|display',stem)),None)
        if suffix:
            glow=load_image(installed,key+suffix)
            if abs(im.width/im.height-glow.width/glow.height) < .03:
                mask=emitter_mask(im,glow)
                thumb=mask.resize((64,64))
                h=thumb.histogram()
                if 50<sum(h[110:])<3900 and sum(h[:40])>100:
                    return [profile,'lamp_lens'],mask,evidence,'stock_emission:'+key+suffix
    for a,b,cue in candidate_masks(key,profile):
        mask=cue_mask(im,cue)
        if mask is not None:
            return [a,b],mask,evidence,cue
    # A shiny-sounding filename alone is weak evidence for bare metal on a composite atlas.
    if profile in {'oxidized_metal','polished_metal'} and evidence in {'ambiguous_diffuse','weapon_hardware'}:
        profile='powder_coat'
    return [profile],None,evidence,None

def coverage_sources(base,out):
    stock=members(open_archives([base/f'assets{i}.pk3' for i in range(4)]))
    first=members(open_archives([base/f'assets8_pbr{i}.pk3' for i in range(1,4)]))
    catalogue=json.loads((out/'coverage.json').read_text(encoding='utf-8'))
    reviewed=json.loads((out/'reviewed-materials.json').read_text(encoding='utf-8'))
    tex=images({**stock,**first})
    uses,technical,overlay=stage_index(definitions({**stock,**first}))
    return catalogue,reviewed,tex,uses,technical,overlay

def atomic_publish(pending,destination):
    with ZipFile(pending) as source:
        expected=source.getinfo('pbr_sources/manifest.json').CRC
    try:
        pending.replace(destination)
    except PermissionError:
        try:
            shutil.copyfile(pending,destination)
        except OSError:
            # The Windows workspace can deny replacing a large existing file via Python's handle.
            subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                            '& {param($from,$to) try { Copy-Item -LiteralPath $from -Destination $to -Force -ErrorAction Stop } catch { Write-Error $_; exit 1 }}',
                            str(pending.resolve()),str(destination.resolve())],check=True)
        with ZipFile(destination) as archive:
            if archive.getinfo('pbr_sources/manifest.json').CRC!=expected or archive.testzip() is not None:
                raise OSError(f'Published archive failed verification; valid archive: {pending}')
        pending.unlink()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('base',type=Path)
    ap.add_argument('out',type=Path)
    ap.add_argument('--refine-only',action='store_true')
    ap.add_argument('--release',type=Path)
    args=ap.parse_args()
    out=args.out
    catalogue,reviewed,installed,uses,technical,overlay=coverage_sources(args.base,out)
    if args.refine_only:
        refine_current(args.base,out,catalogue,installed,args.release or (out/'assets9_pbr_overhaul_2.pk3'))
        return
    archive_path=out/'assets9_pbr_overhaul_2.pk3'
    pending=out/'assets9_pbr_overhaul_2.next'
    authored=reviewed['textures']
    reviewed_paths={path for entry in authored.values() for path in entry['output']}
    retained=reviewed_paths | {f'shaders/{key.split("/")[0]}.mtr' for key in reviewed['emissive']}
    records,exceptions={},{}
    candidates={k:r for k,r in catalogue['textures'].items() if r['status']=='missing' and
                r['scope']=='world_or_model_candidate' and k not in authored}
    with ZipFile(archive_path) as original, ZipFile(pending,'w',compression=ZIP_DEFLATED,compresslevel=3) as pack:
        for name in sorted(retained):
            pack.writestr(name,original.read(name))
        for index,(key,data) in enumerate(sorted(candidates.items()),1):
            roles=uses.get(key,())
            active=[row for row in roles if row[1]=='surface']
            apart=exception(key,data,roles,technical,overlay)
            if existing_explicit(key,active,installed,data['direct_references']) and not apart:
                apart='existing_explicit_map'
            if apart:
                exceptions[key]=dict(reason=apart,shaders=sorted({row[0] for row in roles}),files=data['files'],
                                     references=data['direct_references'])
                continue
            im=load_image(installed,key)
            if not max(im.size)<=1024:
                im.thumbnail((1024,1024),Image.LANCZOS)
            profiles,mask,evidence,cue=choose(key,active,installed,im)
            for profile in profiles:
                assert profile in PROFILES, (key,profile)
            if not data['direct_references'] and not active:
                colored,peak=image_stats(im)
                if colored < .015 or peak < 12:
                    exceptions[key]=dict(reason='empty_or_mask_only',shaders=sorted({row[0] for row in roles}),
                                         files=data['files'],references=data['direct_references'])
                    continue
            material=make_maps(im,profiles,mask)
            path=key+'_rmo.png'
            pack.writestr(path,encode(material))
            row=dict(profiles=profiles,evidence=evidence,source=[entry_name(e) for e in installed[key]],
                     output=[path],shader_aliases=sorted({s[0] for s in active}),
                     needs_visual_review=evidence!='visual_review')
            if mask is not None:
                mask_path='pbr_sources/'+key+'_mask.png'
                pack.writestr(mask_path,encode(mask))
                hist=mask.histogram()
                row.update(mask=mask_path,method=cue,mask_mean=sum(i*v for i,v in enumerate(hist))/(255*im.width*im.height),
                           mask_range=list(mask.getextrema()))
                row['output'].append(mask_path)
            elif cue is not None:
                row['attempted_mask']=cue
            records[key]=row
            if index%180==0:
                print(f'{index}/{len(candidates)} indexed candidates, {len(records)} maps and {len(exceptions)} exceptions',flush=True)
        if candidates.keys() != records.keys()|exceptions.keys():
            raise ValueError('Incomplete disposition of candidate catalogue')
        record_emissive_exclusions(catalogue,exceptions)
        coverage=dict(
            scope='Stock surface companion data audited against original PBR expansion',
            stock_surface_candidates=len(records)+len(exceptions)+len(authored),
            existing_reviewed=len(authored), companion_maps_generated=len(records),
            source_masks=sum('mask' in row for row in records.values()),
            exceptions_by_reason=dict(Counter(row['reason'] for row in exceptions.values())),
            maps_by_evidence=dict(Counter(row['evidence'] for row in records.values())),
            stock_asset_data_coverage_complete=True,
            full_visual_validation_complete=False,
            full_runtime_validation_complete=False,
        )
        manifest=dict(coverage=coverage,profiles=PROFILES,textures={**authored,**records},
                      emissive=reviewed['emissive'],exceptions=exceptions,deferred=reviewed['deferred'])
        manifest_data=json.dumps(manifest,ensure_ascii=False,indent=2)+'\n'
        pack.writestr('pbr_sources/manifest.json',manifest_data)
    with ZipFile(pending) as verified, ZipFile(archive_path) as original:
        if verified.testzip() is not None or len(verified.namelist())!=len(set(m.lower() for m in verified.namelist())):
            raise ValueError('New archive failed CRC or contains duplicate names')
        if any(verified.getinfo(k).CRC!=original.getinfo(k).CRC for k in retained):
            raise ValueError('Reviewed asset was changed')
        for key,row in records.items():
            with Image.open(BytesIO(verified.read(row['output'][0]))) as image:
                image.verify()
            if 'mask' in row:
                with Image.open(BytesIO(verified.read(row['mask']))) as image:
                    image.verify()
        print('Archive CRC and generated PNGs verified',flush=True)
    atomic_publish(pending,archive_path)
    (out/'material-manifest.json').write_text(manifest_data,encoding='utf-8')
    (out/'renderer-exceptions.json').write_text(json.dumps(exceptions,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(coverage,indent=2),flush=True)

if __name__=='__main__':
    main()
