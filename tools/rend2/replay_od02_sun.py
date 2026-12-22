"""Replay one OD02 evidence profile using a fresh private Windows SP home."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def replay(args):
    pack = args.install / "base/zz_rooms17.pk3"
    checksum = hashlib.sha256()
    with pack.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    if checksum.hexdigest() != "c114f5909be58048c4ae813ade121f686b6935a726ca5f778428a8d79e8d4e40":
        raise ValueError("Unexpected rooms17 archive")
    exe_name = "openjk_sp.x86_64.exe"
    dll_name = "rdsp-rend2_x86_64.dll"
    if b"r_hiddenWindow" not in (args.bin / exe_name).read_bytes():
        raise ValueError("SP executable lacks hidden-window support")
    renderer = (args.bin / dll_name).read_bytes()
    if not all(key in renderer for key in (b"r_hiddenWindow", b"r_offscreenPresent")):
        raise ValueError("SP renderer lacks hidden presentation")
    cfg = json.loads((args.profile / "profile.json").read_text())
    dest = args.output.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copy2(args.profile / "profile.json", dest)
    home = dest / "home/base"
    home.mkdir(parents=True)
    for name in (exe_name, dll_name, "rend2_glslc.exe"):
        shutil.copy2(args.bin / name, dest)
    shutil.copy2(args.sdl, dest / "SDL2.dll")
    shutil.copy2(args.bin / "jagamex86_64.dll", home)
    scripts = args.profile / "home/base"
    shutil.copy2(scripts / "autoexec_sp.cfg", home)
    for path in scripts.glob("od25_*.cfg"):
        shutil.copy2(path, home)
    (home / "openjk_sp.cfg").write_text("".join(f'set {k} "{v}"\n' for k, v in cfg.items()))
    command = [str(dest / exe_name)]
    settings = dict(r_hiddenWindow=1, r_offscreenPresent=1, r_fullscreen=0,
                    fs_basepath=args.install.resolve(), fs_homepath=home.parent,
                    cl_renderer="rdsp-rend2", s_initsound=0, com_bootlogo=0, logfile=2)
    for key, value in settings.items():
        command.extend(("+set", key, str(value)))
    (dest / "cmd.json").write_text(json.dumps(command, indent=2))
    hidden = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW,
                                    wShowWindow=subprocess.SW_HIDE)
    with (dest / "stdout.txt").open("w") as output:
        subprocess.run(command, cwd=dest, stdout=output, stderr=subprocess.STDOUT,
                       startupinfo=hidden, creationflags=subprocess.CREATE_NO_WINDOW,
                       check=True, timeout=3600)
    if "FINISHED25" not in (home / "qconsole.log").read_text(errors="replace"):
        raise RuntimeError("Incomplete SP capture")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path, help="Extracted evidence run, e.g. finalOn")
    parser.add_argument("output", type=Path, help="New directory")
    parser.add_argument("--bin", required=True, type=Path, help="SP Release directory")
    parser.add_argument("--install", required=True, type=Path, help="Read-only SP19 install containing base/")
    parser.add_argument("--sdl", required=True, type=Path, help="SDL2.dll for this build")
    replay(parser.parse_args())

