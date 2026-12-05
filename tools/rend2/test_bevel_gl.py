"""Production lightall shader + actual CPU-baked atlas, on a hidden GL context.
Run rend2_bevel_test atlas.rgba, then this script --atlas atlas.rgba.
Checks compile/link permutations, off/neutral equivalence, localized normals,
material detail preservation, exact depth, and finite screen-space outputs.
"""
import argparse
import ctypes as C
from pathlib import Path
import numpy as np
from lightrecon_regression import sources
from test_watersurface_gl import context, compile_program, gl, SDL, U, I, F, P, tex2d, fbo, vertex_buffer, uloc
from test_lightall_specialization_gl import ATTRS, OUTPUTS, PBR, SUN, setup, capture


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--atlas',required=True)
    args=parser.parse_args()
    atlas=np.frombuffer(Path(args.atlas).read_bytes(),np.uint8).reshape(64,64,4).astype(np.float32)/255
    window,ctx=context(b'Baked BSP shading bevel validation')
    try:
        print('GPU',gl('glGetString',C.c_char_p,U)(0x1F01).decode(),flush=True)
        rows=np.array([[-1,-1,.1],[3,-1,.1],[-1,3,.1]],np.float32)
        verts=np.zeros((3,21),np.float32)
        verts[:,:3]=rows;verts[:,3:6]=[.5,.5,1];verts[:,6:10]=1
        verts[:,10:12]=(rows[:,:2]+1)/2;verts[:,12:14]=verts[:,10:12]
        verts[:,14:18]=[1,.5,.5,1];verts[:,18:21]=[.5,.5,1]
        vertex_buffer(verts,[3,3,4,2,2,4,3])
        cases=[('normal',PBR+['USE_LIGHTMAP']),
               ('screen',PBR+['USE_LIGHTMAP','USE_SSR','USE_SSGI','USE_SPECULAR_AA']),
               ('pom',PBR+['USE_LIGHTMAP','USE_PARALLAXMAP']),
               ('sun',PBR+['USE_LIGHTMAP','USE_DSHADOWS']+SUN),
               ('specialized',PBR+['USE_LIGHTMAP','USE_NO_LOCAL_LIGHTS'])]
        w,h=96,64
        fb=fbo([tex2d(w,h) for _ in range(7)],tex2d(w,h,internal=0x88F0,fmt=0x84F9,kind=0x84FA))
        gl('glEnable',None,U)(0x0B71);gl('glDepthFunc',None,U)(0x0201)
        for name,defines in cases:
            pair=[]
            for enabled in (False,True):
                src=sources(dict(program='lightall',defines=defines+(['USE_BEVEL_NORMALS'] if enabled else [])))
                pair.append(compile_program([(0x8B31,src['vertex']),(0x8B30,src['fragment'])],name+str(enabled),attributes=ATTRS,outputs=OUTPUTS))
            def draw(prog,strength=0,data=atlas,detail=False):
                setup(prog)
                # Production static world normals are outward; use the fixture's
                # front face convention, independent of the engine's CW indices.
                gl('glUniform4f',None,I,F,F,F,F)(uloc(prog,'u_NormalScale'),1,1,-1,.03)
                if detail:
                    unit=I();gl('glGetUniformiv',None,U,I,P)(prog,uloc(prog,'u_NormalMap'),C.byref(unit))
                    gl('glActiveTexture',None,U)(0x84C0+unit.value)
                    tex2d(1,1,data=np.array([.5,.55,1,.575],np.float32))
                loc=uloc(prog,'u_BevelNormalMap')
                if loc>=0:
                    gl('glUniform1i',None,I,I)(loc,17)
                    gl('glActiveTexture',None,U)(0x84C0+17)
                    tex2d(64,64,data=data,linear=True)
                    gl('glUniform1f',None,I,F)(uloc(prog,'u_BevelStrength'),strength)
                return capture(prog,fb,w,h)
            off=draw(pair[0]);disabled=draw(pair[1]);on=draw(pair[1],1)
            neutral=draw(pair[1],1,np.full((64,64,4),128/255,np.float32))
            written=[0,1]+([2,3,4,5,6] if name=='screen' else [])
            for n in written:
                assert np.isfinite(on[0][n]).all(),(name,n,'nonfinite')
                assert np.max(np.abs(off[0][n]-disabled[0][n]))<2e-6,(name,n,'off differs')
                assert np.max(np.abs(off[0][n]-neutral[0][n]))<2e-6,(name,n,'neutral differs')
            assert np.array_equal(off[1],on[1]),(name,'depth changed')
            if name=='screen':
                detail=draw(pair[1],1,detail=True)
                assert np.max(np.abs(detail[0][2]-on[0][2]))>0.01,'material normal detail lost'
            delta=float(np.max(np.abs(off[0][0]-on[0][0])))
            assert delta>1e-4,(name,'effect invisible')
            # The CPU fixture's upper right is outside the chart and stays flat.
            assert np.max(np.abs(off[0][0][48:,72:]-on[0][0][48:,72:]))<2e-6,(name,'atlas bleed')
            print('PASS',name,'off/neutral/localized/depth; max color delta',delta,flush=True)
        assert gl('glGetError',U)()==0
    finally:
        SDL.SDL_GL_DeleteContext(ctx);SDL.SDL_DestroyWindow(window);SDL.SDL_Quit()


if __name__=='__main__':main()
