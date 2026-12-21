"""Offline scene review. Share one ray pass between physical and painted views."""

from functools import lru_cache
from hashlib import sha256
import io
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image, ImageFilter

from .geometry import triangles
from .materials import sample

ROOT = Path(__file__).resolve().parents[1]


def _executable():
    source = Path(__file__).with_name("trace.cpp")
    digest = sha256(source.read_bytes())
    for p in sorted((ROOT / "include/prisma").glob("*.hpp")):
        digest.update(p.read_bytes())
    target = ROOT / "build" / ("trace-" + digest.hexdigest()[:16])
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=target.parent) as t:
            tmp = Path(t) / "trace"
            subprocess.run(
                [
                    "c++",
                    "-std=c++20",
                    "-O3",
                    "-ffp-contract=off",
                    "-pthread",
                    "-I",
                    ROOT / "include",
                    source,
                    "-o",
                    tmp,
                ],
                check=True,
            )
            os.replace(tmp, target)
    return target


def _packet(scene, width, height, spp):
    out = io.BytesIO()

    def integers(*a):
        out.write(struct.pack(f"<{len(a)}i", *a))

    def floats(a):
        out.write(np.asarray(a, dtype="<f4").tobytes())

    integers(width, height, spp)
    cam = scene["camera"]
    floats([*cam["eye"], *cam["target"], cam["fov"]])
    for key in ("sky", "ambient", "sun", "sunlight"):
        floats(scene["environment"][key])
    integers(len(scene["lights"]))
    for light in scene["lights"]:
        floats([*light["position"], *light["color"], light["power"], light["size"]])
    names = {k: i for i, k in enumerate(scene["materials"])}
    integers(len(names))
    for name, mat in scene["materials"].items():
        extent = np.max(
            [p["size"] for p in scene["parts"] if p["material"] == name] or [[1] * 3],
            axis=0,
        )
        floats([*mat["emission"], mat["opacity"], *extent])
        # Bound the preview cost independently of the number of repeated parts.
        dim = 40 if mat.get("graph") else 1
        integers(dim)
        axis = np.linspace(-0.5, 0.5, dim)
        xyz = np.stack(np.meshgrid(axis, axis, axis, indexing="ij")[::-1], axis=-1)
        color, rough, metal = sample(mat, xyz * extent)
        floats(np.concatenate([color, rough[..., None], metal[..., None]], axis=-1))
    primitives = list(triangles(scene))
    integers(len(primitives))
    for pos, nrm, idx, part, local in primitives:
        idx = np.asarray(idx, dtype="<i4").reshape(-1, 3)
        integers(names[part["material"]], len(pos), len(idx))
        floats(np.concatenate([pos, nrm, local], axis=1))
        out.write(idx.tobytes())
    return out.getvalue()


@lru_cache(maxsize=1)
def _trace(executable, payload, width, height):
    data = subprocess.run(
        [executable], input=payload, stdout=subprocess.PIPE, check=True
    ).stdout
    frame = np.frombuffer(data, dtype="<f4").reshape(height, width, 11)
    if not np.isfinite(frame).all():
        raise ValueError("non-finite light transport")
    return frame


def _display(linear):
    x = np.maximum(linear, 0)
    a = np.clip(x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14), 0, 1)
    return np.where(a < 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055)


def _rgb(a):
    return Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8))


def render(scene: dict, out: Path, style: str, size: int = 960) -> Path:
    """Render a 2.16:1 landscape view, save shared first-surface passes."""
    if style != "physical":
        raise ValueError("unknown style " + style)
    if not 32 <= size <= 4096:
        raise ValueError("width outside 32..4096")
    height = 2 * round(size / 4.32)
    packet = _packet(scene, size, height, 8)
    frame = _trace(_executable(), packet, size, height)
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out / "passes.npz",
        linear=frame[:, :, :3],
        distance=frame[:, :, 3],
        normal=frame[:, :, 4:7],
        object_id=frame[:, :, 7].astype(np.uint16),
    )
    linear = frame[:, :, :3]
    glow = _rgb((linear - 0.7) * 0.7).filter(ImageFilter.GaussianBlur(size / 95))
    color = _display(linear + np.asarray(glow, dtype=np.float32) * 0.42 / 255)
    path = out / (style + ".png")
    _rgb(color).save(path)
    return path
