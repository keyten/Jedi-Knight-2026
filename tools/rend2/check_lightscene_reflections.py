"""Compare the frozen-camera SP runs documented in rend2-lightscene-reflections."""
import argparse
from pathlib import Path
import re

from PIL import Image, ImageChops


def check(root):
    def home(case):
        return root/case/'home/OpenJK'

    def log(case):
        data = (home(case)/'qconsole.log').read_text(errors='replace')
        if 'ROOM_DONE' not in data:
            raise ValueError('Incomplete run '+case)
        return data

    def hdr(case, tag):
        block = log(case).split('TEST_hoth3-'+tag+'\n', 1)[1].split('TEST_', 1)[0]
        return float(re.findall(r't=1000 .*?hdrY=([0-9.e+-]+)', block)[-1])

    def read(case, tag, name='hoth3'):
        return Image.open(home(case)/'screenshots'/f'{name}-{tag}.tga').convert('RGB')

    def peak(image):
        r, g, b = image.split()
        return ImageChops.lighter(ImageChops.lighter(r, g), b)

    def changed(a, b, tag, name='hoth3'):
        diff = peak(ImageChops.difference(read(a, tag, name), read(b, tag, name)))
        return sum(diff.histogram()[1:])

    for name in ('hoth3', 't2_rogue', 'vjun3', 'taspir1'):
        assert not changed('pilot', 'control', 'diffuse', name), name
        assert changed('pilot', 'control', 'cube', name), name
        for tag in ('repeat', 'reload'):
            assert read('pilot', 'final', name).tobytes() == read('pilot', tag, name).tobytes(), name
    for tag in ('otherroom', 'othercube', 'diffuse'):
        assert not changed('lamp', 'base', tag), tag
    for tag in ('final', 'cube', 'hybrid'):
        assert not changed('legacy', 'rollback', tag), tag
    assert 'room probe ready=1' not in log('missing')
    print('edge changes', [changed('lamp', 'base', 'edge'+str(i)) for i in range(7)])

    cases = ('lamp', 'masked', 'direct', 'maskdirect')
    assert len({re.search(r'generation=1 bsp=\w+ scene=(\w+)', log(k))[1] for k in cases}) == 1
    for tag in ('lamp', 'mirror', 'mirrorspec', 'diffuse'):
        print(tag, *(hdr(k, tag) for k in cases))
    for tag in ('mirrorcube', 'mirrorraw'):
        print(tag, *(hdr(k, tag) for k in cases[:2]))
    assert hdr('lamp', 'lamp') > hdr('masked', 'lamp')
    assert hdr('lamp', 'mirrorcube') > hdr('masked', 'mirrorcube')
    assert not changed('lamp', 'masked', 'diffuse')
    assert hdr('direct', 'mirrorspec') == hdr('maskdirect', 'mirrorspec')
    # Only compare deltas on the off-screen receiver. No assumption that
    # the prefiltered light has a unique source identifier.
    def delta(tag):
        return hdr('lamp', tag) - hdr('masked', tag)
    assert abs(delta('mirror') - delta('mirrorcube')) < 0.00001

    # Right-hand wall, excluding the central door.
    box = (410, 95, 450, 166)
    assert peak(read('wall', 'wallrough').crop(box)).getextrema()[0] > 200
    assert not peak(read('wall', 'wallconfidence').crop(box)).getbbox()
    assert peak(read('wall', 'wallcube').crop(box)).getextrema()[0] > 0

    def wet(case, suffix):
        return read(case, 'grazing'+suffix, 'vjun1').crop((0, 76, 480, 265))

    assert wet('nocube', 'cube').tobytes() == wet('nocube', 'background').tobytes()
    for case in ('nocube', 'wetBoth'):
        confidence = peak(wet(case, 'confidence')).point(lambda v: 255 if v else 0)
        pixels = confidence.histogram()[255]
        diff = peak(ImageChops.difference(wet(case, 'cube'), wet(case, 'hybrid')))
        on = sum(diff.histogram(confidence)[1:])
        off = sum(diff.histogram(ImageChops.invert(confidence))[2:])
        print(case, 'confidence', pixels, 'changed', on, 'zero confidence >1', off)
        assert pixels > 1000 and on > 0.8 * pixels and off == 0
    for a, b in (('wetOff', 'nocube'), ('wetOff', 'wetCube'), ('wetCube', 'wetBoth')):
        print(a, b, changed(a, b, 'grazing', 'vjun1'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('captures', type=Path)
    check(parser.parse_args().captures)
