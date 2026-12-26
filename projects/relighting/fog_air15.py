"""Package the AIR15 luminaire library on top of unchanged AIR14 atmosphere data."""
from pathlib import Path
from .fog_air13 import build


if __name__ == '__main__':
    build(Path('build/air14/air-27z-v13.pk3'), Path('build/lighting-rc/improv_20_lightscene.pk3'),
          Path('build/air15/air-27z-v14.pk3'),
          library=Path(__file__).parent / 'lightscene/fixtures15', maps=('t2_rancor', 't1_fatal', 'taspir2'),
          expected='688d1f5bd1d6510a54d66b3da9ce8b8287dcd7ed54a5ed0546a8ec1568fcb517')
