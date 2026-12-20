"""Offscreen GPU microbenchmark. Positions are front surfaces of three proxy bodies."""
import time

import moderngl as gl
import numpy as np

from . import bake_grid as bg


def projection(center, axis, width, far, eye=None):
    # Positive axial z. OpenGL NDC depth is [-1,1].
    x = bg.unit(np.cross([0., 0., 1.] if abs(axis[2]) < .99 else [1., 0., 0.], axis))
    y = np.cross(axis, x)
    view = np.eye(4)
    view[:3, :3] = [x, y, axis]
    view[:3, 3] = -view[:3, :3] @ (center if eye is None else eye)
    clip = np.diag([1/width, 1/width, 1/far, 1.])
    if eye is not None:
        clip[2] = [0, 0, (far+1)/(far-1), -2*far/(far-1)]
        clip[3] = [0, 0, 1, 0]
    return clip @ view


def body():
    # Orthographic camera facing +Y. Curved head, torso and legs, one sample per pixel.
    z, x = np.mgrid[-36:37, -12:13]
    parts = []
    for cx, cz, rx, rz in [(0, 27, 7, 8), (0, 6, 11, 17), (-5, -20, 4, 16), (5, -20, 4, 16)]:
        parts.append(1-((x-cx)/rx)**2-((z-cz)/rz)**2)
    depth = np.max(parts, axis=0)
    k = depth > 0
    return np.column_stack([x[k], -7*np.sqrt(depth[k]), z[k]])


def door(center, axis, offset, distance=45):
    # A sliding rectangular blocker in front of the actors, separate from stock BSP.
    x = bg.unit(np.cross([0., 0., 1.], axis))
    y = np.cross(axis, x)
    q = center-axis*distance+offset*y
    vertices = np.array([q+i*x+j*y for i, j in [(-80, -100), (80, -100), (80, 0), (-80, 0)]])
    return vertices[[0, 1, 2, 0, 2, 3]].reshape(2, 3, 3)


class Depth:
    def __init__(self, triangles, size, n):
        self.ctx = ctx = gl.create_standalone_context()
        self.depth = ctx.depth_texture((size, size))
        self.depth.compare_func = ""
        self.fb = ctx.framebuffer(depth_attachment=self.depth)
        self.draw = ctx.program(vertex_shader="""#version 330
            uniform mat4 m;
            in vec3 p;
            void main(){ gl_Position=m*vec4(p,1.0); }
            """, fragment_shader="#version 330\nvoid main(){}")
        self.world = ctx.simple_vertex_array(self.draw, ctx.buffer(triangles.astype("f").tobytes()), "p")
        self.mover = ctx.buffer(reserve=72)
        self.dynamic = ctx.simple_vertex_array(self.draw, self.mover, "p")
        self.points = ctx.texture((n, 1), 3, dtype="f4")
        self.out = ctx.simple_framebuffer((n, 1), components=1, dtype="f4")
        self.sample = ctx.program(vertex_shader="""#version 330
            void main(){gl_Position=vec4(gl_VertexID==1?3:-1,gl_VertexID==2?3:-1,0,1);}
            """, fragment_shader="""#version 330
            uniform sampler2D points, shadow;
            uniform mat4 m;
            uniform vec3 axis, eye;
            uniform bool spot;
            out float value;
            void main(){
                vec3 p=texelFetch(points,ivec2(gl_FragCoord.xy),0).xyz;
                vec4 q=m*vec4(p+0.2*(spot?normalize(eye-p):-axis),1);
                vec3 uv=q.xyz/q.w*0.5+0.5;
                value=-1;
                if(q.w>0 && all(lessThan(abs(q.xyz),vec3(q.w))))
                    value=step(uv.z,texelFetch(shadow,ivec2(uv.xy*textureSize(shadow,0)),0).r);
            }""")
        self.vao = ctx.vertex_array(self.sample, [])
        self.sample["shadow"] = 1
        self.samples = []

    def run(self, m, p, axis, eye, blocker):
        ctx = self.ctx
        mat = m.T.astype("f").tobytes()
        self.draw["m"].write(mat)
        self.sample["m"].write(mat)
        self.sample["spot"] = eye is not None
        self.sample["axis"] = tuple(axis)
        self.sample["eye"] = tuple(np.zeros(3) if eye is None else eye)
        self.points.write(p.astype("f").tobytes())
        self.mover.write(blocker.astype("f").tobytes())
        depth, lookup = ctx.query(time=True), ctx.query(time=True)
        start = time.perf_counter_ns()
        with depth:
            self.fb.use()
            ctx.enable(gl.DEPTH_TEST)
            self.fb.clear(depth=1)
            self.world.render()
            self.dynamic.render()
        mid = time.perf_counter_ns()
        with lookup:
            self.out.use()
            ctx.disable(gl.DEPTH_TEST)
            self.points.use(0)
            self.depth.use(1)
            self.vao.render(vertices=3)
        end = time.perf_counter_ns()
        result = np.frombuffer(self.out.read(components=1, dtype="f4"), "f")
        self.samples.append([mid-start, end-mid, depth.elapsed, lookup.elapsed])
        return result


