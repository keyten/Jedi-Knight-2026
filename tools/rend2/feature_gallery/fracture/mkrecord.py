import json
SETUP=['wait 240','exitview','cam_disable','lock_disable','set helpUsObi 1','set sv_cheats 1','god 1','notarget',
       'set d_npcfreeze 1','cg_thirdPerson 0','wait 60']
def shots(name, model, mat):
    c=['r_fractureClear',('r_fractureProp %s'%model if model.startswith('pane') else 'r_fractureProp %s %s'%(model,mat)),'wait 30','fixedtime 16','wait 2']
    for i in range(40):
        if i==4: c+=['r_fractureProp break']
        c+=['screenshot_tga fracture-%s-%02d'%(name,i),'wait 3']
    c+=['fixedtime 0','wait 120','r_fractureInfo','screenshot_tga fracture-%s-settled'%name,'wait 30']
    return c
cmds=['wait 120','devmap mp/ffa3']+SETUP+['setviewpos 671 -769 -70 290 12','wait 60','viewpos']
cmds+=shots('stone','models/map_objects/desert/rock.md3','stone')
cmds+=shots('wood','models/map_objects/imperial/crate.md3','wood')
cmds+=shots('metal','models/map_objects/imperial/barrels.md3','metal')
cmds+=['r_fractureClear','r_fractureProp clear']
cmds+=shots('glass','pane textures/common/frosted_glass 64 80','glass')
json.dump(dict(settings=dict(r_fracture=1,r_fractureDebug=1),commands=cmds),open('record.json','w'),indent=1)
print(len(cmds))
