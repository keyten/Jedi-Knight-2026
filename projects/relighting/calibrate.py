"""Single-emitter GPU comparison. Uses the production LTC integral on a neutral receiver."""
import ctypes as C
import numpy as np

from tools.rend2 import test_clouds_gl as gpu
from .review import native, pack_lights, shade
from .pipeline import lamp, save, WORK

W,H = 128,64


def program():
    src = gpu.read("lightall")
    def part(start,end):
        i = src.index(start)
        return src[i:src.index(end,i)]
    vertex = """#version 430
    void main(){
        gl_Position=vec4((gl_VertexID==1)?3:-1,(gl_VertexID==2)?3:-1,0,1);
    }"""
    fragment = """#version 430
    uniform sampler2D u_LtcAmplitudeMap;
    uniform sampler2D samples;
    uniform int lineMode;
    out vec4 out_Color;
    """ + part("#define LTC_LUT_SIZE","#if") + part("vec3 LtcIntegrateEdgeVec","vec3 LtcTransformSpec") + """
    float evaluate(vec3 p) {
        vec3 right=vec3(1,0,0),up=vec3(0,-1,0),toReceiver=p;
        bool twoSided=lineMode==1;
        if(twoSided){
            vec3 n=p-right*dot(p,right);
            up=cross(normalize(n),right);
        } else if(p.z>=0.) return 0.;
        vec3 R=right*32., U=up*(twoSided?4.:12.), c=-p;
        vec3 closest=right*clamp(dot(p,right),-32.,32.)+up*clamp(dot(p,up),-length(U),length(U));
        float d2=dot(p-closest,p-closest)/(300.*300.);
        float window=clamp(1.-d2*d2,0.,1.);
        return window*window*LtcQuadFormFactor(mat3(1),c-R-U,c-R+U,c+R+U,c+R-U,twoSided);
    }
    void main(){out_Color=vec4(evaluate(texelFetch(samples,ivec2(gl_FragCoord.xy),0).xyz));}
    """
    return gpu.compile_program([(gpu.GL_VERTEX,vertex),(gpu.GL_FRAGMENT,fragment)],"LTC reference",("out_Color",))


def compare():
    gl,I,U = gpu.gl,gpu.I,gpu.U
    vao = U()
    gl("glGenVertexArrays",None,I,C.POINTER(U))(1,C.byref(vao))
    gl("glBindVertexArray",None,U)(vao)
    shader = program()
    gl("glUseProgram",None,U)(shader)
    lut = (gpu.GLSL.parent/"tr_ltc_data.h").read_text().split("ltcTable2[")[1].split("{")[1].split("}")[0]
    table = np.fromstring(lut.rstrip().rstrip(","),sep=",",dtype=np.float32).reshape(64,64,4)
    rng = np.random.default_rng(713)
    pos = rng.uniform([-130,-80,-320],[130,80,25],(H*W,3)).astype("f")
    pos[:6] = [[0,0,-1],[0,0,-40],[0,0,-200],[0,0,-299],[0,0,-302],[0,0,40]]
    normal = np.zeros_like(pos)
    normal[:,2] = 1
    out = gpu.tex2d(W,H)
    fb = gpu.fbo([out])
    tex = gpu.tex2d(W,H,data=np.column_stack([pos,np.ones(len(pos))]))
    amp = gpu.tex2d(64,64,internal=gpu.RGBA16F,data=table,linear=True)
    report = {}
    for mode,g in enumerate([dict(type="rect",center=[0,0,0],direction=[0,0,-1],right=[1,0,0],size=[64,24]),
                             dict(type="line",start=[-32,0,0],end=[32,0,0],radius=4)]):
        gpu.bind(0,amp)
        gpu.bind(1,tex)
        for name,value in [("lineMode",mode),("u_LtcAmplitudeMap",0),("samples",1)]:
            gl("glUniform1i",None,I,I)(gpu.uloc(shader,name),value)
        gpu.draw(fb,0,0,W,H)
        ref = gpu.read2d(out,W,H)[:,:,0].ravel()
        # Unit radiance through the real JSON adapter.
        flux = (2*np.pi*64*4 if mode else 64*24)/512
        light = lamp("test","manual",g,[1,1,1],flux,dict(range=300))
        packed = pack_lights(dict(lights=[light]),"direct")
        actual = shade(native(),packed,np.zeros(1,np.int32),pos,normal,0)[:,2,0]
        error = abs(ref-actual)
        report[g["type"]] = dict(samples=len(ref),peak=float(ref.max()),meanAbsolute=float(error.mean()),
                                  maxAbsolute=float(error.max()),gpu=ref[:6],offline=actual[:6])
        print(g["type"],report[g["type"]])
        if not np.isfinite(error).all() or ref.max()<.5 or error.max()>.002 or error.mean()>.00002:
            raise ValueError("GPU agreement failed")
    save(WORK/"calibration.json",report)


if __name__=="__main__":
    s = gpu.SDL
    if s.SDL_Init(32):
        raise RuntimeError(s.SDL_GetError())
    for attr,val in ((17,4),(18,3),(21,1)):
        s.SDL_GL_SetAttribute(attr,val)
    window = s.SDL_CreateWindow(b"LTC test",0,0,32,32,10)
    context = s.SDL_GL_CreateContext(window)
    if not context:
        raise RuntimeError(s.SDL_GetError())
    try:
        compare()
    finally:
        s.SDL_GL_DeleteContext(context)
        s.SDL_DestroyWindow(window)
        s.SDL_Quit()