def measure(oracle, reader, direct, cookies, target):
    center = np.array(target, float)
    sun = direct["environment"]["directional"]
    if sun:
        axis = -bg.unit(np.array(sun["toEmitter"]))
        eye = None
        width, far = 72., 16384.
        power = sun["directNormalLux"]
    else:
        lamp = direct["sources"][0]
        e = lamp["emitter"]
        eye = np.array(e["center"], float)
        axis = bg.unit(np.array(e["direction"]))
        width, far = np.tan(np.arccos(e["cosOuter"])), lamp["rangeWorld"]
        power = e["peakCandela"]*direct["worldUnitsPerMeter"]**2
    mesh = oracle.g.tri[~oracle.g.sky[:-1]]
    pixels = body()
    n = len(pixels)
    gpu = Depth(mesh, 1024, n*3)
    # Pairs are vertical pixel neighbors on the same body, never scanline wraps.
    coords = {(x, z): i for i, (x, _, z) in enumerate(pixels)}
    lo, hi = np.array([(i, coords[x, z+1]) for (x, z), i in coords.items() if (x, z+1) in coords]).T
    rows, times, missing, splits = [], [], 0, []
    contact, straddles = [], 0
    # Last frame moves the door to within a quarter unit of the nearest sample.
    nearest = np.min(pixels @ axis)-abs(axis[0])*24+8*axis[0]+6*axis[1]
    for frame in range(17):
        origins = center+np.array([[-24, 0, 0], [0, 0, 0], [24, 0, 0]])+[frame-8, 6, 0]
        p = np.vstack([o+pixels for o in origins])
        distance = 45 if frame < 16 else .25-nearest
        blocker = door(center, axis, (frame-8)*6 if frame < 16 else 0, distance)
        contact.append(float(np.min((p-center)@axis)+distance))
        # Trace the actual moving triangles together with the map.
        trace = bg.EmbreeScene()
        geometry = np.concatenate([oracle.g.tri, blocker]).astype("f")
        keep = bg.TriangleMesh(trace, geometry)
        if sun:
            rays = np.broadcast_to(-axis, p.shape)
            # 64 disk rays, including occlusion from the moving door.
            u = bg.unit(np.cross(-axis, [1, 0, 0]))
            v = np.cross(-axis, u)
            i = np.arange(64)+.5
            r = np.sqrt(i/64)*np.tan(np.radians(sun["diameterDegrees"]*.5))
            dirs = bg.unit(-axis+np.outer(r*np.cos(i*2.39996323), u)+np.outer(r*np.sin(i*2.39996323), v))
            hit = trace.run(np.repeat(p, 64, 0).astype("f"), np.tile(dirs, (len(p), 1)).astype("f"))
            sky = np.r_[oracle.g.sky[:-1], False, False, False]
            ref = sky[hit].reshape(-1, 64).mean(1)
            gain = np.ones(len(p))
            color = np.array(sun["colorY1"])
        else:
            rays = bg.unit(eye-p)
            dist = np.linalg.norm(eye-p, axis=1)
            t = trace.run(p.astype("f"), rays.astype("f"), query="DISTANCE")
            ref = (t >= dist-.25).astype(float)
            gain = bg.cone(e, -rays, cookies)[:, 0]*(dist < far)/(dist**2+max(e["radius"], 8)**2)
            color = np.array(lamp["colorY1"])
        for vis in ref.reshape(3, n):
            straddles += int(abs(vis[pixels[:, 2]>23].mean()-vis[pixels[:, 2]<-23].mean()) > .5)
        m = projection(center, axis, width, far, eye)
        dynamic = gpu.run(m, p, axis, eye, blocker)
        if sun:
            outer = gpu.run(projection(center, axis, width*4, far), p, axis, eye, blocker)
            splits.append(float(np.mean(abs(dynamic-outer))))
            dynamic = dynamic+(outer-dynamic)*np.clip((frame-6)/4, 0, 1)
        start = time.perf_counter_ns()
        values = [reader.sample(o) for o in origins]
        elapsed = time.perf_counter_ns()-start
        samples = [[reader.sample(o+[0, 0, dz]) for dz in (-25, 25)] for o in origins]
        times.append([elapsed/1e6, (time.perf_counter_ns()-start)/1e6])
        sh = np.full(len(p), np.nan)
        separate = sh.copy()
        for j, value in enumerate(values):
            if value is None:
                missing += 1
                continue
            k = slice(j*n, (j+1)*n)
            # Face the source to isolate shadow error from normal variation.
            sh[k] = np.maximum(0, (bg.basis(rays[k])@value[:27].reshape(9, 3))[:, 1])*np.pi/(power*color[1])
            heights = [value[27] if v is None else v[27] for v in samples[j]]
            separate[k] = np.interp(pixels[:, 2], [-25, 0, 25], [heights[0], value[27], heights[1]])*gain[k]
        rows.append([ref*gain, sh, separate, np.where(dynamic < 0, sh, dynamic*gain)])
    data = np.array(rows)
    scale = np.max(data[:, 0])
    if not scale:
        raise ValueError("no reference signal")
    data /= scale
    mask = np.isfinite(data).all(1)
    def gradients(a):
        image = a.reshape(17, 3, n)
        return image[:, :, hi]-image[:, :, lo]
    truth = gradients(data[:, 0])
    boundary = abs(truth) > .1
    metrics = {}
    for i, label in enumerate(("adaptive", "visibility", "depth"), 1):
        error = data[:, i]-data[:, 0]
        edges = gradients(data[:, i])
        metrics[label] = dict(mae=float(np.mean(abs(error[mask]))),
                              leaks=float(np.mean(np.maximum(error[mask], 0))),
                              temporal=float(np.mean(abs(np.diff(error, axis=0)[mask[1:] & mask[:-1]]))),
                              edgeError=float(np.nanmean(abs(edges-truth)[boundary])) if boundary.any() else None)
    return dict(minAxialGap=min(contact), headFeet=straddles,
                renderer=gpu.ctx.info["GL_RENDERER"], pixels=len(p), frames=len(data),
                edges=int(boundary.sum()), valid=int(mask.sum()), unsupportedActors=missing, metrics=metrics,
                depthBytes=1024**2*4, cascadeDelta=max(splits, default=None),
                medianMs=(np.median(gpu.samples[2:], axis=0)/1e6).tolist(),
                readerMs=np.median(times, axis=0).tolist())
