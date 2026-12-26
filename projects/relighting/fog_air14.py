"""Package the AIR14 luminaire library on top of unchanged AIR13 atmosphere data."""
from pathlib import Path
from .fog_air13 import build


if __name__ == '__main__':
    build(Path('build/air13/air-27z-v12.pk3'), Path('build/lighting-rc/improv_20_lightscene.pk3'),
          Path('build/air14/air-27z-v13.pk3'),
          library=Path(__file__).parent / 'lightscene/fixtures14', maps=('t3_stamp', 't2_dpred'),
          expected='eabe0f6455616269a252c8537139beb2b055b7dea0bcc277456eefe06e225cc0')
