"""Fill every cache the SP game writes, so that later level loads only read them.

    python warm_caches.py                 all maps of the installed release
    python warm_caches.py --maps yavin1 hoth2
    python warm_caches.py --list          show what would run, change nothing

The game itself is the generator: the keys come from the renderer's own shader
sources, materials and settings, and only the graphics driver can produce the
program binaries. So the installed exe runs with a hidden window, no sound and
no mouse, on a temporary profile holding a copy of your config. Its cache
folders are links to the real ones. Saves and settings are not touched.

What gets filled (docs/rend2-cache-warmup.md):
    glslcache/      linked GLSL programs and the list of used permutations
    cache/          bevel normal atlases, prepared materials (r_materialDDC*)
    shadowcache/    sun shadow pages, when r_sunShadowCache is 3
    driver cache    draw states NVIDIA compiles at the first draw; it belongs
                    to the driver, which may drop it

A run can be stopped with Ctrl+C and started again: what is done stays cached.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

import _winapi

CACHE_FOLDERS = ('glslcache', 'cache', 'shadowcache')
PROGRAMS = Path('glslcache', 'rend2_sp.bin')
DEFAULT_INSTALL = Path(__file__).resolve().parents[3] / 'OpenJK' / 'build-rend2'
MARK = 'WARM_DONE_'
FINISHED = 'WARM_FINISHED'
# In campaign order: the first maps of a new game are ready first.
CAMPAIGN = ('yavin1 yavin1b yavin2 t1_danger t1_fatal t1_inter t1_rail t1_sour t1_surprise hoth2 hoth3 '
            't2_cot t2_dpred t2_port t2_rancor t2_rogue t2_trip t2_wedge vjun1 vjun2 vjun3 t3_bounty t3_byss '
            't3_hevil t3_rift t3_stamp taspir1 taspir2 kor1 kor2 academy1 academy2 academy3 academy4 academy5 '
            'academy6').split()
LINKED = re.compile(r'GLSL: (\d+) of (\d+) programs linked in')
STARTUP = re.compile(r'GLSL cache: (\d+) from \S+ (\d+) compiled')
# a map that fails to load drops to the menu and the script would go on there
DROPPED = re.compile(r'^(?:[\d-]+ [\d:]+ )?ERROR: (.*)')
RENDERER = re.compile(r'Trying to load "rdsp-rend2[^"]*" from "([^"]+)"')
DRIVER_CHANGED = 'graphics driver changed'


def documents():
    """The Documents folder, also when it was moved (OneDrive, another disk)."""
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)
    return Path(buffer.value)


def find_exe(install):
    """The folder Play-Improv-SP.cmd starts: driver caches can depend on the exe."""
    launcher = install / 'Play-Improv-SP.cmd'
    if launcher.exists():
        match = re.search(r'%IMPROV_ROOT%\\([^"%\r\n]+)"', launcher.read_text(errors='replace'))
        if match and (install / match.group(1) / 'openjk_sp.x86_64.exe').exists():
            return install / match.group(1) / 'openjk_sp.x86_64.exe'
    return install / 'openjk_sp.x86_64.exe'


def installed_maps(install, game):
    maps = set()
    for folder in {install / 'base', install / game}:
        for pack in folder.glob('*.pk3'):
            with zipfile.ZipFile(pack) as archive:
                maps.update(m.group(1).lower() for m in
                            (re.fullmatch(r'maps/([^/]+)\.bsp', n, re.I) for n in archive.namelist()) if m)
        maps.update(p.stem.lower() for p in (folder / 'maps').glob('*.bsp'))
    order = {name: i for i, name in enumerate(CAMPAIGN)}
    return sorted(maps, key=lambda m: (order.get(m, len(order)), m))


def games_using(home):
    """Running SP games that write to the same profile."""
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process -Filter "
              "\"Name like 'openjk_sp%'\" | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    out = subprocess.run(['powershell', '-NoProfile', '-Command', script], stdout=subprocess.PIPE,
                         creationflags=subprocess.CREATE_NO_WINDOW).stdout.decode('utf-8', 'replace')
    found = []
    for line in out.splitlines():
        pid, _, command = line.partition('\t')
        match = re.search(r'fs_homepath\s+(?:"([^"]+)"|(\S+))', command)
        path = Path(match.group(1) or match.group(2)) if match else documents() / 'My Games' / 'OpenJK'
        if os.path.normcase(str(path)) == os.path.normcase(str(home)):
            found.append(pid)
    return found


def folder_size(path):
    files = [p for p in path.rglob('*') if p.is_file()] if path.exists() else []
    return len(files), sum(p.stat().st_size for p in files)


def config_value(text, name, default):
    match = re.search(r'^seta? %s "([^"]*)"' % re.escape(name), text, re.M | re.I)
    return match.group(1) if match else default


class Profile:
    """A temporary fs_homepath whose cache folders are junctions to the real ones."""

    def __init__(self, home, game, config):
        self.root = Path(tempfile.mkdtemp(prefix='openjk-warm-'))
        self.folder = self.root / game
        self.folder.mkdir()
        self.links = []
        self.config = config
        for name in CACHE_FOLDERS:
            real = home / game / name
            real.mkdir(parents=True, exist_ok=True)
            _winapi.CreateJunction(str(real), str(self.folder / name))
            self.links.append(self.folder / name)

    def reset_config(self):
        # the game archives the overrides of a run at exit
        (self.folder / 'openjk_sp.cfg').write_bytes(self.config)

    def close(self):
        # rmdir removes a junction, never what it points to. If one cannot be
        # removed, the folder stays: a recursive delete must not reach the cache.
        for link in self.links:
            os.rmdir(link)
        shutil.rmtree(self.root, ignore_errors=True)


class Run:
    """One hidden game process that loads several maps."""

    def __init__(self, options, profile, maps):
        self.options, self.profile, self.maps = options, profile, maps
        self.done, self.partial, self.offset = {}, '', 0
        self.finished = False
        self.compiled = 0
        self.log = profile.folder / 'qconsole.log'
        if self.log.exists():
            self.log.unlink()
        lines = []
        for name in maps:
            # the map config runs with the first snapshot and exitview skips an
            # opening cutscene; the frames after both build what they need
            lines += ['devmap ' + name, 'wait 40', 'exitview', 'wait %d' % options.frames, 'echo ' + MARK + name]
        lines += ['echo ' + FINISHED, 'quit', '']
        (profile.folder / 'warm.cfg').write_text('\n'.join(lines))
        profile.reset_config()
        settings = dict(fs_basepath=options.install, fs_homepath=profile.root, fs_game=options.game,
                        cl_renderer='rdsp-rend2', r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0, r_mode=-1,
                        r_customwidth=options.size[0], r_customheight=options.size[1], logfile=2, s_initsound=0,
                        com_bootlogo=0, in_mouse=0, in_nograb=1, com_maxfpsUnfocused=125, com_maxfpsMinimized=125,
                        r_shaderProgramCache=1, r_shaderProgramCacheMaxMB=4096,
                        r_shaderCompileProcesses=options.processes)
        command = [str(options.exe)]
        for key, value in settings.items():
            command += ['+set', key, str(value)]
        startup = subprocess.STARTUPINFO()
        startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        # a laptop starts the game on the NVIDIA GPU; the cache belongs to one GPU
        environment = dict(os.environ, SHIM_MCCOMPAT='0x800000001')
        self.process = subprocess.Popen(command + ['+exec', 'warm.cfg'], cwd=str(options.exe.parent),
                                        startupinfo=startup, env=environment, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL,
                                        creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)

    def read_log(self):
        if not self.log.exists():
            return []
        with self.log.open('rb') as file:
            file.seek(self.offset)
            data = file.read()
        self.offset += len(data)
        lines = (self.partial + data.decode('latin1')).split('\n')
        self.partial = lines.pop()
        return lines

    def follow(self):
        """Returns why the run ended early, or None."""
        began = map_began = time.monotonic()
        waiting = list(self.maps)
        shown = 0
        while True:
            alive = self.process.poll() is None
            for line in self.read_log():
                if DRIVER_CHANGED in line:
                    return 'driver'
                match = RENDERER.search(line)
                if match and Path(match.group(1)).resolve() != self.options.exe.parent:
                    # the engine falls back to another folder: other shaders, other keys
                    return 'renderer'
                match = STARTUP.search(line)
                if match:
                    print('  start: %s programs cached, %s compiled, %.0f s' %
                          (match.group(1), match.group(2), time.monotonic() - began), flush=True)
                    map_began, shown = time.monotonic(), self.compiled
                match = DROPPED.match(line)
                if match and waiting:
                    return 'ERROR: ' + match.group(1).strip()
                match = LINKED.search(line)
                if match:
                    self.compiled += int(match.group(1))
                if MARK in line and waiting and line.rstrip().endswith(MARK + waiting[0]):
                    name = waiting.pop(0)
                    now = time.monotonic()
                    self.done[name] = dict(seconds=round(now - map_began, 1), compiled=self.compiled - shown)
                    print('  %-14s %5.0f s, %d programs compiled' %
                          (name, now - map_began, self.compiled - shown), flush=True)
                    shown, map_began = self.compiled, now
                if FINISHED in line:
                    self.finished = True
            if not alive:
                return None if self.finished else 'exit code %s' % self.process.returncode
            if time.monotonic() - map_began > self.options.timeout:
                return 'no progress for %d s' % self.options.timeout
            time.sleep(0.25)

    def stop(self):
        # only the process this script started; its helpers end with their pipes
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait()


def warm(options, profile, maps, results):
    """Loads the maps, starts again after a map that crashes. Returns the failures."""
    failed = {}
    waiting, retried = list(maps), set()
    while waiting:
        batch = waiting[:options.per_run]
        print('Game run: ' + ' '.join(batch), flush=True)
        run = Run(options, profile, batch)
        try:
            problem = run.follow()
        finally:
            run.stop()
        results.update(run.done)
        waiting = [m for m in waiting if m not in run.done]
        if problem == 'driver':
            raise SystemExit('The cache was made by another GPU or driver version than this run uses.\n'
                             'It was left as it was. After a driver update run again with --rebuild.')
        if problem == 'renderer':
            raise SystemExit('The game does not load the renderer next to %s.' % options.exe)
        if problem and waiting and waiting[0] in batch:
            name = waiting.pop(0)
            if name in retried:
                failed[name] = problem
                print('  %-14s FAILED: %s' % (name, problem), flush=True)
            else:
                retried.add(name)
                waiting.insert(0, name)
                print('  %-14s %s, trying again' % (name, problem), flush=True)
            kept = options.log_folder / ('warm-%s.log' % name)
            if run.log.exists():
                shutil.copyfile(run.log, kept)
                print('  log: %s' % kept, flush=True)
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--install', type=Path, default=DEFAULT_INSTALL, help='folder with base/ (default: %(default)s)')
    parser.add_argument('--exe', type=Path, help='game exe (default: the one Play-Improv-SP.cmd starts)')
    parser.add_argument('--game', default='improv', help='fs_game (default: %(default)s)')
    parser.add_argument('--home', type=Path, help='profile folder (default: Documents/My Games/OpenJK)')
    parser.add_argument('--maps', nargs='+', help='only these maps (default: every SP map)')
    parser.add_argument('--per-run', type=int, default=6, help='maps per game process (default: %(default)s)')
    parser.add_argument('--processes', type=int, default=min(6, max(1, (os.cpu_count() or 2) // 2)),
                        help='shader compiler processes (default: %(default)s)')
    parser.add_argument('--timeout', type=int, default=900, help='seconds one map may take (default: %(default)s)')
    parser.add_argument('--frames', type=int, default=60, help='frames to draw on each map (default: %(default)s)')
    parser.add_argument('--size', type=int, nargs=2, default=(640, 360), metavar=('W', 'H'),
                        help='render size; the caches do not depend on it')
    parser.add_argument('--rebuild', action='store_true', help='drop the program cache first (after a driver update)')
    parser.add_argument('--verify', action='store_true', help='load the maps again and report what is still compiled')
    parser.add_argument('--list', action='store_true', help='print the plan and stop')
    options = parser.parse_args()

    options.install = options.install.resolve()
    options.home = (options.home or documents() / 'My Games' / 'OpenJK').resolve()
    options.exe = (options.exe or find_exe(options.install)).resolve()
    if not options.exe.exists():
        parser.error('no game at %s' % options.exe)
    available = installed_maps(options.install, options.game)
    maps = [m.lower() for m in options.maps] if options.maps else available
    unknown = [m for m in maps if m not in available]
    if unknown:
        parser.error('no such map: %s' % ' '.join(unknown))

    profile_folder = options.home / options.game
    config_file = profile_folder / 'openjk_sp.cfg'
    if not config_file.exists():
        config_file = options.home / 'base' / 'openjk_sp.cfg'
    config = config_file.read_bytes() if config_file.exists() else b''
    text = config.decode('latin1')
    print('Game:    %s\nProfile: %s\nConfig:  %s\nMaps:    %d: %s' %
          (options.exe, profile_folder, config_file if config else 'game defaults', len(maps), ' '.join(maps)))
    if options.list:
        return 0
    running = games_using(options.home)
    if running:
        parser.error('close the game first (process %s): both would write the same cache' % ', '.join(running))

    options.log_folder = Path(tempfile.gettempdir())
    before = {name: folder_size(profile_folder / name) for name in CACHE_FOLDERS}
    programs = profile_folder / PROGRAMS
    # The game replaces the file when the GPU or the driver differs. The copy
    # brings back a cache a run on the wrong GPU would have thrown away.
    backup = programs.with_suffix('.warm-backup')
    if backup.exists():
        parser.error('an interrupted run left %s: rename it to %s or delete it' % (backup, programs.name))
    if programs.exists():
        if options.rebuild:
            programs.unlink()
        else:
            shutil.copyfile(programs, backup)

    began = time.monotonic()
    results, verified, failed = {}, {}, {}
    profile = Profile(options.home, options.game, config)
    try:
        failed = warm(options, profile, maps, results)
        if options.verify:
            print('Verification: every map again')
            warm(options, profile, [m for m in maps if m not in failed], verified)
    except KeyboardInterrupt:
        print('Stopped. What is done stays cached.')
    except SystemExit:
        if backup.exists():
            os.replace(backup, programs)
        raise
    finally:
        profile.close()
        if backup.exists():
            backup.unlink()

    print('\n%d of %d maps in %.1f min' % (len(results), len(maps), (time.monotonic() - began) / 60))
    for name in CACHE_FOLDERS:
        files, size = folder_size(profile_folder / name)
        print('  %-12s %5d files %7.1f MB (%+.1f MB)' % (name, files, size / 2**20, (size - before[name][1]) / 2**20))
    if options.verify:
        slow = {m: r for m, r in verified.items() if r['compiled']}
        print('Second load: %.0f s per map on average, %s' %
              (sum(r['seconds'] for r in verified.values()) / max(1, len(verified)),
               'still compiled: ' + json.dumps(slow) if slow else 'nothing compiled'))
    limit = int(config_value(text, 'r_shaderProgramCacheMaxMB', '512'))
    size = programs.stat().st_size / 2**20 if programs.exists() else 0
    if size > limit * 0.9:
        print('WARNING: the program cache has %.0f MB, your r_shaderProgramCacheMaxMB is %d: the game would drop the\n'
              'oldest programs. Set it to %d in the console.' % (size, limit, min(4096, int(size * 1.5 / 256 + 1) * 256)))
    if config_value(text, 'r_shaderProgramCache', '1') == '0':
        print('WARNING: r_shaderProgramCache is 0 in your config: the game will not read these programs.')
    if failed:
        print('Failed: ' + ', '.join('%s (%s)' % item for item in failed.items()))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
