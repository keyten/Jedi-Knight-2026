// Fog-only source extraction. Included by tr_arealights.cpp to share the decoded
// texture mask cache. No scene dlights or surface-light lists are modified.
namespace {
struct fogEmitterContext_t {
    const trRefdef_t *scene;
    vec3_t view;
    int triangles;
    std::vector<dlight_t> lights;
    std::vector<const shader_t *> materials;
};
static fogEmitterContext_t *s_fogEmit = nullptr;
static bool s_fogEmitterReport = false;
static bool s_probeEmitterCollection = false;
static std::unordered_map<std::string,bool> s_probeReplaced;
static float FogEmitterDistance() { return s_probeEmitterCollection ? r_emitterProbeDistance->value : r_volumetricEmitterDistance->value; }
static int FogEmitterTriangleLimit() { return s_probeEmitterCollection ? r_emitterProbeMaxTriangles->integer : 32768; }
static std::unordered_map<std::string,bool> s_fogReplaced;

struct fogStaticEmitter_t {
    const shader_t *shader;
    int triangleStages;
    std::vector<dlight_t> lights;
};
static std::unordered_map<const msurface_t *, fogStaticEmitter_t> s_staticFogEmitters;
static size_t s_cachedFogLights;
static constexpr size_t MAX_CACHED_FOG_LIGHTS = 32768;

static bool FogEmitterFlag(cvar_t *cv, rendererCompare_t compare) {
    return s_probeEmitterCollection || (cv && cv->integer && !R_CompareOff(compare));
}
static bool FogAnimate() { return FogEmitterFlag(r_volumetricShaderAnimation, RC_VOLEMIT_SHADERANIMATION); }
static bool FogStages() { return FogEmitterFlag(r_volumetricShaderStages, RC_VOLEMIT_SHADERSTAGES); }
static bool FogCompiler() { return FogEmitterFlag(r_volumetricCompilerLights, RC_VOLEMIT_COMPILERLIGHTS); }
static bool FogAdditive() { return FogEmitterFlag(r_volumetricAdditiveLights, RC_VOLEMIT_ADDITIVELIGHTS); }
static bool FogStageEmits(const shaderStage_t *st) {
    if (!st || !st->active) return false;
    if (st->emissive || st->glow) return true;
    // Lighting-driven additive highlights are reflected light, not intrinsic
    // emission. Preserve the older fog classifier when collecting only fog.
    if(s_probeEmitterCollection && (st->rgbGen==CGEN_LIGHTING_DIFFUSE ||
        st->rgbGen==CGEN_LIGHTING_DIFFUSE_ENTITY || st->alphaGen==AGEN_LIGHTING_SPECULAR ||
        st->alphaGen==AGEN_LIGHTING_SPECULAR_STATIC)) return false;
    const textureBundle_t &b = st->bundle[0];
    const unsigned blend = st->stateBits & (GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS);
    return FogAdditive() && (blend == (GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE) ||
        blend == (GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE)) &&
        b.tcGen != TCGEN_ENVIRONMENT_MAPPED && b.tcGen != TCGEN_ENVIRONMENT_MAPPED_SP &&
        b.tcGen != TCGEN_ENVIRONMENT_MAPPED_SP_FP && !b.isLightmap;
}
static bool FogShaderHandled(const shader_t *sh) {
    if (sh && sh->remappedShader) sh = sh->remappedShader;
    if (!sh || sh->isSky || (sh->surfaceFlags & (SURF_SKY | SURF_NODRAW))) return false;
    if(s_probeEmitterCollection) {
        for(int i=0;i<MAX_SHADER_STAGES;++i) if(FogStageEmits(sh->stages[i])) return true;
        return sh->surfaceLight>0 || VectorLengthSquared(sh->surfaceLightColor)>0;
    }
    int count = 0;
    bool changing = sh->numDeforms > 0, additive = false;
    for (int i = 0; i < MAX_SHADER_STAGES; ++i) {
        const shaderStage_t *st = sh->stages[i];
        if (!FogStageEmits(st)) continue;
        ++count;
        const textureBundle_t &b = st->bundle[st->emissive && st->bundle[TB_EMISSIVEMAP].image[0] ? TB_EMISSIVEMAP : 0];
        changing |= st->rgbGen == CGEN_WAVEFORM || st->rgbGen == CGEN_ENTITY || st->rgbGen == CGEN_VERTEX ||
            st->rgbGen == CGEN_EXACT_VERTEX || st->rgbGen == CGEN_ONE_MINUS_VERTEX ||
            st->rgbGen == CGEN_ONE_MINUS_ENTITY || st->alphaGen == AGEN_WAVEFORM || b.numImageAnimations > 1 || b.numTexMods > 0;
        additive |= !st->emissive && !st->glow;
    }
    return (count && ((changing && FogAnimate()) || (count > 1 && FogStages()) || additive)) ||
        (FogCompiler() && (sh->surfaceLight > 0 || VectorLengthSquared(sh->surfaceLightColor) > 0));
}

static bool FogEmitterTimeIndependent(const shader_t *shader) {
    if (!FogAnimate()) return true;
    if (shader->numDeforms) return false;
    for (const shaderStage_t *stage : shader->stages) {
        if (!stage || !stage->active) continue;
        const textureBundle_t &bundle =
            stage->bundle[stage->emissive && stage->bundle[TB_EMISSIVEMAP].image[0] ? TB_EMISSIVEMAP : 0];
        if (stage->rgbGen == CGEN_WAVEFORM || stage->alphaGen == AGEN_WAVEFORM ||
            bundle.numImageAnimations > 1 || bundle.numTexMods > 0)
            return false;
    }
    return true;
}
static float FogWave(const waveForm_t &w, float time, float spatial = 0) {
    float phase = w.phase + time * w.frequency + spatial;
    float f = phase - floorf(phase), v = 0;
    switch (w.func) {
    case GF_SIN: v = sinf(phase * 2 * M_PI); break;
    case GF_SQUARE: v = f < .5f ? 1 : -1; break;
    case GF_TRIANGLE: v = f < .25f ? f * 4 : (f < .75f ? 2 - f * 4 : f * 4 - 4); break;
    case GF_SAWTOOTH: v = f; break;
    case GF_INVERSE_SAWTOOTH: v = 1 - f; break;
    case GF_NOISE: v = R_NoiseGet4f(0, 0, 0, (time + w.phase) * w.frequency); break;
    case GF_RAND: v = R_NoiseGet4f(0, 0, 0, floorf(phase)); break;
    default: break;
    }
    return w.base + w.amplitude * v;
}
static void FogUV(const textureBundle_t &b, const refEntity_t *ent, const float *position, float time, float *uv) {
    if (b.tcGen == TCGEN_VECTOR) {
        uv[0] = DotProduct(position, b.tcGenVectors[0]); uv[1] = DotProduct(position, b.tcGenVectors[1]);
    } else if (b.tcGen == TCGEN_IDENTITY) uv[0] = uv[1] = 0;
    for (int i = 0; i < b.numTexMods; ++i) {
        const texModInfo_t &m = b.texMods[i];
        float s = uv[0], t = uv[1];
        switch (m.type) {
        case TMOD_SCROLL: uv[0] += time * m.scroll[0]; uv[1] += time * m.scroll[1]; break;
        case TMOD_SCALE: uv[0] *= m.scale[0]; uv[1] *= m.scale[1]; break;
        case TMOD_TRANSFORM:
            uv[0] = s*m.matrix[0][0] + t*m.matrix[1][0] + m.translate[0];
            uv[1] = s*m.matrix[0][1] + t*m.matrix[1][1] + m.translate[1]; break;
        case TMOD_ROTATE: {
            const float a = -time * m.rotateSpeed * (M_PI / 180.0f), c = cosf(a), sn = sinf(a);
            uv[0] = (s-.5f)*c - (t-.5f)*sn + .5f; uv[1] = (s-.5f)*sn + (t-.5f)*c + .5f; break;
        }
        case TMOD_STRETCH: {
            const float w = FogWave(m.wave, time), scale = fabsf(w) > 1e-6f ? 1.0f/w : 1.0f;
            uv[0] = (s-.5f)*scale+.5f; uv[1] = (t-.5f)*scale+.5f; break;
        }
        case TMOD_TURBULENT: {
            const float phase = (m.wave.phase + time*m.wave.frequency)*2*M_PI;
            uv[0] += sinf((position[0]+position[2])*(2*M_PI/1024)+phase)*m.wave.amplitude;
            uv[1] += sinf(position[1]*(2*M_PI/1024)+phase)*m.wave.amplitude; break;
        }
        case TMOD_ENTITY_TRANSLATE:
            if (ent) { uv[0] += ent->shaderTexCoord[0]; uv[1] += ent->shaderTexCoord[1]; } break;
        default: break;
        }
    }
}
static void FogDeform(const shader_t *sh, srfVert_t &v, float time) {
    if (!FogAnimate()) return;
    for (int i = 0; i < sh->numDeforms; ++i) {
        const deformStage_t &d = sh->deforms[i];
        float amount = 0;
        switch (d.deformation) {
        case DEFORM_WAVE:
            amount = FogWave(d.deformationWave, time, (v.xyz[0]+v.xyz[1]+v.xyz[2])*d.deformationSpread);
            VectorMA(v.xyz, amount, v.normal, v.xyz); break;
        case DEFORM_BULGE: case DEFORM_BULGE_UNIFORM:
            amount = sinf(v.st[0]*d.bulgeWidth + time*d.bulgeSpeed)*d.bulgeHeight;
            VectorMA(v.xyz, amount, v.normal, v.xyz); break;
        case DEFORM_MOVE:
            VectorMA(v.xyz, FogWave(d.deformationWave,time), d.moveVector, v.xyz); break;
        default: break; // normal-only and camera-facing deforms do not define a stable emitting volume
        }
    }
}
static image_t *FogStageImage(const textureBundle_t &b, float time) {
    if (!b.image[0] || b.isVideoMap) return nullptr;
    int frame = 0;
    if (FogAnimate() && b.numImageAnimations > 1) {
        frame = Q_max(0, (int)floorf(time * b.imageAnimationSpeed));
        frame = b.oneShotAnimMap ? Q_min(frame, b.numImageAnimations-1) : frame % b.numImageAnimations;
    }
    return b.image[frame];
}
static float FogMaskSample(const imageMask_t *mask, const float *uv, float *rgb) {
    VectorSet(rgb, 1, 1, 1);
    if (!mask) return 1;
    const float u = mask->clamp ? Com_Clamp(0,1,uv[0]) : uv[0]-floorf(uv[0]);
    const float v = mask->clamp ? Com_Clamp(0,1,uv[1]) : uv[1]-floorf(uv[1]);
    const int x = Com_Clampi(0,mask->width-1,(int)(u*mask->width));
    const int y = Com_Clampi(0,mask->height-1,(int)(v*mask->height));
    VectorCopy(&mask->rgb[((size_t)y*mask->width+x)*3],rgb);
    return mask->alpha.empty() ? 1 : mask->alpha[(size_t)y*mask->width+x];
}
static void FogTint(const shaderStage_t *st, const refEntity_t *ent, const float *vertexColor, float time, float *color) {
    vec3_t scale = {1,1,1};
    if (st->emissive || st->emissivePhysical || st->emissiveProvenance != EMISSIVE_NONE)
        R_EmissiveStageCanonicalScale(st, scale);
    else if (r_pbrPhysical->integer) VectorSet(scale,r_pbrLegacyReference->value,r_pbrLegacyReference->value,r_pbrLegacyReference->value);
    for (int c=0;c<3;++c) {
        float tint = 1;
        switch (st->rgbGen) {
        case CGEN_CONST: tint = st->constantColor[c]; break;
        case CGEN_WAVEFORM: tint = Com_Clamp(0,1,FogWave(st->rgbWave,time)); break;
        case CGEN_ENTITY: case CGEN_LIGHTING_DIFFUSE_ENTITY: tint = ent ? ent->shaderRGBA[c]/255.0f : 1; break;
        case CGEN_ONE_MINUS_ENTITY: tint = ent ? 1-ent->shaderRGBA[c]/255.0f : 1; break;
        case CGEN_VERTEX: case CGEN_EXACT_VERTEX: case CGEN_VERTEX_LIT: case CGEN_EXACT_VERTEX_LIT: tint = vertexColor[c]; break;
        case CGEN_ONE_MINUS_VERTEX: tint = 1-vertexColor[c]; break;
        default: break;
        }
        color[c] *= scale[c]*Q_max(0.0f,tint);
    }
    float alpha = 1;
    if (st->alphaGen == AGEN_CONST) alpha = st->constantColor[3];
    else if (st->alphaGen == AGEN_ENTITY) alpha = ent ? ent->shaderRGBA[3]/255.0f : 1;
    else if (st->alphaGen == AGEN_VERTEX) alpha = vertexColor[3];
    else if (st->alphaGen == AGEN_WAVEFORM) alpha = Com_Clamp(0,1,FogWave(st->alphaWave,time));
    // Additive stages do not use alpha unless their source blend asks for it.
    if ((st->stateBits & GLS_SRCBLEND_BITS) == GLS_SRCBLEND_SRC_ALPHA)
        VectorScale(color,alpha,color);
}
static void FogTransform(srfVert_t &v,const refEntity_t *entity);
struct fogEmitterTri_t { srfVert_t v[3]; };
static void FogEmitterMesh(const shader_t *material, const std::vector<fogEmitterTri_t> &mesh,
    const refEntity_t *entity, std::vector<dlight_t> &out) {
    if (!s_fogEmit || !material || mesh.empty()) return;
    const shader_t *sh = material->remappedShader ? material->remappedShader : material;
    if (sh->isSky || (sh->surfaceFlags & (SURF_SKY|SURF_NODRAW))) return;
    float time = s_fogEmit->scene->floatTime - sh->timeOffset - (entity ? entity->shaderTime : 0);
    if (sh->clampTime && time >= sh->clampTime) time = sh->clampTime;
    if (!FogAnimate()) time = 0;
    // Coplanarity alone does not make one lamp. Keep disconnected pieces of
    // a model/surface separate, so a rectangle cannot bridge empty space
    // between fixtures. Connectivity is evaluated before entity transforms.
    std::vector<int> component(mesh.size());
    for(int i=0;i<(int)mesh.size();++i) component[i]=i;
    auto root=[&](int i) { while(component[i]!=i) { component[i]=component[component[i]]; i=component[i]; } return i; };
    std::map<std::array<int,3>,int> vertexOwner;
    for(int i=0;i<(int)mesh.size();++i) for(const auto &v:mesh[i].v) {
        const std::array<int,3> key={{(int)roundf(v.xyz[0]*2),(int)roundf(v.xyz[1]*2),(int)roundf(v.xyz[2]*2)}};
        auto added=vertexOwner.emplace(key,i);
        if(!added.second) component[root(i)]=root(added.first->second);
    }
    for(int i=0;i<(int)mesh.size();++i) component[i]=root(i);
    std::vector<const shaderStage_t *> stages;
    for (int i=0;i<MAX_SHADER_STAGES;++i) if (FogStageEmits(sh->stages[i])) {
        const shaderStage_t *st = sh->stages[i];
        if (!FogAnimate() && (st->rgbGen == CGEN_WAVEFORM || st->bundle[0].numImageAnimations > 1 || sh->numDeforms)) continue;
        stages.push_back(st); if (!FogStages()) break;
    }
    if (stages.empty() && FogCompiler() && (sh->surfaceLight > 0 || VectorLengthSquared(sh->surfaceLightColor)>0) && sh->stages[0]) stages.push_back(sh->stages[0]);
    for (const shaderStage_t *st : stages) {
        const textureBundle_t &bundle = st->bundle[st->emissive && st->bundle[TB_EMISSIVEMAP].image[0] ? TB_EMISSIVEMAP : 0];
        image_t *image = FogStageImage(bundle,time);
        if (!image) continue;
        const imageMask_t *mask = image == tr.whiteImage ? nullptr : R_ImageMask(image);
        if (!mask && image != tr.whiteImage) continue;
        // World-space oriented subgroups prevent an entire bent tube becoming
        // one flat, incorrectly oriented rectangle. Input sampling is bounded.
        struct group_t { vec3_t power = {}, normal = {}; float area = 0; std::vector<std::array<float,3>> points; };
        std::map<std::array<int,5>,group_t> groups;
        for (const fogEmitterTri_t &input : mesh) {
            if (++s_fogEmit->triangles > FogEmitterTriangleLimit()) break;
            srfVert_t v[3] = {input.v[0],input.v[1],input.v[2]};
            for (int k=0;k<3;++k) { FogDeform(sh,v[k],time); FogTransform(v[k],entity); }
            vec3_t a,b,n,expected;
            VectorSubtract(v[1].xyz,v[0].xyz,a); VectorSubtract(v[2].xyz,v[0].xyz,b); CrossProduct(a,b,n);
            const float area = .5f*VectorNormalize(n); if (area <= 1e-5f) continue;
            VectorAdd(v[0].normal,v[1].normal,expected); VectorAdd(expected,v[2].normal,expected);
            if (DotProduct(n,expected)<0) VectorNegate(n,n);
            const float plane = DotProduct(n,v[0].xyz);
            std::array<int,5> key = {{component[&input-mesh.data()],(int)roundf(n[0]*16),(int)roundf(n[1]*16),(int)roundf(n[2]*16),(int)roundf(plane*.125f)}};
            group_t &g = groups[key];
            // 8x8 deterministic area samples on each triangle. Sampling the
            // transformed UV at the sample handles nonlinear tcMod turbulence.
            for (int y=0;y<8;++y) for (int x=0;x<8;++x) {
                const float u=sqrtf((x+.5f)/8), w=(y+.5f)/8;
                const float weights[3]={1-u,u*(1-w),u*w};
                vec3_t p={0,0,0},local={0,0,0},rgb; vec2_t uv={0,0}; vec4_t tint={0,0,0,0};
                for(int k=0;k<3;++k) {
                    VectorMA(p,weights[k],v[k].xyz,p);
                    VectorMA(local,weights[k],input.v[k].xyz,local);
                    for(int c=0;c<2;++c) uv[c]+=weights[k]*v[k].st[c];
                    for(int c=0;c<4;++c) tint[c]+=weights[k]*v[k].vertexColors[0][c];
                }
                FogUV(bundle,entity,local,time,uv);
                const float textureAlpha=FogMaskSample(mask,uv,rgb);
                if((st->stateBits & GLS_SRCBLEND_BITS)==GLS_SRCBLEND_SRC_ALPHA) VectorScale(rgb,textureAlpha,rgb);
                FogTint(st,entity,tint,time,rgb);
                if (FogCompiler()) {
                    const float scale=sh->surfaceLight>0 ? sh->surfaceLight*(s_probeEmitterCollection ? r_emitterProbeCompilerScale->value : r_volumetricCompilerScale->value) : 1;
                    const bool authoredColor=VectorLengthSquared(sh->surfaceLightColor)>0;
                    for(int c=0;c<3;++c) rgb[c]*=scale*(authoredColor ? sh->surfaceLightColor[c] : 1);
                }
                const float weight=area/64;
                for(int c=0;c<3;++c) if (!std::isfinite(rgb[c]) || rgb[c]<0) rgb[c]=0;
                if (0.2126f*rgb[0]+0.7152f*rgb[1]+0.0722f*rgb[2]<1e-5f) continue;
                VectorMA(g.power,weight,rgb,g.power); VectorMA(g.normal,weight,n,g.normal); g.area+=weight;
                if (g.points.size()<4096) g.points.push_back({{p[0],p[1],p[2]}});
            }
        }
        for (auto &entry : groups) {
            group_t &g=entry.second; if (g.points.size()<3 || g.area<=0 || VectorNormalize(g.normal)<1e-5f) continue;
            std::vector<const float *> points; for (const auto &p:g.points) points.push_back(p.data());
            Rend2LightRecon::Core::Emission::Rectangle rect;
            Rend2LightRecon::Core::Emission::FitRectangle(points,g.normal,.5f,rect);
            const float rectArea=4*rect.halfWidth*rect.halfHeight; if(rectArea<1e-4f) continue;
            dlight_t light={}; VectorMA(rect.center,.25f,g.normal,light.origin);
            VectorCopy(rect.right,light.areaRight); VectorCopy(rect.up,light.areaUp);
            light.halfWidth=Q_max(.5f,rect.halfWidth); light.halfHeight=Q_max(.5f,rect.halfHeight);
            light.areaHalfDiagonal=sqrtf(light.halfWidth*light.halfWidth+light.halfHeight*light.halfHeight);
            VectorScale(g.power,1.0f/rectArea,light.color);
            // Use the scene area-light range contract, including the extent
            // floor and physical-unit cutoff. A tiny dim mask must not fade
            // out inside its own fixture just because its average is low.
            mapAreaLight_t source={}; source.type=DLIGHT_RECT;
            source.halfWidth=light.halfWidth; source.halfHeight=light.halfHeight;
            source.intensity=1; source.physical=st->emissivePhysical;
            VectorCopy(light.color,source.color);
            const float range=Q_min(FogEmitterDistance(),R_AreaLightDefaultRange(&source));
            light.radius=range+light.areaHalfDiagonal; light.areaType=DLIGHT_RECT;
            light.areaFlags=sh->cullType==CT_TWO_SIDED ? AREALIGHT_TWO_SIDED : 0;
            light.areaId=light.areaShadowSlot=light.areaDynamicShadowSlot=light.spotShadowSlot=-1;
            light.noShadow=qtrue; out.push_back(light); s_fogEmit->materials.push_back(sh);
        }
    }
}
static bool FogSurfaceNear(const srfBspSurface_t *bsp, const refEntity_t *entity) {
    if (!bsp || !bsp->verts || !bsp->indexes || bsp->numVerts<3) return false;
    vec3_t mn,mx,center; ClearBounds(mn,mx);
    for(int k=0;k<bsp->numVerts;++k) AddPointToBounds(bsp->verts[k].xyz,mn,mx);
    for(int c=0;c<3;++c) center[c]=(mn[c]+mx[c])*.5f;
    if (entity) { vec3_t p; VectorCopy(entity->origin,p); for(int k=0;k<3;++k) VectorMA(p,center[k],entity->axis[k],p); VectorCopy(p,center); }
    return Distance(center,s_fogEmit->view) <= FogEmitterDistance() + Distance(mn,mx)*.5f;
}
static void FogTransform(srfVert_t &v,const refEntity_t *entity) {
    if (!entity) return;
    vec3_t p,n; VectorCopy(entity->origin,p); VectorClear(n);
    for(int k=0;k<3;++k) {
        // Entity axes already contain the draw scale (including Ghoul2).
        VectorMA(p,v.xyz[k],entity->axis[k],p);
        const float axisSquared=VectorLengthSquared(entity->axis[k]);
        if(axisSquared>1e-12f) VectorMA(n,v.normal[k]/axisSquared,entity->axis[k],n);
    }
    VectorCopy(p,v.xyz); VectorNormalize(n); VectorCopy(n,v.normal);
}
static void FogBsp(const msurface_t *surface,const refEntity_t *entity,bool patch) {
    if (!surface || !surface->data || !surface->shader) return;
    const surfaceType_t type=*surface->data;
    if (type!=SF_FACE && type!=SF_TRIANGLES && !(patch && type==SF_GRID)) return;
    const shader_t *sh=entity && entity->customShader ? R_GetShaderByHandle(entity->customShader) : surface->shader;
    if (sh->remappedShader) sh=sh->remappedShader;
    const srfBspSurface_t *bsp=(const srfBspSurface_t *)surface->data;
    if (!FogSurfaceNear(bsp,entity)) return;

    fogEmitterContext_t &context = *s_fogEmit;
    const shader_t *material = sh->remappedShader ? sh->remappedShader : sh;
    bool cacheable = !entity && !s_probeEmitterCollection;
    if (cacheable) {
        auto cached = s_staticFogEmitters.find(surface);
        if (cached != s_staticFogEmitters.end() && cached->second.shader != material) {
            s_cachedFogLights -= cached->second.lights.size();
            s_staticFogEmitters.erase(cached);
            cached = s_staticFogEmitters.end();
        }
        if (cached != s_staticFogEmitters.end()) {
            const fogStaticEmitter_t &entry = cached->second;
            const int triangleBudget = FogEmitterTriangleLimit() - context.triangles;
            if (entry.triangleStages <= triangleBudget) {
                context.triangles += entry.triangleStages;
                context.lights.insert(context.lights.end(), entry.lights.begin(), entry.lights.end());
                context.materials.insert(context.materials.end(), entry.lights.size(), material);
                return;
            }
            // Keep the original traversal for a surface cut short by the budget.
            cacheable = false;
        } else {
            cacheable = FogEmitterTimeIndependent(material);
        }
    }

    const size_t firstLight = context.lights.size();
    const int firstTriangle = context.triangles;
    std::vector<fogEmitterTri_t> mesh;
    for(int i=0;i+2<bsp->numIndexes && mesh.size()<8192;i+=3) {
        fogEmitterTri_t t; bool valid=true;
        for(int k=0;k<3;++k) {
            const unsigned index=bsp->indexes[i+k]; if(index>=(unsigned)bsp->numVerts) {valid=false;break;}
            t.v[k]=bsp->verts[index];
        }
        if(valid) mesh.push_back(t);
    }
    FogEmitterMesh(sh,mesh,entity,context.lights);
    const size_t addedLights = context.lights.size() - firstLight;
    if (cacheable && context.triangles <= FogEmitterTriangleLimit() &&
        addedLights <= MAX_CACHED_FOG_LIGHTS - s_cachedFogLights) {
        fogStaticEmitter_t entry = {material, context.triangles - firstTriangle, {}};
        entry.lights.assign(context.lights.begin() + firstLight, context.lights.end());
        s_staticFogEmitters.emplace(surface, std::move(entry));
        s_cachedFogLights += addedLights;
    }
}
static const shader_t *FogModelShader(const refEntity_t &e,const mdvSurface_t &s) {
    if(e.customShader) return R_GetShaderByHandle(e.customShader);
    if(e.customSkin>0 && e.customSkin<tr.numSkins) {
        const skin_t *skin=R_GetSkinByHandle(e.customSkin);
        for(int k=0;k<skin->numSurfaces;++k) if(!strcmp(skin->surfaces[k]->name,s.name)) return skin->surfaces[k]->shader;
        return tr.defaultShader;
    }
    return s.numShaderIndexes>0 ? tr.shaders[s.shaderIndexes[Com_Clampi(0,s.numShaderIndexes-1,e.skinNum%s.numShaderIndexes)]] : tr.defaultShader;
}
static void FogModel(trRefEntity_t *ent,int entityNum) {
    const refEntity_t &e=ent->e;
    if(e.reType != RT_MODEL || (e.renderfx & (RF_FIRST_PERSON|RF_DEPTHHACK))) return;
    model_t *model=R_GetModelByHandle(e.hModel);
    // Inline brush vertices can be in map coordinates with entity origin zero.
    // Their transformed surface bounds are tested by FogBsp, below.
    if((!model || model->type!=MOD_BRUSH) &&
        Distance(e.origin,s_fogEmit->view)>FogEmitterDistance()+Q_max(e.radius,128.0f)) return;
    // Ordinary game entities may carry a non-null but empty Ghoul2 container.
    if(e.ghoul2 && FogEmitterFlag(r_volumetricModelLights,RC_VOLEMIT_MODELLIGHTS) &&
        R_GhoulEmitterLights(ent,entityNum,s_fogEmit->lights)) return;
    if(!model) return;
    if(model->type==MOD_BRUSH) {
        if(!FogEmitterFlag(r_volumetricBrushLights,RC_VOLEMIT_BRUSHLIGHTS)) return;
        const bmodel_t *b=model->data.bmodel; world_t *w=R_GetWorld(b->worldIndex); if(!w) return;
        for(int s=0;s<b->numSurfaces;++s) FogBsp(w->surfaces+b->firstSurface+s,&e,true);
    } else if(model->type==MOD_MESH && FogEmitterFlag(r_volumetricModelLights,RC_VOLEMIT_MODELLIGHTS)) {
        const mdvModel_t *m=model->data.mdv[0]; if(!m) return;
        const int frame=Com_Clampi(0,m->numFrames-1,e.frame), old=Com_Clampi(0,m->numFrames-1,e.oldframe);
        const float backlerp=Com_Clamp(0,1,e.backlerp);
        for(int s=0;s<m->numSurfaces;++s) {
            const mdvSurface_t &surface=m->surfaces[s]; const shader_t *sh=FogModelShader(e,surface);
            bool emits=false; for(int j=0;j<MAX_SHADER_STAGES;++j) emits |= FogStageEmits(sh->stages[j]);
            if(!emits && !(FogCompiler() && (sh->surfaceLight>0 || VectorLengthSquared(sh->surfaceLightColor)>0))) continue;
            std::vector<fogEmitterTri_t> mesh;
            for(int i=0;i+2<surface.numIndexes && mesh.size()<8192;i+=3) {
                fogEmitterTri_t t={}; bool valid=true;
                for(int k=0;k<3;++k) {
                    int n=surface.indexes[i+k]; if(n<0 || n>=surface.numVerts) {valid=false;break;}
                    const mdvVertex_t &v=surface.verts[frame*surface.numVerts+n], &ov=surface.verts[old*surface.numVerts+n];
                    for(int c=0;c<3;++c) { t.v[k].xyz[c]=v.xyz[c]*(1-backlerp)+ov.xyz[c]*backlerp; t.v[k].normal[c]=v.normal[c]*(1-backlerp)+ov.normal[c]*backlerp; }
                    VectorCopy2(surface.st[n].st,t.v[k].st); VectorSet4(t.v[k].vertexColors[0],1,1,1,1);
                }
                if(valid) mesh.push_back(t);
            }
            FogEmitterMesh(sh,mesh,&e,s_fogEmit->lights);
        }
    }
}
} // namespace

