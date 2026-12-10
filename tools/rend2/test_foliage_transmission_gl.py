"""Real GL pixel checks for thin-sheet sunlight, material maps and grass occlusion."""
import ctypes as C
import struct
import test_foliage_gl as t
from lightrecon_regression import common_header
from test_foliage_sss_gl import check_pixels


def main():
    window, ctx = t.context(b'Foliage transmission')
    try:
        vao=t.U();t.gl('glGenVertexArrays',None,t.I,t.P)(1,C.byref(vao));t.gl('glBindVertexArray',None,t.U)(vao)
        target=t.U();t.gl('glGenTextures',None,t.I,t.P)(1,C.byref(target));t.gl('glBindTexture',None,t.U,t.U)(t.TEX2D,target)
        t.gl('glTexImage2D',None,t.U,t.I,t.I,t.I,t.I,t.I,t.U,t.U,t.P)(t.TEX2D,0,t.RGBA32F,1,1,0,t.RGBA,t.FLOAT,None)
        fb=t.U();t.gl('glGenFramebuffers',None,t.I,t.P)(1,C.byref(fb));t.gl('glBindFramebuffer',None,t.U,t.U)(t.FB,fb)
        t.gl('glFramebufferTexture2D',None,t.U,t.U,t.U,t.U,t.I)(t.FB,0x8CE0,t.TEX2D,target,0)
        assert t.gl('glCheckFramebufferStatus',t.U,t.U)(t.FB)==0x8CD5
        t.gl('glViewport',None,t.I,t.I,t.I,t.I)(0,0,1,1)
        def texture2d(unit,rgba):
            t.gl('glActiveTexture',None,t.U)(0x84C0+unit)
            tex=t.U();t.gl('glGenTextures',None,t.I,t.P)(1,C.byref(tex));t.gl('glBindTexture',None,t.U,t.U)(t.TEX2D,tex)
            data=(t.F*4)(*rgba)
            t.gl('glTexImage2D',None,t.U,t.I,t.I,t.I,t.I,t.I,t.U,t.U,t.P)(t.TEX2D,0,t.RGBA32F,1,1,0,t.RGBA,t.FLOAT,data)
            for p in (0x2800,0x2801):t.gl('glTexParameteri',None,t.U,t.U,t.I)(t.TEX2D,p,0x2600)
        texture2d(0,(.2,.8,.1,.75))
        fragment=common_header([])+t.stage('foliage_transmission','fragment')+t.stage('surface_sprites','fragment')
        def draw(enabled=1,source=1,blocked=False,mask=None,light=(0,0,-1),depth=1,baked=(0,0,0),legacy=False,missing_near=False,before_casters=False,uncovered=False,ambient=0,view=(0,0,1),filtered=False,solid_blocked=False,solid_layers=None):
            def configure(prog):
                # Three identity shadow matrices and the real std140 Lights prefix.
                data=bytearray(272);eye=[1 if i%5==0 else 0 for i in range(16)]
                for offset in (0,64,128):struct.pack_into('16f',data,offset,*eye)
                if missing_near: struct.pack_into('f',data,48,10.0)
                for offset in (0,64,128):
                    if before_casters: struct.pack_into('f',data,offset+56,-10.0)
                    if uncovered: struct.pack_into('f',data,offset+48,10.0)
                struct.pack_into('4f',data,192,10,20,40,34)
                index=t.gl('glGetUniformBlockIndex',t.U,t.U,C.c_char_p)(prog,b'Lights')
                assert index!=0xffffffff
                buf=t.U();t.gl('glGenBuffers',None,t.I,t.P)(1,C.byref(buf));t.gl('glBindBuffer',None,t.U,t.U)(t.UNIFORM_BUFFER,buf)
                raw=C.create_string_buffer(bytes(data));t.gl('glBufferData',None,t.U,C.c_ssize_t,t.P,t.U)(t.UNIFORM_BUFFER,len(data),raw,t.STATIC_DRAW)
                t.gl('glUniformBlockBinding',None,t.U,t.U,t.U)(prog,index,0);t.gl('glBindBufferBase',None,t.U,t.U,t.U)(t.UNIFORM_BUFFER,0,buf)
                t.gl('glActiveTexture',None,t.U)(0x84C1);tex=t.U();t.gl('glGenTextures',None,t.I,t.P)(1,C.byref(tex));t.gl('glBindTexture',None,t.U,t.U)(0x8C1A,tex)
                values=(t.F*12)(*([0 if blocked else 1]*12))
                t.gl('glTexImage3D',None,t.U,t.I,t.I,t.I,t.I,t.I,t.I,t.U,t.U,t.P)(0x8C1A,0,0x8CAC,2,2,3,0,0x1902,t.FLOAT,values)
                for p in (0x2800,0x2801):t.gl('glTexParameteri',None,t.U,t.U,t.I)(0x8C1A,p,0x2600)
                if legacy:
                    t.gl('glTexParameteri',None,t.U,t.U,t.I)(0x8C1A,0x884C,0x884E)
                    t.gl('glTexParameteri',None,t.U,t.U,t.I)(0x8C1A,0x884D,0x0203)
                if filtered:
                    t.gl('glActiveTexture',None,t.U)(0x84C0+33)
                    solid=t.U();t.gl('glGenTextures',None,t.I,t.P)(1,C.byref(solid));t.gl('glBindTexture',None,t.U,t.U)(0x8C1A,solid)
                    solid_values=(t.F*12)(*([v for v in solid_layers for _ in range(4)] if solid_layers is not None else [0 if solid_blocked else 1]*12))
                    t.gl('glTexImage3D',None,t.U,t.I,t.I,t.I,t.I,t.I,t.I,t.U,t.U,t.P)(0x8C1A,0,0x8CAC,2,2,3,0,0x1902,t.FLOAT,solid_values)
                    for p in (0x2800,0x2801):t.gl('glTexParameteri',None,t.U,t.U,t.I)(0x8C1A,p,0x2600)
                    loc=t.gl('glGetUniformLocation',t.I,t.U,C.c_char_p)(prog,b'u_FoliageOpaqueShadowMap');t.gl('glUniform1i',None,t.I,t.I)(loc,33)
                    loc=t.gl('glGetUniformLocation',t.I,t.U,C.c_char_p)(prog,b'u_FoliageShadowTransmission');t.gl('glUniform1f',None,t.I,t.F)(loc,.3)
                texture2d(2,mask or (1,1,1,1))
                loc=t.gl('glGetUniformLocation',t.I,t.U,C.c_char_p)(prog,b'u_FoliageTransmissionMap');t.gl('glUniform1i',None,t.I,t.I)(loc,2)
            shader=fragment.replace('#version 150 core', '#version 150 core\n#define TRANSMISSION_LEGACY_SHADOW') if legacy else fragment
            if filtered: shader=shader.replace('#version 150 core', '#version 150 core\n#define USE_FOLIAGE_SHADOW_TRANSMISSION')
            return check_pixels(shader,dict(u_FoliageSSS=(0,),u_FoliageTransmission=(enabled,1 if mask else 0,.65,ambient),
                u_FoliageTransmissionSun=(source,source,source,1),testLight=light,testColor=baked,testDepth=(depth,),testView=view),configure)
        off=draw(enabled=0);lit=draw()
        assert off[:3]==(0,0,0) and all(x>0 for x in lit[:3]),(off,lit)
        assert lit[1]>lit[0]>lit[2]>0,lit
        assert draw(blocked=True)[:3]==(0,0,0)
        assert draw(source=0)[:3]==(0,0,0)
        assert draw(depth=100)[:3]==(0,0,0)
        assert draw(light=(0,0,1))[:3]==(0,0,0)
        assert draw(mask=(1,.2,0,0))[:3]==(0,0,0)
        colour=draw(mask=(1,.2,0,1));assert colour[0]>colour[1]>0 and colour[2]==0,colour
        assert draw(source=2)[1]>lit[1]*1.99
        assert lit[3]==off[3]==.75
        assert draw(missing_near=True)[1]>0
        assert draw(before_casters=True,blocked=True)[1]>0
        assert draw(uncovered=True)[:3]==(0,0,0)
        assert 0 < draw(depth=38)[1] < lit[1]
        assert draw(legacy=True)[1]>0
        assert draw(legacy=True,blocked=True)[:3]==(0,0,0)
        # Swap the source/view hemispheres: a thin sheet transmits in both directions.
        reverse=draw(light=(0,0,1),view=(0,0,-1))
        assert all(abs(lit[i]-reverse[i])<1e-6 for i in range(4))
        a=draw(view=(1,0,.0001));b=draw(view=(1,0,-.0001))
        assert max(abs(a[i]-b[i]) for i in range(3))<.001,(a,b)
        base=draw(enabled=0,source=0,baked=(.2,.3,.1))
        ambient=draw(enabled=0,source=0,baked=(.2,.3,.1),ambient=1)
        assert ambient[0]>base[0] and ambient[1]>base[1],(base,ambient)
        assert draw(enabled=0,source=0,ambient=1)[:3]==(0,0,0)
        opaque=draw(enabled=0,source=0,baked=(.2,.3,.1),ambient=1,mask=(1,1,1,0))
        assert max(abs(opaque[i]-base[i]) for i in range(4))<1e-6
        canopy=draw(blocked=True,filtered=True)
        assert 0 < canopy[1] < lit[1]
        assert draw(blocked=True,filtered=True,solid_blocked=True)[:3]==(0,0,0)
        assert draw(source=0,blocked=True,filtered=True)[:3]==(0,0,0)
        assert draw(blocked=True,filtered=True,depth=1,solid_layers=(0,1,0))[:3]==(0,0,0)
        assert draw(blocked=True,filtered=True,depth=15,solid_layers=(0,1,0))[1]>0
        assert draw(blocked=True,filtered=True,depth=30,solid_layers=(0,1,0))[:3]==(0,0,0)
        assert draw(blocked=True,filtered=True,missing_near=True)[1]>0
        assert draw(blocked=True,filtered=True,uncovered=True)[:3]==(0,0,0)
        assert ambient[3]==lit[3]==.75
        print('PASS: reciprocal two-sided leaf; continuous grazing response; ambient budget/darkness/opaque veins; filtered canopy with solid blockers; alpha unchanged')
        print('PASS: source independent of baked colour; aligned front light suppressed; blocked sun/zero source/outside coverage zero; mask colour and opaque veins; source scaling; silhouette alpha unchanged')
        # Exercise the actual model normal-side code on two triangles with
        # opposite winding but one continuous authored normal field.
        production=t.stage('lightall','fragment')
        begin=production.index('#if defined(USE_SILHOUETTE_POM)\n\t// the base surface normal')
        end=production.index('#endif',begin)+len('#endif')
        side=production[begin:end]
        vs='''#version 150 core
out vec4 var_Normal;
void main(){
 vec2 p[6]=vec2[6](vec2(-1,-1),vec2(1,-1),vec2(-1,1),vec2(-1,1),vec2(1,1),vec2(1,-1));
 gl_Position=vec4(p[gl_VertexID],0,1);var_Normal=vec4(p[gl_VertexID].x * 0.0002,0,1,0);
}'''
        fs=common_header([])+t.stage('foliage_transmission','fragment')+'''
in vec4 var_Normal;
uniform vec4 u_NormalScale;
out vec4 out_Color;
void main(){vec3 E=vec3(1,0,0);
'''+side+'''
out_Color=vec4(normalize(vertexNormal)*.5+.5,1);
}'''
        prog=t.compile_program([(t.GL_VERTEX,vs),(t.GL_FRAGMENT,fs)],'production leaf normal side',('out_Color',))
        t.gl('glUseProgram',None,t.U)(prog)
        t.gl('glActiveTexture',None,t.U)(0x84C0);t.gl('glBindTexture',None,t.U,t.U)(t.TEX2D,target)
        t.gl('glTexImage2D',None,t.U,t.I,t.I,t.I,t.I,t.I,t.U,t.U,t.P)(t.TEX2D,0,t.RGBA32F,2,1,0,t.RGBA,t.FLOAT,None)
        t.gl('glFramebufferTexture2D',None,t.U,t.U,t.U,t.U,t.I)(t.FB,0x8CE0,t.TEX2D,target,0)
        assert t.gl('glCheckFramebufferStatus',t.U,t.U)(t.FB)==0x8CD5
        for cap in (0x0B44,0x0C11,0x0B71):t.gl('glDisable',None,t.U)(cap)
        t.gl('glViewport',None,t.I,t.I,t.I,t.I)(0,0,2,1)
        scale_loc=t.gl('glGetUniformLocation',t.I,t.U,C.c_char_p)(prog,b'u_NormalScale')
        loc=t.gl('glGetUniformLocation',t.I,t.U,C.c_char_p)(prog,b'u_FoliageTransmission')
        for portal in (1,-1):
            t.gl('glUniform4f',None,t.I,t.F,t.F,t.F,t.F)(scale_loc,1,1,portal,0)
            for direct,ambient in [(0,0),(1,0),(0,1)]:
                t.gl('glUniform4f',None,t.I,t.F,t.F,t.F,t.F)(loc,direct,0,.65,ambient)
                t.gl('glDrawArrays',None,t.U,t.I,t.I)(4,0,6)
                pixels=(t.F*8)();t.gl('glReadPixels',None,t.I,t.I,t.I,t.I,t.U,t.U,t.P)(0,0,2,1,t.RGBA,t.FLOAT,pixels)
                delta=max(abs(pixels[i]-pixels[i+4]) for i in range(3))
                assert delta<.001 if direct or ambient else delta>.99,(portal,direct,ambient,tuple(pixels))
                if direct or ambient:
                    assert pixels[2]>.999 and pixels[6]>.999,(portal,direct,ambient,tuple(pixels))
        t.gl('glDeleteProgram',None,t.U)(prog)
        print('PASS: production foliage normals stay continuous across N.V=0 and triangle winding, including portal winding; disabled path retained')
        assert t.gl('glGetError',t.U)()==0
    finally:
        t.SDL.SDL_GL_DeleteContext(ctx);t.SDL.SDL_DestroyWindow(window);t.SDL.SDL_Quit()


if __name__=='__main__':main()
