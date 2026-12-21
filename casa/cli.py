"""Casa asset compiler. All commands return JSON. Source sites compile to a single IR."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time
from .scene import Invalid, read, validate
from .store import ROOT, Store, encode, files, publish

STYLES = ("physical", "ink", "gouache")
GEOMETRY = ["casa/geometry.py", "casa/materials.py"]
RENDER = GEOMETRY + ["casa/trace.cpp", "casa/render.py", "include/prisma/*.hpp"]


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("arguments", message)


def doctor():
    return dict(
        system=platform.platform(),
        python=platform.python_version(),
        tools={
            t: shutil.which(t)
            for t in ["c++", "swiftc", "xcrun", "ffmpeg", "blender", "uv"]
        },
        root=str(ROOT),
        sceneVersion=1,
        engine=os.getenv("DAWN_ENGINE"),
        styles=STYLES,
        primitives=["box", "cylinder"],
        operations=["noise", "height", "mix", "mask", "coat"],
    )


def load(a):
    source = read(a.input)
    if isinstance(source, dict) and "building" in source:
        from .vault import generate

        return generate(source, a.variant, a.scenario)
    if a.variant or a.scenario != "rationed":
        raise Invalid("input", "variants and circuit states require a site recipe")
    return validate(source)


def inspect(scene):
    return dict(
        id=scene["id"],
        parts=len(scene["parts"]),
        lights=len(scene["lights"]),
        materials=sorted(scene["materials"]),
        digest=hashlib.sha256(encode(scene)).hexdigest(),
        units="m",
        axes="Y up, +Z toward viewer",
    )


def cook(a, scene, out):
    from . import geometry, render

    store = Store(a.cache)
    (out / "scene.json").write_bytes(encode(scene))
    shared = ["casa/cli.py", "casa/store.py", "casa/requirements.txt"]
    if a.command == "build":

        def model(path):
            stats = geometry.build(scene, path, astc=a.astc)
            (path / "geometry.json").write_bytes(encode(stats))

        store.stage(
            "geometry",
            [scene["parts"], scene["materials"], a.astc],
            GEOMETRY + shared,
            model,
            out,
        )
    style = a.style if a.command == "render" else "all"

    def review(path):
        if style == "all":
            render.render_all(scene, path, a.width)
        else:
            render.render(scene, path, style, a.width)

    compiler = subprocess.check_output(["c++", "--version"], text=True)
    store.stage("art", [scene, style, a.width, compiler], RENDER + shared, review, out)
    if a.command == "build":
        from .quality import verify

        if a.drive:
            from .apple import drive

            t = time.perf_counter()
            drive(scene, out, a.engine, a.width)
            store.stages["metal"] = dict(
                hit=False, elapsed_ms=round(1000 * (time.perf_counter() - t), 2)
            )
        report = verify(out)
        (out / "quality.json").write_bytes(encode(report))
    manifest = dict(
        version=1, scene=inspect(scene), stages=store.stages, files=files(out)
    )
    (out / "manifest.json").write_bytes(encode(manifest))
    return dict(
        scene=manifest["scene"],
        stages={
            k: dict(hit=v["hit"], ms=v["elapsed_ms"]) for k, v in store.stages.items()
        },
    )


def check(path):
    from .quality import verify

    scene = validate(read(path / "scene.json"))
    manifest = read(path / "manifest.json")
    actual = files(path)
    del actual["manifest.json"]
    if manifest["files"] != actual or manifest["scene"] != inspect(scene):
        raise Invalid("manifest", "kit differs from its published inventory")
    return verify(path)


def run(a):
    if a.command == "doctor":
        return doctor()
    if a.command in ("explain", "profile"):
        return read(
            a.input / ("manifest.json" if a.command == "explain" else "geometry.json")
        )
    if a.command == "compare":
        from .quality import compare

        if not a.out:
            return compare(a.input, a.other)
        with publish(a.out) as out:
            metrics = compare(a.input, a.other, out)
            (out / "comparison.json").write_bytes(encode(metrics))
        return metrics
    if a.command == "validate" and a.input.is_dir():
        return check(a.input)
    if a.command == "vary":
        from .family import family

        with publish(a.out) as out:
            return family(read(a.input), out, a.count, a.scenario, a.width)
    scene = load(a)
    if a.command in ("inspect", "validate"):
        return inspect(scene)
    with publish(a.out) as out:
        if a.command == "resolve":
            (out / "scene.json").write_bytes(encode(scene))
            return inspect(scene)
        if a.command == "material":
            from .materials import preview

            if a.name not in scene["materials"]:
                raise Invalid("material", "unknown finish")
            return preview(scene["materials"][a.name], out)
        return cook(a, scene, out)


def main():
    parser = Parser(
        prog="casa-prisma", epilog="See docs/casa/README.md for the Mac workflow."
    )
    subs = parser.add_subparsers(dest="command", required=True)
    for name in (
        "doctor",
        "inspect",
        "resolve",
        "validate",
        "build",
        "render",
        "profile",
        "explain",
        "compare",
        "vary",
        "material",
    ):
        p = subs.add_parser(name)
        if name == "doctor":
            continue
        p.add_argument("input", type=Path)
        if name in ("profile", "explain"):
            continue
        if name == "compare":
            p.add_argument("other", type=Path)
            p.add_argument("--out", type=Path)
            continue
        p.add_argument(
            "--scenario",
            default="rationed",
            choices=("emergency", "rationed", "restored"),
        )
        if name != "vary":
            p.add_argument("--variant", type=int, default=0)
        if name in ("inspect", "validate"):
            continue
        p.add_argument("--out", type=Path, required=True)
        if name == "material":
            p.add_argument("name")
        if name == "vary":
            p.add_argument("--count", type=int, default=100)
            p.add_argument("--width", type=int, default=0)
        if name in ("build", "render"):
            p.add_argument("--width", type=int, default=960)
            p.add_argument("--cache", type=Path, default=ROOT / "build/casa-cache")
        if name == "render":
            p.add_argument("--style", choices=STYLES + ("all",), default="all")
        if name == "build":
            p.add_argument("--astc", action="store_true")
            p.add_argument("--drive", action="store_true")
            p.add_argument("--engine", type=Path)
    try:
        a = parser.parse_args()
        if getattr(a, "out", None) and os.path.lexists(a.out):
            raise FileExistsError(f"Choose a fresh destination: {a.out}")
        result = run(a)
        print(json.dumps(dict(ok=True, result=result), allow_nan=False))
    except (
        OSError,
        ValueError,
        KeyError,
        subprocess.CalledProcessError,
        RuntimeError,
        OverflowError,
        ImportError,
    ) as exc:
        print(
            json.dumps(
                dict(
                    ok=False,
                    code=type(exc).__name__,
                    field=getattr(exc, "field", None),
                    message=str(exc),
                )
            )
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
