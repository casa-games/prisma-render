"""Create a relocatable Studio lighting kit with an editable, textured GLB."""

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import photo
from model import read, require

CLI = Path(__file__).resolve().parents[1] / "studio-reference"


def package(args):
    model = read(args.scene)
    cfg = read(args.photo)
    # Validate the explicit settings before copying any assets.
    list(photo.settings(cfg, model["materials"]))
    dest = args.out.resolve()
    require(not dest.exists(), "use a fresh package path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        root = Path(tmp)
        assets = {}

        def copy_asset(name, ext):
            path = Path(name).resolve()
            if path not in assets:
                local = f"asset-{len(assets)}.{ext}"
                shutil.copyfile(path, root / local)
                assets[path] = local
            return assets[path]

        if "hdri" in cfg:
            cfg["hdri"] = copy_asset(cfg["hdri"], "hdr")
        for slot in cfg.get("textures", {}).values():
            for key in ("color", "normal", "height", "roughness"):
                if key in slot:
                    slot[key] = copy_asset(slot[key], "ppm")
        shutil.copyfile(args.scene, root / "scene.json")
        (root / "photo.json").write_text(json.dumps(cfg, indent=2) + "\n")
        for job, output, flags in [
            ("export", "model.glb", ["--tile", str(args.tile)]),
            (
                "render",
                "reference.png",
                ["--width", str(args.width), "--spp", str(args.spp)],
            ),
        ]:
            subprocess.run(
                [
                    CLI,
                    job,
                    "scene.json",
                    "--photo",
                    "photo.json",
                    "--out",
                    output,
                    *flags,
                ],
                cwd=root,
                check=True,
            )
        require(not dest.exists(), "destination appeared during export")
        root.rename(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene")
    parser.add_argument("--photo", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--tile", default=10, type=int)
    parser.add_argument("--width", default=512, type=int)
    parser.add_argument("--spp", default=16, type=int)
    package(parser.parse_args())
