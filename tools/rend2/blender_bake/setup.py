"""Download the pinned importer and an official portable Blender into build/.

SPDX-License-Identifier: GPL-2.0-or-later
"""
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

from inventory import OUT, IMPORTER_COMMIT


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, url, marker in (
        ("importer.zip", "https://codeload.github.com/SomaZ/Blender_BSP_Importer/zip/" + IMPORTER_COMMIT,
         "Blender_BSP_Importer-" + IMPORTER_COMMIT + "/import_bsp/BlenderBSP.py"),
        ("blender-4.2.3-windows-x64.zip", "https://download.blender.org/release/Blender4.2/blender-4.2.3-windows-x64.zip",
         "blender-4.2.3-windows-x64/blender.exe"),
    ):
        path = OUT / name
        if not path.exists():
            print("Downloading", url, flush=True)
            temporary = path.with_suffix(path.suffix + ".download")
            urllib.request.urlretrieve(url, str(temporary))
            temporary.replace(path)
        if not (OUT / marker).exists():
            print("Extracting", name, flush=True)
            with zipfile.ZipFile(path) as archive:
                assert archive.testzip() is None
                for member in archive.namelist():
                    target = (OUT / member).resolve()
                    if OUT.resolve() not in target.parents and target != OUT.resolve():
                        raise ValueError("Archive path escapes experiment directory")
                archive.extractall(OUT)
        manifest.append(dict(path=str(path), url=url, bytes=path.stat().st_size,
                             sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    (OUT / "toolchain.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
