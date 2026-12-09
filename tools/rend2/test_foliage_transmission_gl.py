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
        def draw(enabled=1,source=1,blocked=False,mask=None,light=(0,0,-1),depth=1,baked=(0,0,0),legacy=False,missing_near=False,before_casters=False,uncovered=False):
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
                texture2d(2,mask or (1,1,1,1))
                loc=t.gl('glGetUniformLocation',t.I,t.U,C.c_char_p)(prog,b'u_FoliageTransmissionMap');t.gl('glUniform1i',None,t.I,t.I)(loc,2)
            shader=fragment.replace('#version 150 core', '#version 150 core\n#define TRANSMISSION_LEGACY_SHADOW') if legacy else fragment
            return check_pixels(shader,dict(u_FoliageSSS=(0,),u_FoliageTransmission=(enabled,1 if mask else 0,.65,0),
                u_FoliageTransmissionSun=(source,source,source,1),testLight=light,testColor=baked,testDepth=(depth,)),configure)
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
        print('PASS: source independent of baked colour; rear hemisphere only; blocked sun/zero source/outside coverage zero; mask colour and opaque veins; source scaling; silhouette alpha unchanged')
        assert t.gl('glGetError',t.U)()==0
    finally:
        t.SDL.SDL_GL_DeleteContext(ctx);t.SDL.SDL_DestroyWindow(window);t.SDL.SDL_Quit()


if __name__=='__main__':main()
