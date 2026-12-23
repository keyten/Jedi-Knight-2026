// Runs the production CPU extractor on synthetic geometry; no map is needed.
void R_VolumetricEmitterTest_f(void) {
    R_IssuePendingRenderCommands();
    if(!Q_stricmp(ri.Cmd_Argv(1),"scene")) { s_fogEmitterReport=true; return; }
    if (!tr.whiteImage || s_fogEmit) { ri.Printf(PRINT_ALL,"Emitter test unavailable\n"); return; }
    struct saved_t { cvar_t *cv; int integer; float value; };
    std::vector<saved_t> saved;
    auto set=[&](cvar_t *cv,float value) {
        if(!cv) return;
        bool found=false; for(const auto &s:saved) found|=s.cv==cv;
        if(!found) saved.push_back({cv,cv->integer,cv->value});
        cv->integer=(int)value; cv->value=value;
    };
#define EMITTER_CVAR(name, value, flags, low, high, integral, help) set(name,(float)atof(value));
#include "tr_emitter_cvars.inc"
#undef EMITTER_CVAR
    const char *compares[]={"ShaderAnimation","ShaderStages","CompilerLights","ModelLights","BrushLights","PatchLights","AdditiveLights"};
    for(const char *name:compares) set(R_CvarFind(va("r_volumetric%sCompare",name)),0);
    set(r_pbrPhysical,0);
    int failures=0,checks=0;
    auto check=[&](bool ok,const char *name) { ++checks; if(!ok) { ++failures; ri.Printf(PRINT_ALL,"Emitter FAIL: %s\n",name); } };
    trRefdef_t scene={}; fogEmitterContext_t context={}; context.scene=&scene; s_fogEmit=&context;
    shader_t shader={}; shaderStage_t stage={}; stage.active=qtrue; stage.glow=qtrue;
    stage.bundle[0].image[0]=tr.whiteImage; stage.rgbGen=CGEN_IDENTITY; shader.stages[0]=&stage;
    srfVert_t verts[4]={}; const int indices[6]={0,1,2,0,2,3};
    const float xy[4][2]={{-8,-8},{8,-8},{8,8},{-8,8}};
    for(int i=0;i<4;++i) { VectorSet(verts[i].xyz,xy[i][0],xy[i][1],0); VectorSet(verts[i].normal,0,0,1); VectorSet4(verts[i].vertexColors[0],1,1,1,1); }
    auto extract=[&](const refEntity_t *entity=nullptr) {
        context.lights.clear(); context.triangles=0;
        R_VolumetricEmitterMesh(&shader,verts,4,indices,6,entity,context.lights);
        return (int)context.lights.size();
    };
    auto power=[&]() { float p=0; for(const auto &l:context.lights) p+=l.color[0]*4*l.halfWidth*l.halfHeight; return p; };
    check(!FogShaderHandled(&shader),"defaults leave static lamps to existing area pipeline");
    check(extract()==1,"planar source merges triangle samples");
    check(fabsf(power()-256)<.01f,"integrated white emission conserves source area");
    const dlight_t base=context.lights[0]; vec3_t normal; CrossProduct(base.areaRight,base.areaUp,normal);
    check(normal[2]>.99f,"source winding follows vertex normals");
    check(base.areaType==DLIGHT_RECT && base.areaId==-1 && base.noShadow,"fog-only rectangle metadata");
    stage.rgbGen=CGEN_CONST; VectorSet4(stage.constantColor,.001f,.001f,.001f,1);
    check(extract()==1 && context.lights[0].radius-context.lights[0].areaHalfDiagonal >=
        2*Q_max(context.lights[0].halfWidth,context.lights[0].halfHeight)+AREALIGHT_MIN_RANGE-.001f,
        "dim emitter influence extends beyond its source extent");
    stage.rgbGen=CGEN_IDENTITY;
    {
        srfVert_t islands[8]; const int islandIndices[12]={0,1,2,0,2,3,4,5,6,4,6,7};
        for(int i=0;i<8;++i) { islands[i]=verts[i%4]; islands[i].xyz[0]+=(i<4 ? -64 : 64); }
        context.lights.clear(); context.triangles=0;
        R_VolumetricEmitterMesh(&shader,islands,8,islandIndices,12,nullptr,context.lights);
        check(context.lights.size()==2 && fabsf(power()-512)<.02f,
            "disconnected coplanar fixtures stay separate and conserve power");
    }
    shaderStage_t second=stage; shader.stages[1]=&second;
    check(extract()==1,"one stage before multistage opt-in");
    set(r_volumetricShaderStages,1);
    check(FogShaderHandled(&shader) && extract()==2 && fabsf(power()-512)<.01f,"all emissive stages add energy");
    set(R_CvarFind("r_volumetricShaderStagesCompare"),2);
    check(!FogStages() && extract()==1,"compare disables multistage collection");
    set(R_CvarFind("r_volumetricShaderStagesCompare"),0); set(r_volumetricShaderStages,0); shader.stages[1]=nullptr;
    stage.rgbGen=CGEN_WAVEFORM; stage.rgbWave.func=GF_SIN; stage.rgbWave.base=.5f; stage.rgbWave.amplitude=.5f; stage.rgbWave.frequency=1;
    check(extract()==0,"animated source needs opt-in"); set(r_volumetricShaderAnimation,1);
    check(!FogEmitterTimeIndependent(&shader,FogEmitterStages(&shader)),"animated source cannot be cached");
    scene.floatTime=.25f; check(FogShaderHandled(&shader) && extract()==1 && fabsf(power()-256)<.01f,"wave bright phase");
    scene.floatTime=.75f; check(extract()==0,"wave dark phase removes source"); stage.rgbGen=CGEN_IDENTITY;
    textureBundle_t bundle={}; texModInfo_t mod={}; bundle.numTexMods=1; bundle.texMods=&mod;
    mod.type=TMOD_SCROLL; mod.scroll[0]=.5f; vec2_t uv={.25f,.5f}; vec3_t local={}; FogUV(bundle,FogEmitterUVParams(bundle,2),nullptr,local,uv);
    check(fabsf(uv[0]-1.25f)<1e-6f,"tcMod follows shader time");
    image_t other={}; bundle.image[0]=tr.whiteImage; bundle.image[1]=&other; bundle.numImageAnimations=2; bundle.imageAnimationSpeed=2;
    check(FogStageImage(bundle,.6f)==&other && FogStageImage(bundle,1.1f)==tr.whiteImage,"animMap frame and wrap");
    {
        shaderStage_t inactiveEmission=stage;
        inactiveEmission.glow=qfalse;
        inactiveEmission.bundle[0]=bundle;
        shader.stages[1]=&inactiveEmission;
        stage.bundle[0].numTexMods=1;
        stage.bundle[0].texMods=&mod;
        mod.type=TMOD_SCALE;
        check(FogEmitterTimeIndependent(&shader,FogEmitterStages(&shader)),
            "constant UV transforms and other stages do not invalidate cached emission");
        mod.type=TMOD_SCROLL;
        check(!FogEmitterTimeIndependent(&shader,FogEmitterStages(&shader)),
            "time-dependent emitter texture coordinates invalidate cached emission");
        stage.bundle[0].numTexMods=0;
        stage.bundle[0].texMods=nullptr;
        shader.stages[1]=nullptr;
    }
    bundle.oneShotAnimMap=qtrue; check(FogStageImage(bundle,3)==&other,"one-shot animation clamps");
    stage.glow=qfalse; stage.stateBits=GLS_SRCBLEND_ONE|GLS_DSTBLEND_ONE;
    check(!FogStageEmits(&stage),"unmarked additive opt-out"); set(r_volumetricAdditiveLights,1);
    check(FogStageEmits(&stage) && extract()==1,"intrinsic additive opt-in");
    imageMask_t mask; mask.width=2; mask.height=1; mask.rgb={1,1,1,1,1,1}; mask.alpha={0,1};
    s_imageMasks[&other]=mask; stage.bundle[0].image[0]=&other; stage.stateBits=GLS_SRCBLEND_SRC_ALPHA|GLS_DSTBLEND_ONE;
    for(auto &v:verts) v.st[0]=.25f;
    check(extract()==0,"source-alpha additive stage respects texture coverage");
    for(auto &v:verts) v.st[0]=.75f;
    check(extract()==1 && fabsf(power()-256)<.01f,"opaque additive texels emit");
    {
        std::vector<fogEmitterTri_t> mesh;
        for (int i=0;i<4;++i) verts[i].st[0]=(i==0 || i==3) ? .25f : .75f;
        for (int i=0;i<6;i+=3)
            mesh.push_back({{verts[indices[i]],verts[indices[i+1]],verts[indices[i+2]]}});
        const auto components=FogEmitterComponents(mesh);
        fogEmitterMasks_t masks;
        const size_t cacheBytes=s_cachedFogMaskBytes;
        const waveForm_t savedWave=stage.rgbWave;
        stage.rgbGen=CGEN_WAVEFORM;
        stage.rgbWave.base=.6f; stage.rgbWave.amplitude=.4f;
        auto maskedExtract=[&](float time,fogEmitterMasks_t *cache) {
            scene.floatTime=time;
            context.triangles=0;
            context.lights.clear(); context.materials.clear();
            FogEmitterMesh(&shader,FogEmitterStages(&shader),mesh,components,nullptr,context.lights,cache);
            return context.lights.empty() ? dlight_t{} : context.lights[0];
        };
        const dlight_t bright=maskedExtract(.25f,&masks);
        const dlight_t dimReference=maskedExtract(.75f,nullptr);
        const dlight_t dimCached=maskedExtract(.75f,&masks);
        check(masks.size()==1 && context.triangles==2 &&
            dimReference.radius==dimCached.radius && VectorCompare(dimReference.origin,dimCached.origin) &&
            VectorCompare(dimReference.areaRight,dimCached.areaRight) &&
            VectorCompare(dimReference.color,dimCached.color) && bright.color[0]>dimCached.color[0],
            "cached coverage preserves animated tint, fitted light and triangle charge");
        stage.rgbGen=CGEN_IDENTITY;
        stage.rgbWave=savedWave;
        s_cachedFogMaskBytes=cacheBytes;
    }
    s_imageMasks.erase(&other); stage.bundle[0].image[0]=tr.whiteImage; stage.stateBits=GLS_SRCBLEND_ONE|GLS_DSTBLEND_ONE;
    stage.bundle[0].tcGen=TCGEN_ENVIRONMENT_MAPPED;
    check(!FogStageEmits(&stage),"environment reflections do not become emitters"); stage.bundle[0].tcGen=TCGEN_TEXTURE;
    stage.stateBits=0; set(r_volumetricAdditiveLights,0); set(r_volumetricCompilerLights,1);
    VectorSet(shader.surfaceLightColor,.25f,.5f,1);
    check(extract()==1 && fabsf(power()-64)<.01f,"color-only compiler hint emits");
    shader.surfaceLight=2000;
    check(extract()==1 && fabsf(power()-128)<.01f,"compiler magnitude uses explicit Q scale");
    shader.surfaceLight=0; VectorClear(shader.surfaceLightColor); set(r_volumetricCompilerLights,0); stage.glow=qtrue;
    refEntity_t entity={}; entity.reType=RT_MODEL; VectorSet(entity.origin,100,50,25);
    VectorSet(entity.axis[0],2,0,0); VectorSet(entity.axis[1],0,2,0); VectorSet(entity.axis[2],0,0,2); VectorSet(entity.modelScale,2,2,2);
    check(extract(&entity)==1 && fabsf(power()-1024)<.05f,"entity draw axes scale emission area once");
    check(fabsf(context.lights[0].origin[0]-(base.origin[0]*2+100))<.01f && fabsf(context.lights[0].origin[2]-25.25f)<.01f,"moving source follows entity origin");
    srfBspSurface_t bsp={}; bsp.surfaceType=SF_GRID; bsp.numVerts=4; bsp.verts=verts; bsp.numIndexes=6;
    glIndex_t gridIndices[6]={0,1,2,0,2,3}; bsp.indexes=gridIndices;
    msurface_t surface={}; surface.data=(surfaceType_t *)&bsp; surface.shader=&shader;
    context.lights.clear(); context.triangles=0; FogBsp(&surface,nullptr,false);
    check(context.lights.empty(),"patch opt-out"); FogBsp(&surface,nullptr,true);
    check(context.lights.size()==1,"tessellated patch source");
    const float patchPower = power();
    const int patchTriangles = context.triangles;
    scene.floatTime += 1.0f;
    context.lights.clear(); context.materials.clear(); context.triangles = 0;
    FogBsp(&surface,nullptr,true);
    check(s_staticFogEmitters.count(&surface) && context.lights.size() == 1 &&
        context.materials.size() == 1 && context.materials[0] == &shader &&
        context.triangles == patchTriangles && power() == patchPower,
        "static cache preserves light, material and triangle budget");
    context.lights.clear(); context.materials.clear(); context.triangles = FogEmitterTriangleLimit() - 1;
    FogBsp(&surface,nullptr,true);
    const auto cachedSurface = s_staticFogEmitters.find(&surface);
    check(context.lights.size() == 1 && fabsf(power() - patchPower * 0.5f) < .01f &&
        cachedSurface != s_staticFogEmitters.end() && cachedSurface->second.frames.size() == 1 && cachedSurface->second.frames[0].triangleStages == patchTriangles,
        "a partial surface uses the remaining triangle budget without replacing its cache entry");
    auto clearSurfaceCache=[&]() {
        const auto cached=s_staticFogEmitters.find(&surface);
        if (cached==s_staticFogEmitters.end()) return;
        for (const auto &entry : cached->second.frames)
            s_cachedFogLights-=entry.lights.size();
        s_cachedFogFrames-=cached->second.frames.size();
        s_staticFogEmitters.erase(cached);
    };
    clearSurfaceCache();
    stage.bundle[0].numImageAnimations=2;
    stage.bundle[0].imageAnimationSpeed=1;
    stage.bundle[0].image[1]=nullptr;
    scene.floatTime=0.25f;
    context.lights.clear(); context.materials.clear(); context.triangles=0;
    FogBsp(&surface,nullptr,true);
    check(context.lights.size()==1 && power()==patchPower,"first animMap frame is cached");
    scene.floatTime=1.25f;
    context.lights.clear(); context.materials.clear(); context.triangles=0;
    FogBsp(&surface,nullptr,true);
    check(context.lights.empty(),"blank animMap frame does not reuse lit result");
    scene.floatTime=2.25f;
    context.lights.clear(); context.materials.clear(); context.triangles=0;
    FogBsp(&surface,nullptr,true);
    const auto frames=s_staticFogEmitters.find(&surface);
    check(context.lights.size()==1 && power()==patchPower &&
        frames!=s_staticFogEmitters.end() && frames->second.frames.size()==2,
        "animMap wrap reuses the original cached frame and triangle count");
    clearSurfaceCache();
    stage.bundle[0].numImageAnimations=0;
    stage.rgbGen=CGEN_WAVEFORM;
    scene.floatTime=.25f;
    context.lights.clear(); context.materials.clear(); context.triangles=0;
    FogBsp(&surface,nullptr,true);
    check(context.lights.size()==1 && power()==patchPower &&
        s_fogBspMeshes.count(&surface) && !s_staticFogEmitters.count(&surface),
        "animated patch keeps its cached geometry while evaluating current emission");
    scene.floatTime=.75f;
    context.lights.clear(); context.materials.clear(); context.triangles=0;
    FogBsp(&surface,nullptr,true);
    check(context.lights.empty() && context.triangles==patchTriangles && s_fogBspMeshes.count(&surface),
        "animated patch goes dark without discarding its geometry or triangle budget");
    stage.rgbGen=CGEN_IDENTITY;
    const auto cachedGeometry=s_fogBspMeshes.find(&surface);
    if (cachedGeometry!=s_fogBspMeshes.end()) {
        s_cachedFogTriangles-=cachedGeometry->second.triangles.size();
        s_cachedFogPositionBytes-=cachedGeometry->second.samplePositions.size()*sizeof(fogEmitterPositions_t::value_type);
        s_fogBspMeshes.erase(cachedGeometry);
    }
    if(tr.numModels<MAX_MOD_KNOWN) {
        // Exercise the actual inline-model path: map-space vertices far from
        // origin zero must survive the entity distance test.
        world_t testWorld={}; testWorld.surfaces=&surface;
        world_t *savedWorld=tr.world; tr.world=&testWorld;
        bmodel_t brushData={}; brushData.worldIndex=-1; brushData.numSurfaces=1;
        model_t brush={}; brush.type=MOD_BRUSH; brush.data.bmodel=&brushData;
        const int handle=tr.numModels++; model_t *savedModel=tr.models[handle]; tr.models[handle]=&brush;
        for(auto &v:verts) v.xyz[0]+=4096;
        VectorSet(context.view,4096,0,64); bsp.surfaceType=SF_FACE;
        trRefEntity_t brushEntity={}; brushEntity.e.reType=RT_MODEL; brushEntity.e.hModel=handle;
        AxisClear(brushEntity.e.axis); set(r_volumetricBrushLights,1);
        context.lights.clear(); context.materials.clear(); context.triangles=0; FogModel(&brushEntity,0);
        check(!context.lights.empty(),"inline brush uses surface bounds instead of zero entity origin");
        tr.models[handle]=savedModel; --tr.numModels; tr.world=savedWorld;
        for(auto &v:verts) v.xyz[0]-=4096;
        VectorClear(context.view); set(r_volumetricBrushLights,0);
    }
    const auto inlineGeometry=s_fogBspMeshes.find(&surface);
    if (inlineGeometry!=s_fogBspMeshes.end()) {
        s_cachedFogTriangles-=inlineGeometry->second.triangles.size();
        s_fogBspMeshes.erase(inlineGeometry);
    }
    shader.isSky=qtrue; check(extract()==0,"sky excluded"); shader.isSky=qfalse;
    if (R_CvarFind("r_vfogMix")) {
        set(R_CvarFind("r_vfogMix"), 1);
        auto *glow = R_CvarFind("r_vfogGlow");
        auto *emissive = R_CvarFind("r_vfogEmissive");
        auto *additive = R_CvarFind("r_vfogAdditive");
        auto *compiler = R_CvarFind("r_vfogSurfaceLight");
        set(glow, 0);
        set(emissive, 0);
        set(additive, 0);
        set(compiler, 1);
        set(r_volumetricCompilerScale, .001f);
        context.mixed = true;
        shader = {};
        shader.surfaceLight = 2000;
        VectorSet(shader.surfaceLightColor, .5f, .25f, .125f);
        check(extract() == 1 && fabsf(power() - 256) < .01f,
            "mix compiler-only surface needs no shader stage");
        stage = {};
        stage.active = qtrue;
        stage.glow = qtrue;
        stage.rgbGen = CGEN_IDENTITY;
        stage.bundle[0].image[0] = tr.whiteImage;
        shader.stages[0] = &stage;
        check(extract() == 1 && fabsf(power() - 256) < .01f,
            "disabled glow stays out of the compiler budget");
        set(glow, 1);
        check(extract() == 2 && fabsf(power() - 512) < .01f,
            "one material contributes glow and independent compiler radiance once each");
        stage.emissive = stage.emissivePhysical = qtrue;
        stage.emissiveLuminance = 10000.f;
        VectorSet(stage.emissiveColor, 1.f, 1.f, 1.f);
        stage.emissiveProvenance = EMISSIVE_EXPLICIT_PHYSICAL;
        set(emissive, 1);
        set(compiler, 0);
        check(extract() == 1 && ((context.lights[0].areaFlags & FogMaterialMask) >> FogMaterialShift) ==
            FogInputEmissive - FogInputGlow + 1, "explicit emissive stage has one input");
        stage.emissive = stage.emissivePhysical = stage.glow = qfalse;
        stage.emissiveProvenance = EMISSIVE_NONE;
        stage.stateBits = GLS_SRCBLEND_ONE | GLS_DSTBLEND_ONE;
        set(additive, 1);
        check(extract() == 1 && ((context.lights[0].areaFlags & FogMaterialMask) >> FogMaterialShift) ==
            FogInputAdditive - FogInputGlow + 1, "intrinsic additive stage has one input");
        stage.rgbGen = CGEN_LIGHTING_DIFFUSE;
        check(extract() == 0, "reflected additive stage excluded");
        context.mixed = false;
    }
    for(auto it=saved.rbegin();it!=saved.rend();++it) { it->cv->integer=it->integer; it->cv->value=it->value; }
    s_fogEmit=nullptr;
    ri.Printf(PRINT_ALL,"Volumetric emitter tests: %d checks, %d failures\n",checks,failures);
}