static void R_ClearFogEmitterCache(void) {
    s_staticFogEmitters.clear();
    s_cachedFogLights = 0;
}

// Used by the Ghoul2 collector after skinning the actual enabled surfaces.
bool R_VolumetricEmitterShader(const shader_t *shader) {
    if (!shader) return false;
    if (shader->remappedShader) shader=shader->remappedShader;
    for (int i=0;i<MAX_SHADER_STAGES;++i) if (FogStageEmits(shader->stages[i])) return true;
    return FogCompiler() && (shader->surfaceLight>0 || VectorLengthSquared(shader->surfaceLightColor)>0);
}
void R_VolumetricEmitterMesh(const shader_t *shader,const srfVert_t *vertices,int numVerts,
    const int *indexes,int numIndexes,const refEntity_t *entity,std::vector<dlight_t> &out) {
    if(!s_fogEmit) return;
    std::vector<fogEmitterTri_t> mesh;
    for(int i=0;i+2<numIndexes && mesh.size()<8192;i+=3) {
        fogEmitterTri_t t; bool valid=true;
        for(int k=0;k<3;++k) {
            const int index=indexes[i+k];
            if(index<0 || index>=numVerts) {valid=false;break;}
            t.v[k]=vertices[index];
        }
        if(valid) mesh.push_back(t);
    }
    FogEmitterMesh(shader,mesh,entity,out);
}
qboolean R_VolumetricLegacyEmitter(const dlight_t *light) {
    if(!FogAnimate() && !FogStages() && !FogCompiler() && !FogAdditive()) return qtrue;
    if(light->areaId<0 || light->areaId>=(int)s_al.lights.size()) return qtrue;
    const mapAreaLight_t &l=s_al.lights[light->areaId];
    if(!l.automatic) return qtrue;
    // Do not register shader variants while the backend builds its constants.
    return s_fogReplaced.count(l.name) ? qfalse : qtrue;
}
int R_VolumetricEmitterLights(const trRefdef_t *scene,const vec3_t viewOrigin,dlight_t *lights,int capacity) {
    if(!s_probeEmitterCollection) s_fogReplaced.clear();
    if(!scene || !tr.world || capacity<=0) return 0;
    const bool models=FogEmitterFlag(r_volumetricModelLights,RC_VOLEMIT_MODELLIGHTS);
    const bool brushes=FogEmitterFlag(r_volumetricBrushLights,RC_VOLEMIT_BRUSHLIGHTS);
    const bool patches=FogEmitterFlag(r_volumetricPatchLights,RC_VOLEMIT_PATCHLIGHTS);
    if(!FogAnimate() && !FogStages() && !FogCompiler() && !FogAdditive() && !models && !brushes && !patches) return 0;
    if (!s_probeEmitterCollection) {
        // Static surfaces still depend on the live extraction and lighting controls.
        const std::array<float, 10> settings = {
            float(FogAnimate()), float(FogStages()), float(FogCompiler()), float(FogAdditive()),
            FogEmitterDistance(), r_volumetricCompilerScale->value, float(r_pbrPhysical->integer),
            r_pbrLegacyReference->value, R_PBRPhysicalToScene(), R_PBRMetersPerWorldUnit()
        };
        static std::array<float, 10> cachedSettings;
        if (cachedSettings != settings) {
            R_ClearFogEmitterCache();
            cachedSettings = settings;
        }
    }
    fogEmitterContext_t context; context.scene=scene; context.triangles=0; VectorCopy(viewOrigin,context.view); s_fogEmit=&context;
    const bmodel_t &world=tr.world->bmodels[0];
    for(int s=0;s<world.numSurfaces && context.triangles<FogEmitterTriangleLimit();++s) {
        const msurface_t *surface=tr.world->surfaces+world.firstSurface+s;
        if(!surface->data || !surface->shader) continue;
        const shader_t *sh=surface->shader->remappedShader ? surface->shader->remappedShader : surface->shader;
        if(FogShaderHandled(sh) || (patches && *surface->data==SF_GRID)) FogBsp(surface,nullptr,patches);
    }
    if(models || brushes) for(int i=0;i<scene->num_entities && context.triangles<FogEmitterTriangleLimit();++i) FogModel(scene->entities+i,i);
    auto score=[&](const dlight_t &l) {
        const float energy=s_probeEmitterCollection ? 4*l.halfWidth*l.halfHeight*(.2126f*l.color[0]+.7152f*l.color[1]+.0722f*l.color[2]) : VectorLengthSquared(l.color);
        return energy/Q_max(1.0f,DistanceSquared(l.origin,viewOrigin));
    };
    std::vector<int> selected;
    for(int i=0;i<(int)context.lights.size();++i) selected.push_back(i);
    std::stable_sort(selected.begin(),selected.end(),[&](int a,int b){return score(context.lights[a])>score(context.lights[b]);});
    const int n=Q_min(capacity,Q_min((int)context.lights.size(),(s_probeEmitterCollection ? r_emitterProbeMaxLights->integer : r_volumetricEmitterMaxLights->integer)));
    for(int i=0;i<n;++i) { lights[i]=context.lights[selected[i]]; if(s_probeEmitterCollection) s_probeReplaced[context.materials[selected[i]]->name]=true; else s_fogReplaced[context.materials[selected[i]]->name]=true; }
    if(s_fogEmitterReport) {
        ri.Printf(PRINT_ALL,"Fog emitters: %d candidates, %d selected, %d triangle-stages\n",(int)context.lights.size(),n,context.triangles);
        for(int i=0;i<Q_min(n,16);++i) {
            const dlight_t &l=lights[i]; vec3_t normal; CrossProduct(l.areaRight,l.areaUp,normal);
            ri.Printf(PRINT_ALL,"  %s: xyz %.1f %.1f %.1f, normal %.2f %.2f %.2f, area %.1f, radiance %.4f %.4f %.4f, range %.1f\n",
                context.materials[selected[i]]->name,l.origin[0],l.origin[1],l.origin[2],normal[0],normal[1],normal[2],
                4*l.halfWidth*l.halfHeight,l.color[0],l.color[1],l.color[2],l.radius-l.areaHalfDiagonal);
        }
        s_fogEmitterReport=false;
    }
    s_fogEmit=nullptr; return n;
}
