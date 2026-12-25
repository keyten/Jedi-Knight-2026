// Fog-only source extraction. Included by tr_arealights.cpp to share the decoded
// texture mask cache. No scene dlights or surface-light lists are modified.
namespace {
struct fogStageWork_t;
struct fogEmitterTri_t { srfVert_t v[3]; };
struct fogEmitterContext_t {
    const trRefdef_t *scene;
    vec3_t view;
    int triangles;
    size_t preparedMaskSamples = 0;
    size_t preparedPositions = 0;
    size_t fogStage = 0, probeStage = 0, reusedTriangles = 0, reusedStages = 0, mismatches = 0;
    size_t posedMaskTriangles = 0;
    bool reference = false;
    bool mixed = false;
    bool defer = false;
    bool nearOnly = false;            // lamps owned by the light field (tr_lightfield.h)
    const float *fixedTime = nullptr; // shader time of a light field bake
    std::vector<fogStageWork_t> deferred;
    // posed meshes of the deferred stages (stable addresses)
    std::list<std::pair<std::vector<fogEmitterTri_t>, std::vector<int>>> posed;
    std::vector<dlight_t> lights;
    std::vector<const shader_t *> materials;
};
static fogEmitterContext_t *s_fogEmit = nullptr;
static bool s_fogEmitterReport = false;
static bool s_probeEmitterCollection = false;
static const char *s_probeMaterials[256];
static std::unordered_map<std::string,bool> s_probeReplaced;
static float FogEmitterDistance() { return s_probeEmitterCollection ? r_emitterProbeDistance->value : r_volumetricEmitterDistance->value; }
static int FogEmitterTriangleLimit() { return s_probeEmitterCollection ? r_emitterProbeMaxTriangles->integer : 32768; }
static std::unordered_map<std::string,bool> s_fogReplaced;

using fogEmitterImages_t = std::array<const image_t *, MAX_SHADER_STAGES>;
struct fogStaticEmitterFrame_t {
    fogEmitterImages_t images;
    int triangleStages;
    std::vector<dlight_t> lights;
};
struct fogStaticEmitter_t {
    const shader_t *shader;
    std::vector<fogStaticEmitterFrame_t> frames;
};
static std::unordered_map<const msurface_t *, fogStaticEmitter_t> s_staticFogEmitters;
static size_t s_cachedFogLights;
static size_t s_cachedFogFrames;
// Model probes include a different set of stages and use a separate
// compiler scale. Never reuse their radiance for fog or vice versa.
static decltype(s_staticFogEmitters) s_staticProbeEmitters;
static size_t s_cachedProbeLights;
static size_t s_cachedProbeFrames;
static constexpr size_t MAX_CACHED_FOG_FRAMES = 32768;
static constexpr size_t MAX_FOG_FRAMES_PER_SURFACE = 8;
static constexpr size_t MAX_CACHED_FOG_LIGHTS = 32768;

static bool FogEmitterFlag(cvar_t *cv, rendererCompare_t compare) {
    return s_probeEmitterCollection || (cv && cv->integer && !R_CompareOff(compare));
}
static bool FogAnimate() { return FogEmitterFlag(r_volumetricShaderAnimation, RC_VOLEMIT_SHADERANIMATION); }
static bool FogStages() { return FogEmitterFlag(r_volumetricShaderStages, RC_VOLEMIT_SHADERSTAGES); }
static bool FogCompiler() { return FogEmitterFlag(r_volumetricCompilerLights, RC_VOLEMIT_COMPILERLIGHTS); }
static bool FogAdditive() { return FogEmitterFlag(r_volumetricAdditiveLights, RC_VOLEMIT_ADDITIVELIGHTS); }
static bool FogMixedMaterials() { return s_fogEmit && s_fogEmit->mixed; }
static bool FogModelEnabled() {
    return FogMixedMaterials() ? R_FogMixGeometry(FogGeometryModel) :
        FogEmitterFlag(r_volumetricModelLights, RC_VOLEMIT_MODELLIGHTS);
}
static bool FogBrushEnabled() {
    return FogMixedMaterials() ? R_FogMixGeometry(FogGeometryBrush) :
        FogEmitterFlag(r_volumetricBrushLights, RC_VOLEMIT_BRUSHLIGHTS);
}
static shaderStage_t s_fogCompilerStage;

static FogInput FogMixedStageInput(const shaderStage_t *st) {
    if (st == &s_fogCompilerStage) return FogInputSurfaceLight;
    if (!st || !st->active) return FogInputCount;
    if (st->emissiveProvenance == EMISSIVE_EXPLICIT_PHYSICAL ||
        (st->emissive && !st->glow)) return FogInputEmissive;
    if (st->glow) return FogInputGlow;
    if (st->rgbGen == CGEN_LIGHTING_DIFFUSE || st->rgbGen == CGEN_LIGHTING_DIFFUSE_ENTITY ||
        st->alphaGen == AGEN_LIGHTING_SPECULAR || st->alphaGen == AGEN_LIGHTING_SPECULAR_STATIC)
        return FogInputCount;
    const auto &bundle = st->bundle[0];
    const unsigned blend = st->stateBits & (GLS_SRCBLEND_BITS | GLS_DSTBLEND_BITS);
    if ((blend == (GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE) ||
         blend == (GLS_SRCBLEND_SRC_ALPHA | GLS_DSTBLEND_ONE)) &&
        bundle.tcGen != TCGEN_ENVIRONMENT_MAPPED && bundle.tcGen != TCGEN_ENVIRONMENT_MAPPED_SP &&
        bundle.tcGen != TCGEN_ENVIRONMENT_MAPPED_SP_FP && !bundle.isLightmap)
        return FogInputAdditive;
    return FogInputCount;
}
static bool FogMixedCompiler(const shader_t *sh) {
    return R_FogMixRequestedGain(FogInputSurfaceLight) > 0 && sh->surfaceLight > 0;
}
static bool FogStageEmits(const shaderStage_t *st) {
    if (FogMixedMaterials()) {
        const auto input = FogMixedStageInput(st);
        return input != FogInputCount && R_FogMixRequestedGain(input) > 0;
    }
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
    if (FogMixedMaterials()) {
        for (const auto *stage : sh->stages) if (FogStageEmits(stage)) return true;
        return FogMixedCompiler(sh);
    }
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

static const textureBundle_t &FogEmitterBundle(const shaderStage_t *stage) {
    return stage->bundle[stage->emissive && stage->bundle[TB_EMISSIVEMAP].image[0] ? TB_EMISSIVEMAP : 0];
}

struct fogEmitterStages_t {
    std::array<const shaderStage_t *, MAX_SHADER_STAGES + 1> stages;
    int count = 0;
};

static fogEmitterStages_t FogEmitterStages(const shader_t *sh) {
    fogEmitterStages_t result{};
    if (!sh || sh->isSky || (sh->surfaceFlags & (SURF_SKY | SURF_NODRAW))) return result;
    const bool mixed = FogMixedMaterials();
    bool selected[FogInputCount] = {};
    for (const shaderStage_t *stage : sh->stages) {
        if (!FogStageEmits(stage)) continue;
        if (!mixed && !FogAnimate() && (stage->rgbGen == CGEN_WAVEFORM ||
            stage->bundle[0].numImageAnimations > 1 || sh->numDeforms)) continue;
        if (mixed) {
            const auto input = FogMixedStageInput(stage);
            if (selected[input] && !FogStages()) continue;
            selected[input] = true;
        }
        result.stages[result.count++] = stage;
        if (!mixed && !FogStages()) break;
    }
    if (mixed && FogMixedCompiler(sh)) {
        s_fogCompilerStage.bundle[0].image[0] = tr.whiteImage;
        result.stages[result.count++] = &s_fogCompilerStage;
    }
    if (!mixed && !result.count && FogCompiler() &&
        (sh->surfaceLight > 0 || VectorLengthSquared(sh->surfaceLightColor) > 0) && sh->stages[0])
        result.stages[result.count++] = sh->stages[0];
    return result;
}

static bool FogEmitterTimeIndependent(const shader_t *shader, const fogEmitterStages_t &stages,
    bool keyByImage = false) {
    if (!FogAnimate()) return true;
    if (shader->numDeforms) return false;
    for (int i = 0; i < stages.count; ++i) {
        const shaderStage_t *stage = stages.stages[i];
        const textureBundle_t &bundle = FogEmitterBundle(stage);
        if (stage->rgbGen == CGEN_WAVEFORM || stage->alphaGen == AGEN_WAVEFORM ||
            (!keyByImage && bundle.numImageAnimations > 1))
            return false;
        for (int mod = 0; mod < bundle.numTexMods; ++mod) {
            switch (bundle.texMods[mod].type) {
            case TMOD_SCROLL: case TMOD_ROTATE: case TMOD_STRETCH: case TMOD_TURBULENT:
                return false;
            default:
                break;
            }
        }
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
using fogEmitterUVParams_t = std::array<std::array<float,2>,TR_MAX_TEXMODS>;

static fogEmitterUVParams_t FogEmitterUVParams(const textureBundle_t &bundle, float time) {
    fogEmitterUVParams_t params{};
    for (int i=0;i<bundle.numTexMods;++i) {
        const texModInfo_t &m=bundle.texMods[i];
        switch (m.type) {
        case TMOD_SCROLL:
            params[i]={{time*m.scroll[0],time*m.scroll[1]}};
            break;
        case TMOD_ROTATE: {
            const float angle=-time*m.rotateSpeed*(M_PI/180.0f);
            params[i]={{cosf(angle),sinf(angle)}};
            break;
        }
        case TMOD_STRETCH: {
            const float wave=FogWave(m.wave,time);
            params[i][0]=fabsf(wave)>1e-6f ? 1.0f/wave : 1.0f;
            break;
        }
        case TMOD_TURBULENT:
            params[i][0]=(m.wave.phase+time*m.wave.frequency)*2*M_PI;
            break;
        default:
            break;
        }
    }
    return params;
}

static void FogUV(const textureBundle_t &b, const fogEmitterUVParams_t &params,
    const refEntity_t *ent, const float *position, float *uv) {
    if (b.tcGen == TCGEN_VECTOR) {
        uv[0] = DotProduct(position, b.tcGenVectors[0]); uv[1] = DotProduct(position, b.tcGenVectors[1]);
    } else if (b.tcGen == TCGEN_IDENTITY) uv[0] = uv[1] = 0;
    for (int i = 0; i < b.numTexMods; ++i) {
        const texModInfo_t &m = b.texMods[i];
        float s = uv[0], t = uv[1];
        switch (m.type) {
        case TMOD_SCROLL: uv[0] += params[i][0]; uv[1] += params[i][1]; break;
        case TMOD_SCALE: uv[0] *= m.scale[0]; uv[1] *= m.scale[1]; break;
        case TMOD_TRANSFORM:
            uv[0] = s*m.matrix[0][0] + t*m.matrix[1][0] + m.translate[0];
            uv[1] = s*m.matrix[0][1] + t*m.matrix[1][1] + m.translate[1]; break;
        case TMOD_ROTATE: {
            const float c=params[i][0], sn=params[i][1];
            uv[0] = (s-.5f)*c - (t-.5f)*sn + .5f; uv[1] = (s-.5f)*sn + (t-.5f)*c + .5f; break;
        }
        case TMOD_STRETCH: {
            const float scale=params[i][0];
            uv[0] = (s-.5f)*scale+.5f; uv[1] = (t-.5f)*scale+.5f; break;
        }
        case TMOD_TURBULENT: {
            const float phase=params[i][0];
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
struct fogTint_t {
    vec3_t scale = {1,1,1};
    vec3_t rgb = {1,1,1};
    float alpha = 1;
    bool vertexRgb = false;
    bool inverseVertexRgb = false;
    bool vertexAlpha = false;
    bool alphaBlend = false;
};

static fogTint_t FogTint(const shaderStage_t *st, const refEntity_t *ent, float time) {
    fogTint_t tint;
    if (st->emissive || st->emissivePhysical || st->emissiveProvenance != EMISSIVE_NONE)
        R_EmissiveStageCanonicalScale(st, tint.scale);
    else if (r_pbrPhysical->integer)
        VectorSet(tint.scale,r_pbrLegacyReference->value,r_pbrLegacyReference->value,r_pbrLegacyReference->value);
    switch (st->rgbGen) {
    case CGEN_CONST: VectorCopy(st->constantColor,tint.rgb); break;
    case CGEN_WAVEFORM: {
        const float wave = Com_Clamp(0,1,FogWave(st->rgbWave,time));
        VectorSet(tint.rgb,wave,wave,wave);
        break;
    }
    case CGEN_ENTITY: case CGEN_LIGHTING_DIFFUSE_ENTITY:
        if (ent) for (int c=0;c<3;++c) tint.rgb[c]=ent->shaderRGBA[c]/255.0f;
        break;
    case CGEN_ONE_MINUS_ENTITY:
        if (ent) for (int c=0;c<3;++c) tint.rgb[c]=1-ent->shaderRGBA[c]/255.0f;
        break;
    case CGEN_VERTEX: case CGEN_EXACT_VERTEX: case CGEN_VERTEX_LIT: case CGEN_EXACT_VERTEX_LIT:
        tint.vertexRgb=true;
        break;
    case CGEN_ONE_MINUS_VERTEX:
        tint.vertexRgb=tint.inverseVertexRgb=true;
        break;
    default:
        break;
    }
    tint.alphaBlend = (st->stateBits & GLS_SRCBLEND_BITS) == GLS_SRCBLEND_SRC_ALPHA;
    if (tint.alphaBlend) {
        if (st->alphaGen == AGEN_CONST) tint.alpha=st->constantColor[3];
        else if (st->alphaGen == AGEN_ENTITY && ent) tint.alpha=ent->shaderRGBA[3]/255.0f;
        else if (st->alphaGen == AGEN_VERTEX) tint.vertexAlpha=true;
        else if (st->alphaGen == AGEN_WAVEFORM) tint.alpha=Com_Clamp(0,1,FogWave(st->alphaWave,time));
    }
    if (!tint.vertexRgb)
        for (int c=0;c<3;++c) tint.rgb[c] = tint.scale[c]*Q_max(0.0f,tint.rgb[c]);
    return tint;
}

static void FogTransform(srfVert_t &v,const refEntity_t *entity);
static std::vector<int> FogEmitterComponents(const std::vector<fogEmitterTri_t> &mesh) {
    // Coplanarity alone does not make one lamp. Keep disconnected pieces of
    // a model/surface separate, so a rectangle cannot bridge empty space
    // between fixtures. Connectivity is evaluated before entity transforms.
    std::vector<int> component(mesh.size());
    for(int i=0;i<(int)mesh.size();++i) component[i]=i;
    auto root=[&](int i) { while(component[i]!=i) { component[i]=component[component[i]]; i=component[i]; } return i; };
    struct hash_t {
        size_t operator()(const std::array<int,3> &k) const {
            return size_t(unsigned(k[0])*73856093u^unsigned(k[1])*19349663u^unsigned(k[2])*83492791u);
        }
    };
    std::unordered_map<std::array<int,3>,int,hash_t> vertexOwner;
    vertexOwner.reserve(mesh.size()*2);
    for(int i=0;i<(int)mesh.size();++i) for(const auto &v:mesh[i].v) {
        const std::array<int,3> key={{(int)roundf(v.xyz[0]*2),(int)roundf(v.xyz[1]*2),(int)roundf(v.xyz[2]*2)}};
        auto added=vertexOwner.emplace(key,i);
        if(!added.second) component[root(i)]=root(added.first->second);
    }
    for(int i=0;i<(int)mesh.size();++i) component[i]=root(i);
    return component;
}

struct fogEmitterMaskSample_t {
    std::array<float,4> rgba;
    unsigned char index;
};

struct fogEmitterCachedMask_t {
    const shaderStage_t *stage;
    const image_t *image;
    std::vector<unsigned> offsets;
    std::vector<fogEmitterMaskSample_t> samples;
};
using fogEmitterMasks_t = std::vector<fogEmitterCachedMask_t>;
static size_t s_cachedFogMaskBytes;
static constexpr size_t MAX_CACHED_FOG_MASK_BYTES = 32 * 1024 * 1024;
static constexpr size_t FOG_MASK_SAMPLES_PER_VIEW = 64 * 1024;

using fogEmitterPositions_t = std::vector<std::array<float,3>>;
static size_t s_cachedFogPositionBytes;
static constexpr size_t MAX_FOG_POSITION_BYTES = 12 * 1024 * 1024;
static constexpr size_t FOG_POSITIONS_PER_VIEW = 8192;

struct fogBspEmitterMesh_t {
    vec3_t center;
    float radius;
    std::vector<fogEmitterTri_t> triangles;
    std::vector<int> components;
    fogEmitterMasks_t masks;
    fogEmitterPositions_t samplePositions;
};
static std::unordered_map<const msurface_t *, fogBspEmitterMesh_t> s_fogBspMeshes;
static size_t s_cachedFogTriangles;
// Keep the lazy geometry cache bounded on large maps.
static constexpr size_t MAX_CACHED_FOG_TRIANGLES = 32768;
static constexpr size_t MAX_CACHED_FOG_SURFACES = 32768;

static const std::array<std::array<float,3>,64> &FogSampleWeights() {
    static const auto weights = [] {
        std::array<std::array<float,3>,64> result{};
        for (int y=0;y<8;++y) for (int x=0;x<8;++x) {
            const float u=sqrtf((x+.5f)/8), w=(y+.5f)/8;
            result[y*8+x] = {{1-u,u*(1-w),u*w}};
        }
        return result;
    }();
    return weights;
}

static std::array<float,4> FogEmitterMaskSample(const fogEmitterTri_t &tri,
    const imageMask_t *mask, const textureBundle_t &bundle, const fogEmitterUVParams_t &params,
    const refEntity_t *entity, bool localPosition, size_t index) {
    std::array<float,4> rgba = {{1,1,1,1}};
    if (!mask) return rgba;

    const auto &weights = FogSampleWeights()[index];
    vec3_t local = {};
    vec2_t uv = {};
    for (int k=0;k<3;++k) {
        if (localPosition) VectorMA(local,weights[k],tri.v[k].xyz,local);
        for (int c=0;c<2;++c) uv[c]+=weights[k]*tri.v[k].st[c];
    }
    FogUV(bundle,params,entity,local,uv);
    rgba[3]=FogMaskSample(mask,uv,rgba.data());
    return rgba;
}

static const fogEmitterCachedMask_t *FogCachedEmitterMask(fogEmitterMasks_t *cache,
    const std::vector<fogEmitterTri_t> &mesh, const shaderStage_t *stage, const textureBundle_t &bundle,
    const image_t *image, const imageMask_t *mask, bool localPosition) {
    if (!cache || !mask) return nullptr;
    for (int i=0;i<bundle.numTexMods;++i) {
        const auto type=bundle.texMods[i].type;
        if (type!=TMOD_NONE && type!=TMOD_SCALE && type!=TMOD_TRANSFORM)
            return nullptr;
    }
    for (const auto &entry : *cache)
        if (entry.stage==stage && entry.image==image)
            return &entry;

    const size_t count=mesh.size()*FogSampleWeights().size();
    if (cache->size()>=2*MAX_SHADER_STAGES ||
        count>FOG_MASK_SAMPLES_PER_VIEW-s_fogEmit->preparedMaskSamples ||
        s_cachedFogMaskBytes >= MAX_CACHED_FOG_MASK_BYTES)
        return nullptr;

    s_fogEmit->preparedMaskSamples+=count;
    fogEmitterCachedMask_t entry{stage,image,{},{}};
    entry.offsets.reserve(mesh.size()+1);
    const bool alphaBlend=(stage->stateBits & GLS_SRCBLEND_BITS)==GLS_SRCBLEND_SRC_ALPHA;
    const fogEmitterUVParams_t staticParams{};
    for (const auto &tri : mesh) {
        entry.offsets.push_back((unsigned)entry.samples.size());
        for (unsigned char index=0;index<FogSampleWeights().size();++index) {
            const auto rgba=FogEmitterMaskSample(tri,mask,bundle,staticParams,nullptr,localPosition,index);
            if ((rgba[0]!=0 || rgba[1]!=0 || rgba[2]!=0) && (!alphaBlend || rgba[3]!=0))
                entry.samples.push_back({rgba,index});
        }
    }
    entry.offsets.push_back((unsigned)entry.samples.size());
    const size_t bytes=sizeof(entry)+entry.offsets.capacity()*sizeof(unsigned)+
        entry.samples.capacity()*sizeof(fogEmitterMaskSample_t);
    if (bytes>MAX_CACHED_FOG_MASK_BYTES-s_cachedFogMaskBytes)
        return nullptr;
    s_cachedFogMaskBytes+=bytes;
    cache->reserve(2*MAX_SHADER_STAGES); // deferred stages keep the address
    cache->push_back(std::move(entry));
    return &cache->back();
}

// A skinned triangle changes position but normally keeps its UVs. Reuse
// the same sparse 8x8 mask as BSP and MD3 meshes. Check the ordered UVs
// explicitly because skins, surfaces and LODs can share a shader stage.
// Never cache projected or time-dependent UVs on this path.
struct posedEmitterMask_t {
    std::vector<std::array<float, 6>> uv;
    fogEmitterMasks_t masks;
};
static std::unordered_map<const shaderStage_t *, std::vector<posedEmitterMask_t>> s_posedMasks;
static size_t s_posedUVTriangles;

static fogEmitterMasks_t *PosedEmitterMasks(const shaderStage_t *stage,
    const std::vector<fogEmitterTri_t> &mesh) {
    if (mesh.size() > 8192)
        return nullptr;
    auto &surfaces = s_posedMasks[stage];
    for (auto &surface : surfaces) {
        if (surface.uv.size() != mesh.size())
            continue;
        bool same = true;
        for (size_t i = 0; same && i < mesh.size(); ++i)
            for (int k = 0; k < 3; ++k)
                if (memcmp(&surface.uv[i][2*k], mesh[i].v[k].st, sizeof(vec2_t))) {
                    same = false;
                    break;
                }
        if (same)
            return &surface.masks;
    }
    if (surfaces.size() >= 8 || s_posedUVTriangles + mesh.size() > 65536)
        return nullptr;
    surfaces.emplace_back();
    auto &surface = surfaces.back();
    surface.uv.resize(mesh.size());
    for (size_t i = 0; i < mesh.size(); ++i)
        for (int k = 0; k < 3; ++k)
            VectorCopy2(mesh[i].v[k].st, &surface.uv[i][2*k]);
    s_posedUVTriangles += mesh.size();
    return &surface.masks;
}

static float FogEmitterTime(const shader_t *shader, const refEntity_t *entity) {
    if (!FogAnimate()) return 0.0f;
    if (s_fogEmit->fixedTime) return *s_fogEmit->fixedTime;
    const float time = s_fogEmit->scene->floatTime - shader->timeOffset - (entity ? entity->shaderTime : 0);
    return shader->clampTime && time >= shader->clampTime ? shader->clampTime : time;
}

// The same moving models and animated stages can be submitted repeatedly
// (including portal views). A slot is only a hint. Compare all evaluated
// inputs, including the actual posed mesh, before replaying an integration.
// Use no positional tolerance, frame skipping, or reduced sample count.
struct probeStageKey_t {
    const shader_t *shader;
    const shaderStage_t *stage;
    const image_t *image;
    const imageMask_t *mask;
    fogEmitterUVParams_t uv;
    fogTint_t tint;
    vec3_t origin, axis[3], compilerColor;
    vec2_t translate;
    bool transformed;
    bool nearOnly;
};
struct probeStageResult_t {
    probeStageKey_t key{};
    std::vector<fogEmitterTri_t> triangles;
    std::vector<int> components;
    std::vector<dlight_t> lights;
};
static std::vector<probeStageResult_t> s_probeStages;
static size_t s_probeStageBytes;
static constexpr size_t PROBE_STAGE_BYTES = 16 * 1024 * 1024;

// The fog runs the same collection every frame. Its BSP and MD3 meshes are kept,
// so the address of the mesh stands for its vertices.
struct fogStageResult_t {
    probeStageKey_t key{};
    const void *mesh = nullptr;
    std::vector<dlight_t> lights;
};
static std::vector<fogStageResult_t> s_fogStages;

static probeStageKey_t FogStageKey(const shader_t *sh, const shaderStage_t *st, const image_t *image,
    const imageMask_t *mask, const fogEmitterUVParams_t &uv, const fogTint_t &tint,
    const vec3_t compilerColor, const refEntity_t *entity) {
    probeStageKey_t key;
    Com_Memset(&key, 0, sizeof(key)); // compared as bytes
    key.shader = sh;
    key.stage = st;
    key.nearOnly = s_fogEmit->nearOnly;
    key.image = image;
    key.mask = mask;
    key.uv = uv;
    Com_Memcpy(&key.tint, &tint, sizeof(tint));
    VectorCopy(compilerColor, key.compilerColor);
    if (entity) {
        key.transformed = true;
        VectorCopy(entity->origin, key.origin);
        Com_Memcpy(key.axis, entity->axis, sizeof(key.axis));
        VectorCopy2(entity->shaderTexCoord, key.translate);
    }
    return key;
}

static void ClearProbeStages() {
    s_probeStages.clear();
    s_probeStageBytes = 0;
}

// One stage of one mesh. Everything the integration reads is resolved here first,
// so it can run on a worker thread (tr_jobs.cpp) and give the same bytes.
struct fogStageWork_t {
    const shader_t *shader;
    const shaderStage_t *stage;
    const std::vector<fogEmitterTri_t> *mesh;
    const std::vector<int> *component;
    const refEntity_t *entity;
    const textureBundle_t *bundle;
    const imageMask_t *mask;
    const fogEmitterCachedMask_t *cachedMask;
    const fogEmitterPositions_t *positions;
    fogEmitterUVParams_t uvParams;
    fogTint_t tint;
    vec3_t compilerColor;
    float time;
    int triangles;
    bool deform, localPosition, mixed, useCompilerColor;
    bool nearOnly = false, blinks = false;
    size_t slot = 0, insertAt = 0, firstChunk = 0, numChunks = 0;
    std::vector<dlight_t> lights;
};

struct fogStageSample_t { vec3_t rgb, point; };
struct fogStageTriangle_t {
    std::array<int,5> key;
    vec3_t normal;
    float weight;
    int samples;
};
// some triangles of a stage: the order dependent sums come later
struct fogStageSamples_t {
    size_t work;
    int begin, end;
    std::vector<fogStageTriangle_t> triangles;
    std::vector<fogStageSample_t> samples;
};
static constexpr int FOG_STAGE_CHUNK = 64;
static constexpr size_t NO_FOG_SLOT = ~size_t(0);

static void FogSampleStage(const fogStageWork_t &w, int begin, int end, fogStageSamples_t &out) {
    out.triangles.clear();
    out.samples.clear();
    const shader_t *sh=w.shader;
    const auto &mesh=*w.mesh;
    const refEntity_t *entity=w.entity;
    const auto *cachedMask=w.cachedMask;
    const fogTint_t &stageTint=w.tint;
    const auto &sampleWeights=FogSampleWeights();
    for (size_t tri=begin;tri<(size_t)end;++tri) {
        const fogEmitterTri_t &input=mesh[tri];
        if (cachedMask && cachedMask->offsets[tri]==cachedMask->offsets[tri+1])
            continue;
        const srfVert_t *v=input.v;
        srfVert_t transformed[3];
        if (w.deform || entity) {
            for (int k=0;k<3;++k) {
                transformed[k]=input.v[k];
                if (w.deform) FogDeform(sh,transformed[k],w.time);
                if (entity) FogTransform(transformed[k],entity);
            }
            v=transformed;
        }
        vec3_t a,b,n,expected;
        VectorSubtract(v[1].xyz,v[0].xyz,a); VectorSubtract(v[2].xyz,v[0].xyz,b); CrossProduct(a,b,n);
        const float area = .5f*VectorNormalize(n); if (area <= 1e-5f) continue;
        VectorAdd(v[0].normal,v[1].normal,expected); VectorAdd(expected,v[2].normal,expected);
        if (DotProduct(n,expected)<0) VectorNegate(n,n);
        const float plane = DotProduct(n,v[0].xyz);
        // 8x8 deterministic area samples on each triangle. Sampling the
        // transformed UV at the sample handles nonlinear tcMod turbulence.
        fogStageTriangle_t result = {{{(*w.component)[tri],(int)roundf(n[0]*16),(int)roundf(n[1]*16),(int)roundf(n[2]*16),(int)roundf(plane*.125f)}},
            {n[0],n[1],n[2]}, area/64, 0};
        const size_t first=out.samples.size();
        auto accumulate = [&](size_t index, const std::array<float,4> &rgba) {
            const auto &weights=sampleWeights[index];
            vec3_t rgb={rgba[0],rgba[1],rgba[2]};
            if (stageTint.alphaBlend) VectorScale(rgb,rgba[3],rgb);
            if (stageTint.vertexRgb) {
                for (int c=0;c<3;++c) {
                    float value=0;
                    for (int k=0;k<3;++k) value+=weights[k]*v[k].vertexColors[0][c];
                    if (stageTint.inverseVertexRgb) value=1-value;
                    rgb[c]*=stageTint.scale[c]*Q_max(0.0f,value);
                }
            } else {
                for (int c=0;c<3;++c) rgb[c]*=stageTint.rgb[c];
            }
            if (stageTint.alphaBlend) {
                float alpha=stageTint.alpha;
                if (stageTint.vertexAlpha) {
                    alpha=0;
                    for (int k=0;k<3;++k) alpha+=weights[k]*v[k].vertexColors[0][3];
                }
                VectorScale(rgb,alpha,rgb);
            }
            if (w.useCompilerColor)
                for (int c=0;c<3;++c) rgb[c]*=w.compilerColor[c];
            for (int c=0;c<3;++c) if (!std::isfinite(rgb[c]) || rgb[c]<0) rgb[c]=0;
            if (0.2126f*rgb[0]+0.7152f*rgb[1]+0.0722f*rgb[2]<1e-5f) return;
            fogStageSample_t sample={{rgb[0],rgb[1],rgb[2]},{0,0,0}};
            if (w.positions)
                VectorCopy((*w.positions)[tri*sampleWeights.size()+index].data(),sample.point);
            else
                for (int k=0;k<3;++k) VectorMA(sample.point,weights[k],v[k].xyz,sample.point);
            out.samples.push_back(sample);
        };
        if (cachedMask) {
            for (unsigned i=cachedMask->offsets[tri];i<cachedMask->offsets[tri+1];++i) {
                const auto &sample=cachedMask->samples[i];
                accumulate(sample.index,sample.rgba);
            }
        } else {
            for (size_t i=0;i<sampleWeights.size();++i)
                accumulate(i,FogEmitterMaskSample(input,w.mask,*w.bundle,w.uvParams,entity,w.localPosition,i));
        }
        result.samples=int(out.samples.size()-first);
        out.triangles.push_back(result);
    }
}

// World-space oriented subgroups prevent an entire bent tube becoming
// one flat, incorrectly oriented rectangle. Input sampling is bounded.
struct fogStageGroup_t { vec3_t power = {}, normal = {}; float area = 0; std::vector<std::array<float,3>> points; };
using fogStageGroups_t = std::map<std::array<int,5>,fogStageGroup_t>;

static void FogAddStageSamples(const fogStageSamples_t &in, fogStageGroups_t &groups) {
    const fogStageSample_t *sample=in.samples.data();
    for (const auto &triangle : in.triangles) {
        fogStageGroup_t &g=groups[triangle.key];
        const float weight=triangle.weight;
        for (const auto *end=sample+triangle.samples;sample!=end;++sample) {
            VectorMA(g.power,weight,sample->rgb,g.power); VectorMA(g.normal,weight,triangle.normal,g.normal); g.area+=weight;
            if (g.points.size()<4096)
                g.points.push_back({{sample->point[0],sample->point[1],sample->point[2]}});
        }
    }
}

static void FogFitStage(const fogStageWork_t &w, fogStageGroups_t &groups, std::vector<dlight_t> &out) {
    const shader_t *sh=w.shader;
    const shaderStage_t *st=w.stage;
    for (auto &entry : groups) {
        fogStageGroup_t &g=entry.second; if (g.points.size()<3 || g.area<=0 || VectorNormalize(g.normal)<1e-5f) continue;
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
        if (w.mixed)
            light.areaFlags |= (int(FogMixedStageInput(st)) - FogInputGlow + 1) << FogMaterialShift;
        if (w.nearOnly) light.areaFlags |= LIGHTFIELD_LAMP | (w.blinks ? LIGHTFIELD_BLINKS : 0);
        light.areaId=light.areaShadowSlot=light.areaDynamicShadowSlot=light.spotShadowSlot=-1;
        light.noShadow=qtrue; out.push_back(light);
    }
}

static void FogIntegrateStage(const fogStageWork_t &w, std::vector<dlight_t> &out) {
    static fogStageSamples_t samples; // main thread only
    fogStageGroups_t groups;
    for (int begin=0;begin<w.triangles;begin+=FOG_STAGE_CHUNK) {
        FogSampleStage(w,begin,Q_min(begin+FOG_STAGE_CHUNK,w.triangles),samples);
        FogAddStageSamples(samples,groups);
    }
    FogFitStage(w,groups,out);
}

// The deferred stages of the view, then their lights at the place of a serial run.
// The samples are taken in parallel and summed in the order of the triangles.
static void FogIntegrateDeferred(fogEmitterContext_t &context) {
    auto &deferred=context.deferred;
    if (deferred.empty()) return;
    static std::vector<fogStageSamples_t> chunks; // keeps its memory
    size_t numChunks=0;
    for (size_t i=0;i<deferred.size();++i) {
        deferred[i].firstChunk=numChunks;
        for (int begin=0;begin<deferred[i].triangles;begin+=FOG_STAGE_CHUNK) {
            if (numChunks==chunks.size()) chunks.emplace_back();
            auto &chunk=chunks[numChunks++];
            chunk.work=i;
            chunk.begin=begin;
            chunk.end=Q_min(begin+FOG_STAGE_CHUNK,deferred[i].triangles);
        }
        deferred[i].numChunks=numChunks-deferred[i].firstChunk;
    }
    R_ParallelForEach((int)numChunks,1,[&](int begin,int end) {
        for (int i=begin;i<end;++i)
            FogSampleStage(deferred[chunks[i].work],chunks[i].begin,chunks[i].end,chunks[i]);
    });
    R_ParallelForEach((int)deferred.size(),1,[&](int begin,int end) {
        for (int i=begin;i<end;++i) {
            auto &work=deferred[i];
            fogStageGroups_t groups;
            for (size_t c=0;c<work.numChunks;++c)
                FogAddStageSamples(chunks[work.firstChunk+c],groups);
            FogFitStage(work,groups,work.lights);
        }
    });
    std::vector<dlight_t> lights;
    std::vector<const shader_t *> materials;
    size_t copied=0;
    const auto copyUntil=[&](size_t end) {
        lights.insert(lights.end(),context.lights.begin()+copied,context.lights.begin()+end);
        materials.insert(materials.end(),context.materials.begin()+copied,context.materials.begin()+end);
        copied=end;
    };
    for (auto &work : deferred) {
        copyUntil(work.insertAt);
        lights.insert(lights.end(),work.lights.begin(),work.lights.end());
        materials.insert(materials.end(),work.lights.size(),work.shader);
        if (work.slot!=NO_FOG_SLOT)
            s_fogStages[work.slot].lights=std::move(work.lights);
    }
    copyUntil(context.lights.size());
    context.lights=std::move(lights);
    context.materials=std::move(materials);
    deferred.clear();
}

static void FogEmitterMesh(const shader_t *sh, const fogEmitterStages_t &stages,
    const std::vector<fogEmitterTri_t> &mesh, const std::vector<int> &component,
    const refEntity_t *entity, std::vector<dlight_t> &out, fogEmitterMasks_t *cache = nullptr,
    fogEmitterPositions_t *positions = nullptr, bool keptMesh = false, bool heldMesh = false) {
    if (!stages.count || mesh.empty()) return;
    const bool mixed = FogMixedMaterials();
    const float time = mixed && !FogAnimate() ? 0.f : FogEmitterTime(sh,entity);
    const bool deform = sh->numDeforms && FogAnimate();
    const bool compiler = FogCompiler();
    const float compilerScale = sh->surfaceLight>0 ?
        sh->surfaceLight*(s_probeEmitterCollection ? r_emitterProbeCompilerScale->value : r_volumetricCompilerScale->value) : 1;
    vec3_t compilerColor;
    if (VectorLengthSquared(sh->surfaceLightColor)>0) VectorCopy(sh->surfaceLightColor,compilerColor);
    else VectorSet(compilerColor,1,1,1);
    VectorScale(compilerColor,compilerScale,compilerColor);
    const int triangleLimit = FogEmitterTriangleLimit();
    for (int stageIndex=0;stageIndex<stages.count;++stageIndex) {
        const shaderStage_t *st = stages.stages[stageIndex];
        const textureBundle_t &bundle = FogEmitterBundle(st);
        image_t *image = FogStageImage(bundle,time);
        if (!image) continue;
        const imageMask_t *mask = image == tr.whiteImage ? nullptr : R_ImageMask(image);
        if (!mask && image != tr.whiteImage) continue;
        const bool compilerStage = st == &s_fogCompilerStage;
        const fogTint_t stageTint = compilerStage ? fogTint_t{} :
            FogTint(st, mixed && !FogAnimate() ? nullptr : entity, time);
        if ((!stageTint.vertexRgb && stageTint.rgb[0]==0.0f &&
             stageTint.rgb[1]==0.0f && stageTint.rgb[2]==0.0f) ||
            (stageTint.alphaBlend && !stageTint.vertexAlpha && stageTint.alpha==0.0f)) {
            // A dark stage still consumes its original triangle budget.
            const int remaining=Q_max(0,triangleLimit-s_fogEmit->triangles);
            s_fogEmit->triangles+=Q_min((int)mesh.size(),remaining+1);
            continue;
        }
        const size_t firstLight = out.size();
        fogStageResult_t *fogSlot = nullptr;
        if (!s_probeEmitterCollection && keptMesh && !deform &&
            (int)mesh.size() <= triangleLimit - s_fogEmit->triangles) {
            const size_t index = s_fogEmit->fogStage++;
            if (index >= s_fogStages.size()) s_fogStages.emplace_back();
            fogSlot = &s_fogStages[index];
            const auto fogKey = FogStageKey(sh, st, image, mask, FogEmitterUVParams(bundle, time), stageTint,
                compilerColor, entity);
            if (fogSlot->mesh == mesh.data() && !memcmp(&fogKey, &fogSlot->key, sizeof(fogKey))) {
                s_fogEmit->triangles += (int)mesh.size();
                out.insert(out.end(), fogSlot->lights.begin(), fogSlot->lights.end());
                s_fogEmit->materials.insert(s_fogEmit->materials.end(), fogSlot->lights.size(), sh);
                continue;
            }
            Com_Memcpy(&fogSlot->key, &fogKey, sizeof(fogKey));
            fogSlot->mesh = mesh.data();
        }
        probeStageResult_t *slot = nullptr;
        probeStageKey_t key{};
        bool verify = false;
        if (s_probeEmitterCollection && r_characterLighting->integer && r_characterEmitterCache->integer && !s_fogEmit->reference && !deform &&
            mesh.size() <= 2048 && s_fogEmit->probeStage < 2048 &&
            (int)mesh.size() <= triangleLimit - s_fogEmit->triangles) {
            const size_t index = s_fogEmit->probeStage++;
            if (index == s_probeStages.size())
                s_probeStages.emplace_back();
            slot = &s_probeStages[index];
            key = FogStageKey(sh, st, image, mask, FogEmitterUVParams(bundle, time), stageTint, compilerColor, entity);
            if (slot->triangles.size() == mesh.size() &&
                !memcmp(&key, &slot->key, sizeof(key)) && slot->components == component &&
                !memcmp(mesh.data(), slot->triangles.data(), mesh.size() * sizeof(mesh[0]))) {
                s_fogEmit->reusedTriangles += mesh.size();
                ++s_fogEmit->reusedStages;
                verify = r_characterEmitterCache->integer == 2;
                if (!verify) {
                    s_fogEmit->triangles += (int)mesh.size();
                    out.insert(out.end(), slot->lights.begin(), slot->lights.end());
                    s_fogEmit->materials.insert(s_fogEmit->materials.end(), slot->lights.size(), sh);
                    continue;
                }
            }
        }
        bool localPosition = mask && bundle.tcGen == TCGEN_VECTOR;
        for (int mod=0; mask && mod<bundle.numTexMods; ++mod)
            localPosition |= bundle.texMods[mod].type == TMOD_TURBULENT;
        auto *maskCache = cache;
        if (!cache && entity && mask && !localPosition && !s_fogEmit->reference && !bundle.numTexMods &&
            (!s_probeEmitterCollection || (r_characterLighting->integer && r_characterEmitterCache->integer)))
            maskCache = PosedEmitterMasks(st, mesh);
        const auto *cachedMask=FogCachedEmitterMask(maskCache,mesh,st,bundle,image,mask,localPosition);
        if (cachedMask && maskCache != cache)
            s_fogEmit->posedMaskTriangles += mesh.size();
        const auto uvParams=mask && !cachedMask ? FogEmitterUVParams(bundle,time) : fogEmitterUVParams_t{};
        const size_t samplesPerTri=FogSampleWeights().size();
        // Sample points are reusable with any image or tint, but only in
        // undeformed world space. Keep the preparation bounded per view.
        if (positions && cachedMask && !deform && positions->empty()) {
            const size_t count=mesh.size()*samplesPerTri;
            const size_t bytes=count*sizeof(fogEmitterPositions_t::value_type);
            if (count<=FOG_POSITIONS_PER_VIEW-s_fogEmit->preparedPositions &&
                bytes<=MAX_FOG_POSITION_BYTES-s_cachedFogPositionBytes) {
                positions->resize(count);
                for (size_t tri=0;tri<mesh.size();++tri) {
                    for (size_t index=0;index<samplesPerTri;++index) {
                        auto &point=(*positions)[tri*samplesPerTri+index];
                        const auto &weights=FogSampleWeights()[index];
                        for (int k=0;k<3;++k)
                            VectorMA(point.data(),weights[k],mesh[tri].v[k].xyz,point.data());
                    }
                }
                s_fogEmit->preparedPositions+=count;
                s_cachedFogPositionBytes+=bytes;
            }
        }
        const bool havePositions=positions && !positions->empty() && !deform;
        fogStageWork_t work;
        work.shader=sh; work.stage=st; work.mesh=&mesh; work.component=&component;
        work.entity=entity; work.bundle=&bundle; work.mask=mask; work.cachedMask=cachedMask;
        work.positions=havePositions ? positions : nullptr;
        work.uvParams=uvParams; work.tint=stageTint;
        VectorCopy(compilerColor,work.compilerColor);
        work.time=time;
        work.deform=deform; work.localPosition=localPosition; work.mixed=mixed;
        work.nearOnly=s_fogEmit->nearOnly;
        work.blinks=work.nearOnly && !FogEmitterTimeIndependent(sh,stages);
        work.useCompilerColor=compilerStage || (!mixed && compiler);
        const int remaining=Q_max(0,triangleLimit-s_fogEmit->triangles);
        work.triangles=Q_min((int)mesh.size(),remaining);
        s_fogEmit->triangles+=Q_min((int)mesh.size(),remaining+1);
        if ((keptMesh || heldMesh) && s_fogEmit->defer) {
            work.slot=fogSlot ? fogSlot-s_fogStages.data() : NO_FOG_SLOT;
            work.insertAt=out.size();
            s_fogEmit->deferred.push_back(std::move(work));
            continue;
        }
        FogIntegrateStage(work,out);
        s_fogEmit->materials.resize(s_fogEmit->materials.size()+out.size()-firstLight,sh);
        if (fogSlot)
            fogSlot->lights.assign(out.begin() + firstLight, out.end());
        if (verify) {
            if (slot->lights.size() != out.size() - firstLight ||
                (!slot->lights.empty() && memcmp(slot->lights.data(), &out[firstLight],
                    slot->lights.size() * sizeof(dlight_t)))) {
                ++s_fogEmit->mismatches;
                ri.Printf(PRINT_WARNING, "Character emitter cache mismatch: %s\n", sh->name);
            }
        }
        if (slot) {
            const size_t bytes = mesh.size() * sizeof(mesh[0]) + component.size() * sizeof(int) +
                (out.size() - firstLight) * sizeof(dlight_t);
            s_probeStageBytes -= slot->triangles.size() * sizeof(mesh[0]) +
                slot->components.size() * sizeof(int) + slot->lights.size() * sizeof(dlight_t);
            if (s_probeStageBytes + bytes <= PROBE_STAGE_BYTES) {
                slot->key = key;
                // Exact-sized replacement keeps retained capacity bounded even
                // if a large mesh visits a different slot each frame.
                if (slot->triangles.size() != mesh.size())
                    slot->triangles = std::vector<fogEmitterTri_t>(mesh);
                else
                    slot->triangles = mesh;
                if (slot->components.size() != component.size())
                    slot->components = std::vector<int>(component);
                else
                    slot->components = component;
                if (slot->lights.size() != out.size() - firstLight)
                    slot->lights = std::vector<dlight_t>(out.begin() + firstLight, out.end());
                else
                    slot->lights.assign(out.begin() + firstLight, out.end());
                s_probeStageBytes += bytes;
            } else {
                *slot = probeStageResult_t{};
            }
        }
    }
}
static void FogBspBounds(const msurface_t &surface, const srfBspSurface_t &bsp, fogBspEmitterMesh_t &mesh) {
    vec3_t mn,mx;
    // Faces and triangle soups already have bounds from these vertices.
    // Patch stitch and LOD geometry can use a different set of vertices.
    if (bsp.surfaceType!=SF_GRID && (surface.cullinfo.type & CULLINFO_BOX)) {
        VectorCopy(surface.cullinfo.bounds[0],mn);
        VectorCopy(surface.cullinfo.bounds[1],mx);
    } else {
        ClearBounds(mn,mx);
        for (int k=0;k<bsp.numVerts;++k) AddPointToBounds(bsp.verts[k].xyz,mn,mx);
    }
    for (int c=0;c<3;++c) mesh.center[c]=(mn[c]+mx[c])*.5f;
    mesh.radius=Distance(mn,mx)*.5f;
}

static bool FogSurfaceNear(const fogBspEmitterMesh_t &mesh, const refEntity_t *entity) {
    vec3_t center;
    VectorCopy(mesh.center,center);
    if (entity) {
        VectorCopy(entity->origin,center);
        for (int k=0;k<3;++k) VectorMA(center,mesh.center[k],entity->axis[k],center);
    }
    return Distance(center,s_fogEmit->view) <= FogEmitterDistance() + mesh.radius;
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
    if (!entity && !s_probeEmitterCollection && R_FogBeamReplaced(surface->data, REFENTITYNUM_WORLD)) return;
    if (!entity && !s_probeEmitterCollection && R_LightFieldOwnsMaterial(surface->shader->name)) return;
    if (!entity)
        s_fogEmit->nearOnly = !s_probeEmitterCollection && R_LightFieldOwnsSurface(int(surface - tr.world->surfaces));
    const surfaceType_t type=*surface->data;
    if (type!=SF_FACE && type!=SF_TRIANGLES && !(patch && type==SF_GRID)) return;
    const shader_t *sh=entity && entity->customShader ? R_GetShaderByHandle(entity->customShader) : surface->shader;
    if (sh->remappedShader) sh=sh->remappedShader;
    const shader_t *material=sh->remappedShader ? sh->remappedShader : sh;
    const auto stages=FogEmitterStages(material);
    if (!stages.count) return;

    const auto *bsp=(const srfBspSurface_t *)surface->data;
    if (!bsp->verts || !bsp->indexes || bsp->numVerts<3) return;
    fogBspEmitterMesh_t localMesh;
    const auto cachedMesh=s_fogBspMeshes.find(surface);
    const bool reuseMesh=cachedMesh!=s_fogBspMeshes.end();
    if (!reuseMesh) FogBspBounds(*surface,*bsp,localMesh);
    fogBspEmitterMesh_t &geometry=reuseMesh ? cachedMesh->second : localMesh;
    if (!FogSurfaceNear(geometry,entity)) return;

    fogEmitterContext_t &context = *s_fogEmit;
    const bool characterCache = s_probeEmitterCollection && r_characterLighting->integer;
    auto &radianceCache = characterCache ? s_staticProbeEmitters : s_staticFogEmitters;
    auto &cachedLights = characterCache ? s_cachedProbeLights : s_cachedFogLights;
    auto &cachedFrames = characterCache ? s_cachedProbeFrames : s_cachedFogFrames;
    bool cacheable = !FogMixedMaterials() && !entity && (!s_probeEmitterCollection || characterCache) && FogEmitterTimeIndependent(material,stages,true);
    fogEmitterImages_t images{};
    if (cacheable) {
        const float time = FogEmitterTime(material,nullptr);
        for (int i=0;i<stages.count;++i) {
            const textureBundle_t &bundle=FogEmitterBundle(stages.stages[i]);
            if (bundle.numImageAnimations>1)
                images[i]=FogStageImage(bundle,time);
        }
        auto cached = radianceCache.find(surface);
        if (cached != radianceCache.end()) {
            if (cached->second.shader != material) {
                for (const auto &entry : cached->second.frames)
                    cachedLights -= entry.lights.size();
                cachedFrames -= cached->second.frames.size();
                radianceCache.erase(cached);
            } else {
                for (const auto &entry : cached->second.frames) {
                    if (entry.images!=images) continue;
                    const int triangleBudget=FogEmitterTriangleLimit()-context.triangles;
                    if (entry.triangleStages<=triangleBudget) {
                        context.triangles+=entry.triangleStages;
                        context.lights.insert(context.lights.end(),entry.lights.begin(),entry.lights.end());
                        context.materials.insert(context.materials.end(),entry.lights.size(),material);
                        return;
                    }
                    // Keep the original traversal when a surface is cut short.
                    cacheable=false;
                    break;
                }
                cacheable &= cached->second.frames.size()<MAX_FOG_FRAMES_PER_SURFACE;
            }
        }
    }

    const size_t firstLight = context.lights.size();
    const int firstTriangle = context.triangles;
    if (!reuseMesh) {
        auto &mesh=localMesh.triangles;
        for (int i=0;i+2<bsp->numIndexes && mesh.size()<8192;i+=3) {
            fogEmitterTri_t triangle;
            bool valid=true;
            for (int k=0;k<3;++k) {
                const unsigned index=bsp->indexes[i+k];
                if (index>=(unsigned)bsp->numVerts) { valid=false; break; }
                triangle.v[k]=bsp->verts[index];
            }
            if (valid) mesh.push_back(triangle);
        }
        localMesh.components=FogEmitterComponents(mesh);
    }
    const bool storeMesh=!reuseMesh &&
        s_fogBspMeshes.size()<MAX_CACHED_FOG_SURFACES &&
        localMesh.triangles.size()<=MAX_CACHED_FOG_TRIANGLES-s_cachedFogTriangles;
    FogEmitterMesh(material,stages,geometry.triangles,geometry.components,entity,context.lights,
        (!cacheable && (reuseMesh || storeMesh)) ? &geometry.masks : nullptr,
        !entity && reuseMesh ? &geometry.samplePositions : nullptr, reuseMesh && !cacheable);
    if (storeMesh) {
        s_cachedFogTriangles+=localMesh.triangles.size();
        s_fogBspMeshes.emplace(surface,std::move(localMesh));
    }
    const size_t addedLights = context.lights.size() - firstLight;
    if (cacheable && context.triangles<=FogEmitterTriangleLimit() &&
        cachedFrames<MAX_CACHED_FOG_FRAMES && addedLights<=MAX_CACHED_FOG_LIGHTS-cachedLights) {
        fogStaticEmitterFrame_t entry = {images,context.triangles-firstTriangle,{}};
        entry.lights.assign(context.lights.begin()+firstLight,context.lights.end());
        auto cache=radianceCache.emplace(surface,fogStaticEmitter_t{material,{}});
        cache.first->second.frames.push_back(std::move(entry));
        ++cachedFrames;
        cachedLights+=addedLights;
    }
}
struct fogEmitterIndex_t {
    struct surface_t {
        int index;
        std::array<float,3> center;
        float radius;
    };
    struct node_t {
        vec3_t mins, maxs;
        int first, count, left, right;
    };
    std::vector<surface_t> surfaces;
    std::vector<node_t> nodes;
    std::vector<int> nearby;
    vec3_t lastView;
    float lastDistance;
    const world_t *world = nullptr;
    bool hasQuery = false;
};
static fogEmitterIndex_t s_fogEmitterIndices[2];

static int FogBuildEmitterNode(fogEmitterIndex_t &index, int first, int last) {
    fogEmitterIndex_t::node_t node{};
    node.first=first;
    node.count=last-first;
    ClearBounds(node.mins,node.maxs);
    for (int i=first;i<last;++i) {
        const auto &surface=index.surfaces[i];
        for (int axis=0;axis<3;++axis) {
            node.mins[axis]=Q_min(node.mins[axis],surface.center[axis]-surface.radius);
            node.maxs[axis]=Q_max(node.maxs[axis],surface.center[axis]+surface.radius);
        }
    }
    const int here=(int)index.nodes.size();
    index.nodes.push_back(node);
    if (node.count<=8)
        return here;

    const vec3_t extent={node.maxs[0]-node.mins[0],node.maxs[1]-node.mins[1],node.maxs[2]-node.mins[2]};
    const int axis=extent[0]>=extent[1] && extent[0]>=extent[2] ? 0 : extent[1]>=extent[2] ? 1 : 2;
    const int middle=first+(last-first)/2;
    std::nth_element(index.surfaces.begin()+first,index.surfaces.begin()+middle,index.surfaces.begin()+last,
        [axis](const fogEmitterIndex_t::surface_t &a,const fogEmitterIndex_t::surface_t &b) {
            return a.center[axis]<b.center[axis];
        });
    const int left=FogBuildEmitterNode(index,first,middle);
    const int right=FogBuildEmitterNode(index,middle,last);
    index.nodes[here].left=left;
    index.nodes[here].right=right;
    index.nodes[here].count=0;
    return here;
}

static void FogQueryEmitterNode(fogEmitterIndex_t &index,int nodeIndex,const vec3_t view,float reach) {
    const auto &node=index.nodes[nodeIndex];
    vec3_t closest;
    for (int axis=0;axis<3;++axis)
        closest[axis]=Com_Clamp(node.mins[axis],node.maxs[axis],view[axis]);
    if (DistanceSquared(closest,view)>reach*reach)
        return;
    if (node.count==0) {
        FogQueryEmitterNode(index,node.left,view,reach);
        FogQueryEmitterNode(index,node.right,view,reach);
        return;
    }
    for (int i=node.first;i<node.first+node.count;++i) {
        const auto &surface=index.surfaces[i];
        const float limit=reach+surface.radius;
        if (DistanceSquared(surface.center.data(),view)<=limit*limit)
            index.nearby.push_back(surface.index);
    }
}

static const std::vector<int> &FogNearbyWorldEmitters(const bmodel_t &world,const vec3_t view) {
    auto &index=s_fogEmitterIndices[s_probeEmitterCollection ? 1 : 0];
    if (index.world!=tr.world) {
        index={};
        index.world=tr.world;
        for (int i=0;i<world.numSurfaces;++i) {
            const auto &surface=tr.world->surfaces[world.firstSurface+i];
            if (!surface.data || !surface.shader) continue;
            const surfaceType_t type=*surface.data;
            if (type!=SF_FACE && type!=SF_TRIANGLES && type!=SF_GRID) continue;
            const shader_t *shader=surface.shader->remappedShader ? surface.shader->remappedShader : surface.shader;
            if (type!=SF_GRID && !FogShaderHandled(shader)) continue;
            const auto &bsp=*reinterpret_cast<const srfBspSurface_t *>(surface.data);
            if (!bsp.verts || !bsp.indexes || bsp.numVerts<3) continue;
            fogBspEmitterMesh_t bounds{};
            FogBspBounds(surface,bsp,bounds);
            index.surfaces.push_back({i,{{bounds.center[0],bounds.center[1],bounds.center[2]}},bounds.radius});
        }
        if (!index.surfaces.empty())
            FogBuildEmitterNode(index,0,(int)index.surfaces.size());
    }
    const float distance=FogEmitterDistance();
    if (!index.hasQuery || index.lastDistance!=distance || !VectorCompare(index.lastView,view)) {
        index.nearby.clear();
        if (!index.nodes.empty())
            FogQueryEmitterNode(index,0,view,Q_max(0.0f,distance)+0.0625f);
        // Preserve BSP order, the triangle budget and equal-score tie order.
        std::sort(index.nearby.begin(),index.nearby.end());
        VectorCopy(view,index.lastView);
        index.lastDistance=distance;
        index.hasQuery=true;
    }
    return index.nearby;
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
struct fogMd3EmitterMesh_t {
    int frame, oldFrame;
    float backlerp;
    std::vector<fogEmitterTri_t> triangles;
    std::vector<int> components;
    fogEmitterMasks_t masks;
};
static std::unordered_map<const mdvSurface_t *, fogMd3EmitterMesh_t> s_fogMd3Meshes;
static size_t s_cachedFogMd3Triangles;

static void FogBuildMd3EmitterMesh(const mdvSurface_t &surface, fogMd3EmitterMesh_t &mesh) {
    auto &triangles=mesh.triangles;
    const float backlerp=mesh.backlerp;
    for (int i=0;i+2<surface.numIndexes && triangles.size()<8192;i+=3) {
        fogEmitterTri_t tri={};
        bool valid=true;
        for (int k=0;k<3;++k) {
            const int n=surface.indexes[i+k];
            if (n<0 || n>=surface.numVerts) { valid=false; break; }
            const mdvVertex_t &v=surface.verts[mesh.frame*surface.numVerts+n];
            const mdvVertex_t &old=surface.verts[mesh.oldFrame*surface.numVerts+n];
            for (int c=0;c<3;++c) {
                tri.v[k].xyz[c]=v.xyz[c]*(1-backlerp)+old.xyz[c]*backlerp;
                tri.v[k].normal[c]=v.normal[c]*(1-backlerp)+old.normal[c]*backlerp;
            }
            VectorCopy2(surface.st[n].st,tri.v[k].st);
            VectorSet4(tri.v[k].vertexColors[0],1,1,1,1);
        }
        if (valid) triangles.push_back(tri);
    }
    mesh.components=FogEmitterComponents(triangles);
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
    s_fogEmit->nearOnly = false;
    if(e.ghoul2 && FogModelEnabled() &&
        R_GhoulEmitterLights(ent,entityNum,s_fogEmit->lights)) return;
    if(!model) return;
    s_fogEmit->nearOnly = !s_probeEmitterCollection && R_LightFieldOwnsEntity(entityNum);
    if(model->type==MOD_BRUSH) {
        if(!FogBrushEnabled()) return;
        const bmodel_t *b=model->data.bmodel; world_t *w=R_GetWorld(b->worldIndex); if(!w) return;
        for(int s=0;s<b->numSurfaces;++s) FogBsp(w->surfaces+b->firstSurface+s,&e,true);
    } else if(model->type==MOD_MESH && FogModelEnabled()) {
        const mdvModel_t *m=model->data.mdv[0]; if(!m) return;
        const int frame=Com_Clampi(0,m->numFrames-1,e.frame), old=Com_Clampi(0,m->numFrames-1,e.oldframe);
        const float backlerp=Com_Clamp(0,1,e.backlerp);
        for(int s=0;s<m->numSurfaces;++s) {
            const mdvSurface_t &surface=m->surfaces[s];
            if (!s_probeEmitterCollection && R_FogBeamReplaced(&surface, entityNum)) continue;
            const shader_t *sh=FogModelShader(e,surface);
            if (sh->remappedShader) sh=sh->remappedShader;
            const auto stages=FogEmitterStages(sh);
            if (!stages.count) continue;
            const auto cached=s_fogMd3Meshes.find(&surface);
            if (cached!=s_fogMd3Meshes.end() &&
                cached->second.frame==frame && cached->second.oldFrame==old &&
                cached->second.backlerp==backlerp) {
                auto &mesh=cached->second;
                FogEmitterMesh(sh,stages,mesh.triangles,mesh.components,&e,s_fogEmit->lights,&mesh.masks,nullptr,true);
                continue;
            }

            fogMd3EmitterMesh_t mesh{frame,old,backlerp,{},{},{}};
            FogBuildMd3EmitterMesh(surface,mesh);
            // Keep only a stable pose per surface. Interpolating meshes use
            // the same extraction with their current vertices and UVs.
            const bool storeMesh=frame==old &&
                cached==s_fogMd3Meshes.end() && s_fogMd3Meshes.size()<MAX_CACHED_FOG_SURFACES &&
                mesh.triangles.size()<=MAX_CACHED_FOG_TRIANGLES-s_cachedFogMd3Triangles;
            FogEmitterMesh(sh,stages,mesh.triangles,mesh.components,&e,s_fogEmit->lights,
                storeMesh ? &mesh.masks : nullptr);
            if (storeMesh) {
                s_cachedFogMd3Triangles+=mesh.triangles.size();
                s_fogMd3Meshes.emplace(&surface,std::move(mesh));
            }
        }
    }
}
} // namespace

static void R_ClearFogEmitterCache(void) {
    s_staticProbeEmitters.clear();
    ClearProbeStages();
    s_cachedProbeLights = s_cachedProbeFrames = 0;
    s_staticFogEmitters.clear();
    s_cachedFogLights = 0;
    s_cachedFogFrames = 0;
    s_fogStages.clear();
    s_fogBspMeshes.clear();
    s_cachedFogTriangles = 0;
    s_fogMd3Meshes.clear();
    s_cachedFogMd3Triangles = 0;
    s_posedMasks.clear();
    s_posedUVTriangles = 0;
    s_cachedFogMaskBytes = 0;
    s_cachedFogPositionBytes = 0;
    for (auto &index : s_fogEmitterIndices) index={};
}

void R_InvalidateFogEmitterCache(void) {
    R_ClearFogEmitterCache();
}

// Used by the Ghoul2 collector after skinning the actual enabled surfaces.
bool R_VolumetricEmitterShader(const shader_t *shader) {
    if (!shader) return false;
    if (shader->remappedShader) shader=shader->remappedShader;
    for (int i=0;i<MAX_SHADER_STAGES;++i) if (FogStageEmits(shader->stages[i])) return true;
    return FogMixedMaterials() ? FogMixedCompiler(shader) :
        FogCompiler() && (shader->surfaceLight>0 || VectorLengthSquared(shader->surfaceLightColor)>0);
}
void R_VolumetricEmitterMesh(const shader_t *shader,const srfVert_t *vertices,int numVerts,
    const int *indexes,int numIndexes,const refEntity_t *entity,std::vector<dlight_t> &out) {
    if (!s_fogEmit || !shader) return;
    if (shader->remappedShader) shader=shader->remappedShader;
    const auto stages=FogEmitterStages(shader);
    if (!stages.count) return;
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
    const auto components = FogEmitterComponents(mesh);
    if (s_fogEmit->defer) {
        s_fogEmit->posed.emplace_back(std::move(mesh), components);
        const auto &held = s_fogEmit->posed.back();
        FogEmitterMesh(shader,stages,held.first,held.second,entity,out,nullptr,nullptr,false,true);
        return;
    }
    const size_t first = out.size();
    const int oldCount = s_fogEmit->triangles;
    FogEmitterMesh(shader,stages,mesh,components,entity,out);
    if (s_probeEmitterCollection && r_characterLighting->integer && r_characterEmitterCache->integer == 2) {
        // Replay the raw posed mesh without either cache. Keep the original
        // scene budget and material list even when the check fails.
        std::vector<dlight_t> reference;
        const size_t materials = s_fogEmit->materials.size();
        const int consumed = s_fogEmit->triangles;
        s_fogEmit->reference = true;
        s_fogEmit->triangles = oldCount;
        FogEmitterMesh(shader,stages,mesh,components,entity,reference);
        if (consumed != s_fogEmit->triangles || out.size()-first != reference.size() ||
            (!reference.empty() && memcmp(&out[first],reference.data(),reference.size()*sizeof(dlight_t)))) {
            ++s_fogEmit->mismatches;
            ri.Printf(PRINT_WARNING, "Character emitter cache mismatch: posed %s\n", shader->name);
        }
        s_fogEmit->reference = false;
        s_fogEmit->materials.resize(materials);
        s_fogEmit->triangles = consumed;
    }
}
namespace {
bool LocalEntityFogConflict()
{
	return FogEmitterFlag(r_volumetricModelLights, RC_VOLEMIT_MODELLIGHTS) ||
		FogEmitterFlag(r_volumetricBrushLights, RC_VOLEMIT_BRUSHLIGHTS);
}
void PrintFogEmitterConflicts()
{
	ri.Printf(PRINT_ALL, "Fog material paths: animation=%d stages=%d compiler=%d additive=%d patches=%d models=%d brushes=%d\n",
		FogAnimate(), FogStages(), FogCompiler(), FogAdditive(),
		FogEmitterFlag(r_volumetricPatchLights, RC_VOLEMIT_PATCHLIGHTS),
		FogEmitterFlag(r_volumetricModelLights, RC_VOLEMIT_MODELLIGHTS),
		FogEmitterFlag(r_volumetricBrushLights, RC_VOLEMIT_BRUSHLIGHTS));
}
bool LocalStaticFogConflict()
{
	return FogAnimate() || FogStages() || FogCompiler() || FogAdditive() ||
		FogEmitterFlag(r_volumetricPatchLights, RC_VOLEMIT_PATCHLIGHTS);
}
}

qboolean R_VolumetricLegacyEmitter(const dlight_t *light) {
    if(!FogAnimate() && !FogStages() && !FogCompiler() && !FogAdditive()) return qtrue;
    if(light->areaId<0 || light->areaId>=(int)s_al.lights.size()) return qtrue;
    const mapAreaLight_t &l=s_al.lights[light->areaId];
    if(!l.automatic || R_LightFieldOwnsMaterial(l.name)) return qtrue;
    // Do not register shader variants while the backend builds its constants.
    return s_fogReplaced.count(l.name) ? qfalse : qtrue;
}
int R_VolumetricEmitterLights(const trRefdef_t *scene,const vec3_t viewOrigin,dlight_t *lights,int capacity) {
    return R_VolumetricEmitterLights(scene, viewOrigin, lights, capacity, nullptr);
}
int R_VolumetricEmitterLights(const trRefdef_t *scene,const vec3_t viewOrigin,dlight_t *lights,int capacity,
    FogEmitterIdentity *identities) {
    if(!s_probeEmitterCollection) s_fogReplaced.clear();
    if(!scene || !tr.world || capacity<=0) return 0;
    const bool mixed = !s_probeEmitterCollection && R_FogMixActive();
    const bool models = mixed ? R_FogMixGeometry(FogGeometryModel) : FogModelEnabled();
    const bool brushes = mixed ? R_FogMixGeometry(FogGeometryBrush) : FogBrushEnabled();
    const bool patches = mixed ? R_FogMixGeometry(FogGeometryPatch) :
        FogEmitterFlag(r_volumetricPatchLights, RC_VOLEMIT_PATCHLIGHTS);
    const bool worldSurfaces = mixed ? R_FogMixGeometry(FogGeometryWorld) : !s_localScene;
    int materialMask = 0;
    if (mixed) {
        for (int i = FogInputGlow; i <= FogInputAdditive; ++i)
            if (R_FogMixRequestedGain(FogInput(i)) > 0) materialMask |= 1 << (i - FogInputGlow);
        if (!materialMask || (!models && !brushes && !patches && !worldSurfaces)) return 0;
    } else if (!FogAnimate() && !FogStages() && !FogCompiler() && !FogAdditive() &&
               !models && !brushes && !patches) return 0;
    if (s_probeEmitterCollection && r_characterLighting->integer) {
        const std::array<float, 6> settings = {
            FogEmitterDistance(), r_emitterProbeCompilerScale->value, float(r_pbrPhysical->integer),
            r_pbrLegacyReference->value, R_PBRPhysicalToScene(), R_PBRMetersPerWorldUnit()
        };
        static std::array<float, 6> previous;
        if (settings != previous) {
            s_staticProbeEmitters.clear();
            ClearProbeStages();
            s_cachedProbeLights = s_cachedProbeFrames = 0;
            previous = settings;
        }
    }
    if (!s_probeEmitterCollection) {
        // Static surfaces still depend on the live extraction and lighting controls.
        const std::array<float, 12> settings = {
            float(FogAnimate()), float(FogStages()), float(FogCompiler()), float(FogAdditive()),
            FogEmitterDistance(), r_volumetricCompilerScale->value, float(r_pbrPhysical->integer),
            r_pbrLegacyReference->value, R_PBRPhysicalToScene(), R_PBRMetersPerWorldUnit(), float(materialMask),
            float(R_LightFieldGeneration())
        };
        static std::array<float, 12> cachedSettings;
        if (cachedSettings != settings) {
            R_ClearFogEmitterCache();
            cachedSettings = settings;
        }
    }
    fogEmitterContext_t context;
    context.scene = scene;
    context.triangles = 0;
    context.mixed = mixed;
    VectorCopy(viewOrigin, context.view);
    context.defer = !s_probeEmitterCollection && R_JobWorkers() > 0;
    s_fogEmit = &context;
    const bmodel_t &world=tr.world->bmodels[0];
    const bool profile = s_probeEmitterCollection && r_characterLightProfile->integer == 1;
    using Clock = std::chrono::steady_clock;
    const auto start = profile ? Clock::now() : Clock::time_point{};
    if (worldSurfaces || (mixed && patches)) for (const int index : FogNearbyWorldEmitters(world,viewOrigin)) {
        if (context.triangles>=FogEmitterTriangleLimit()) break;
        const auto *surface = tr.world->surfaces + world.firstSurface + index;
        if (!mixed || (*surface->data == SF_GRID ? patches : worldSurfaces))
            FogBsp(surface, nullptr, patches);
    }
    if (identities) {
        // the models are told apart by the lights they add
        FogIntegrateDeferred(context);
        context.defer = false;
    }
    const auto bspDone = profile ? Clock::now() : start;
    std::vector<const char *> modelsByEmitter;
    if (models || brushes) {
        for (int i = 0; i < scene->num_entities && context.triangles < FogEmitterTriangleLimit(); ++i) {
            trRefEntity_t *entity = scene->entities + i;
            const size_t previous = context.lights.size();
            FogModel(entity, i);
            if (identities && previous != context.lights.size()) {
                const model_t *model = R_GetModelByHandle(entity->e.hModel);
                modelsByEmitter.resize(previous);
                modelsByEmitter.resize(context.lights.size(), model ? model->name : nullptr);
            }
        }
    }
    FogIntegrateDeferred(context);
    if (profile) {
        const auto end = Clock::now();
        ri.Printf(PRINT_ALL, "charCPU bsp=%.1f models=%.1f triangles=%d candidates=%d hits=%d reused=%d posed=%d mismatches=%d\n",
            std::chrono::duration<double, std::micro>(bspDone-start).count(),
            std::chrono::duration<double, std::micro>(end-bspDone).count(),
            context.triangles, (int)context.lights.size(), (int)context.reusedStages, (int)context.reusedTriangles, (int)context.posedMaskTriangles, (int)context.mismatches);
    }
    auto score=[&](const dlight_t &l) {
        const float energy=s_probeEmitterCollection ? 4*l.halfWidth*l.halfHeight*(.2126f*l.color[0]+.7152f*l.color[1]+.0722f*l.color[2]) : VectorLengthSquared(l.color);
        const int input = ((l.areaFlags & FogMaterialMask) >> FogMaterialShift) + FogInputGlow - 1;
        const float gain = mixed ? R_FogMixRequestedGain(FogInput(input)) : 1.f;
        return gain * gain * energy / Q_max(1.0f, DistanceSquared(l.origin,viewOrigin));
    };
    const int n=Q_min(capacity,Q_min((int)context.lights.size(),(s_probeEmitterCollection ? r_emitterProbeMaxLights->integer : r_volumetricEmitterMaxLights->integer)));
    struct scoredEmitter_t { float score; int index; };
    std::vector<scoredEmitter_t> ranked;
    ranked.reserve(context.lights.size());
    for (int i=0;i<(int)context.lights.size();++i)
        ranked.push_back({score(context.lights[i]),i});
    std::partial_sort(ranked.begin(),ranked.begin()+n,ranked.end(),[](const scoredEmitter_t &a,const scoredEmitter_t &b) {
        return a.score!=b.score ? a.score>b.score : a.index<b.index;
    });
    if (!s_probeEmitterCollection && !mixed && n < int(ranked.size())) {
        // A lamp of the light field needs a place only where its live part is in the view
        std::vector<int> free;
        for (int i = 0; i < n; ++i)
            if (R_LightFieldLampHidden(context.lights[ranked[i].index])) free.push_back(i);
        if (!free.empty()) {
            const auto rest = std::partition(ranked.begin() + n, ranked.end(), [&](const scoredEmitter_t &e) {
                const dlight_t &l = context.lights[e.index];
                return (l.areaFlags & LIGHTFIELD_LAMP) && !R_LightFieldLampHidden(l);
            });
            std::sort(ranked.begin() + n, rest, [](const scoredEmitter_t &a, const scoredEmitter_t &b) {
                return a.score != b.score ? a.score > b.score : a.index < b.index;
            });
            const size_t count = Q_min(free.size(), size_t(rest - ranked.begin() - n));
            for (size_t i = 0; i < count; ++i) std::swap(ranked[free[i]], ranked[n + i]);
        }
    }
    if (mixed)
        for (int i = 0; i < int(ranked.size()); ++i)
            R_FogMixCountMaterials(context.lights[ranked[i].index].areaFlags, i >= n);
    for (int i = 0; i < n; ++i) {
        const int index = ranked[i].index;
        lights[i] = context.lights[index];
        const char *name = context.materials[index]->name;
        if (identities)
            identities[i] = {size_t(index) < modelsByEmitter.size() ? modelsByEmitter[index] : nullptr, name};
        if (s_probeEmitterCollection) {
            s_probeMaterials[i] = name;
            s_probeReplaced[name] = true;
        } else {
            s_fogReplaced[name] = true;
        }
    }
    if(s_fogEmitterReport) {
        ri.Printf(PRINT_ALL,"Fog emitters: %d candidates, %d selected, %d triangle-stages\n",(int)context.lights.size(),n,context.triangles);
        for(int i=0;i<Q_min(n,16);++i) {
            const dlight_t &l=lights[i]; vec3_t normal; CrossProduct(l.areaRight,l.areaUp,normal);
            ri.Printf(PRINT_ALL,"  %s: xyz %.1f %.1f %.1f, normal %.2f %.2f %.2f, area %.1f, radiance %.4f %.4f %.4f, range %.1f\n",
                context.materials[ranked[i].index]->name,l.origin[0],l.origin[1],l.origin[2],normal[0],normal[1],normal[2],
                4*l.halfWidth*l.halfHeight,l.color[0],l.color[1],l.color[2],l.radius-l.areaHalfDiagonal);
        }
        s_fogEmitterReport=false;
    }
    s_fogEmit=nullptr; return n;
}
