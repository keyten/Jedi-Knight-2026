"""Build a second, diagnostic SP DLL in a private MSVC build. No game launch."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess


def mask(text):
    # Work on generated builtins only. Match by shader and statement, never
    # by line number. Generic normally only exports world position for fog.
    start = text.index('const char *fallback_generic_vp =')
    end = text.index('const char *fallback_lightall_vp =', start)
    generic = text[start:end]
    for line in ('out vec3 var_WSPosition;', '\tvar_WSPosition = wsPosition.xyz;', 'in vec3 var_WSPosition;'):
        literal = '"' + line + r'\n"'
        block = r'"#if defined(USE_FOG)\n"' + '\n' + literal + '\n' + r'"#endif\n"'
        if generic.count(block) != 1:
            raise ValueError('Unexpected generic varying layout')
        generic = generic.replace(block, literal)
    text = text[:start] + generic + text[end:]
    glow = r'"if (u_EnableTextures.x > 0.5 && all(lessThan(abs(POS - vec3(7764.67,-1060,399.75)),vec3(24.67,25.33,2)))) { out_Color.rgb=vec3(0); out_Glow.rgb=vec3(0); }\n"'
    for color, body in [
        ('color', glow.replace('POS', 'var_WSPosition')),
        ('out_Color', r'"#if defined(PER_PIXEL_LIGHTING)\n"' + '\n' +
         glow.replace('POS', '(u_ViewOrigin.xyz - viewDir)') + '\n' + r'"#endif\n"')
    ]:
        line = f'out_Glow = mix(vec4(emissive, {color}.a), {color}, u_EnableTextures.x);' + r'\n"'
        if text.count(line) != 1:
            raise ValueError('Unexpected glow output')
        text = text.replace(line, line + '\n' + body)
    return text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('build', type=Path)
    args = parser.parse_args()
    scene = json.loads(Path('build/relighting/lightscene/maps/hoth3.lightscene.json').read_bytes())
    lights = [s for s in scene['sources'] if s['id'] == 'ltc-341e9e8c63c26240']
    if len(lights) != 1 or lights[0]['emitter'] != {
        'center': [7764.67, -1060, 399.75], 'direction': [0, 0, -1], 'right': [0, 1, 0],
        'size': [50.66, 49.34], 'kind': 'rect', 'luminanceNits': 10261.614008072766
    } or lights[0]['origin']['shader'] != 'textures/hoth/light_ceiling':
        raise ValueError('Different reference fixture')
    print(lights[0], flush=True)
    cache = (args.build/'CMakeCache.txt').read_text()
    instance = re.search(r'^CMAKE_GENERATOR_INSTANCE:INTERNAL=(.+)$', cache, re.M)[1]
    msbuild = Path(instance)/'MSBuild/Current/Bin/MSBuild.exe'
    project = args.build/'code/rd-rend2'
    generated = project/'glsl_shaders.cpp'
    source = generated.read_bytes()
    modified = mask(source.decode().replace('\r\n', '\n'))
    target = args.build/'lamp-test'
    target.mkdir()
    for name in ('openjk_sp.x86_64.exe', 'jagamex86_64.dll', 'SDL2.dll', 'rend2_glslc.exe'):
        shutil.copy2(args.build/'Release'/name, target)
    # Keep production DLL untouched. Rebuild the generated object on next
    # regular build by restoring the original file with a fresh timestamp.
    try:
        generated.write_text(modified, encoding='utf8')
        subprocess.run([msbuild, str(project/'rdsp-rend2_x86_64.vcxproj'),
                        '/p:Configuration=Release', '/p:Platform=x64',
                        '/p:BuildProjectReferences=false', '/p:TargetName=rdsp-lamp-test',
                        '/v:minimal'], check=True)
        shutil.copy2(args.build/'Release/rdsp-lamp-test.dll', target/'rdsp-rend2_x86_64.dll')
    finally:
        generated.write_bytes(source)


if __name__ == '__main__':
    main()
