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
from .materials import noise, sample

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


def _edge(frame, parts):
    """Thin surface breaks. Color alone misses dark silhouettes."""
    palette = {
        name: i + 1 for i, name in enumerate(sorted({p["material"] for p in parts}))
    }
    material_ids = np.array([0] + [palette[p["material"]] for p in parts], np.uint16)
    ids = material_ids[frame[:, :, 7].astype(np.uint16)]
    n = frame[:, :, 4:7]
    z = frame[:, :, 3]
    edge = np.zeros_like(z)
    for axis in (0, 1):
        adjacent = np.roll(frame, 1, axis)
        gap = np.abs(z - adjacent[:, :, 3])
        crease = np.maximum(0, 1 - (n * adjacent[:, :, 4:7]).sum(axis=-1))
        lines = np.maximum(gap / np.maximum(0.04, z * 0.035), crease * 1.8)
        lines = np.maximum(lines, (ids != np.roll(ids, 1, axis)) * 0.58)
        lines[(ids == 0) & (adjacent[:, :, 7] == 0)] = 0
        if axis == 0:
            lines[0] = 0
        else:
            lines[:, 0] = 0
        edge = np.maximum(edge, lines)
    return np.minimum(1, edge)


def _paint(color, frame, style, parts):
    edges = _edge(frame, parts)
    mask = frame[:, :, 7] > 0
    light = (color * np.array([0.26, 0.6, 0.14], dtype=np.float32)).sum(-1)
    if style == "ink":
        # Discrete value groups preserve colored highlights. Use geometry for
        # contours and keep the celestial background continuous.
        bands = np.array([0.065, 0.155, 0.28, 0.415, 0.585, 0.775, 0.95], np.float32)
        # Group the dry fill independently of pixel-scale sample noise.
        filtered = (
            np.asarray(
                Image.fromarray((light * 255).astype(np.uint8)).filter(
                    ImageFilter.GaussianBlur(0.67)
                ),
                np.float32,
            )
            / 255
        )
        stepped = bands[np.minimum(6, (filtered * 7).astype(np.int32))]
        luma = 0.27 * light + 0.73 * stepped
        out = luma[:, :, None] + (color - light[:, :, None]) * 1.28
        out += np.array([0.012, 0.018, 0.048], np.float32)
        out = np.where(mask[:, :, None], out, color)
        ink = np.array([0.026, 0.036, 0.087], np.float32)
        edges = (
            np.asarray(
                Image.fromarray((edges * 255).astype(np.uint8)).filter(
                    ImageFilter.GaussianBlur(0.45)
                ),
                np.float32,
            )
            / 255
        )
        strength = (edges * (1 - light * 0.55) * 0.91)[:, :, None]
        return out * (1 - strength) + ink * strength

    # Broken gouache strokes. Modulate dry pigment with surface coordinates
    # so it follows parts between cameras. Use a wider brush for the sky.
    x, y, z = frame[:, :, 8:11].transpose(2, 0, 1)
    a = x * 0.73 + z * 0.43
    b = y + 0.16 * z + 0.17 * x
    irregular = noise(np.stack([a * 1.5, b * 3, z], -1), 170)
    stroke = noise(np.stack([a * 3, b * 18 + 2 * irregular, z], -1), 321) - 0.5
    tooth = np.sin(273 * a + np.sin(b * 126)) * np.cos(b * 247 + np.cos(a * 273))
    pigment = (stroke * 0.28 + tooth * 0.049 + (irregular - 0.5) * 0.073) * mask
    catch = np.clip((light - 0.38) * 1.64, 0, 1)
    wash = (
        np.asarray(
            _rgb(color).filter(
                ImageFilter.GaussianBlur(max(0.85, color.shape[1] / 720))
            ),
            np.float32,
        )
        / 255
    )
    broad = (
        np.asarray(
            _rgb(color).filter(ImageFilter.GaussianBlur(max(3, color.shape[1] / 152))),
            np.float32,
        )
        / 255
    )
    softened = color * 0.47 + wash * 0.41 + broad * 0.12
    cool = np.array([0.148, 0.105, 0.172], np.float32)
    warm = np.array([1, 0.81, 0.55], np.float32)
    out = (
        softened * (0.81 + pigment[:, :, None])
        + cool * 0.38
        + catch[:, :, None] * warm * 0.29
    )
    out += (out - light[:, :, None]) * 0.13
    out = out * (1 - 0.24 * edges[:, :, None]) + 0.13 * cool * edges[:, :, None]
    return out


def _bake(scene, packet, out):
    """Camera-independent diffuse transfer around the nearest roadway."""
    road = scene.get("road", {})
    x0 = road.get("x", 0.0)
    half = road.get("width", 8.0) * 0.5
    length = min(64.0, road.get("length", 64.0))

    def grid(x, y, z):
        return np.stack(np.meshgrid(z, y, x, indexing="ij")[::-1], axis=-1).astype(
            "<f4"
        )

    probes = grid(
        np.linspace(min(-8.0, x0 - half), max(8.0, x0 + half), 11),
        [0.5, 2.5, 6.5],
        np.linspace(-length / 2, length / 2, 17),
    )
    ground = grid(
        np.linspace(x0 - half, x0 + half, 64),
        [0.025],
        np.linspace(-length / 2, length / 2, 256),
    )[:, 0]
    request = bytearray(packet)
    struct.pack_into("<i", request, 8, 0)
    request.extend(struct.pack("<ii", probes.size // 3, ground.size // 3))
    request.extend(probes.tobytes())
    request.extend(ground.tobytes())
    data = subprocess.run(
        [_executable()], input=request, stdout=subprocess.PIPE, check=True
    ).stdout
    rgb = np.frombuffer(data, dtype="<f4")
    if not np.isfinite(rgb).all() or rgb.min() < 0:
        raise ValueError("invalid baked irradiance")
    diffuse = rgb[: probes.size * 6].reshape(*probes.shape[:-1], 6, 3)
    lightmap = rgb[probes.size * 6 :].reshape(ground.shape)
    np.savez_compressed(
        out / "probes.npz",
        positions=probes,
        irradiance=diffuse,
        axes=np.array(
            [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]],
            np.float32,
        ),
        ground_positions=ground,
        ground_irradiance=lightmap,
    )
    _rgb(_display(lightmap / np.pi)).save(out / "ground.png")


STYLES = ("physical", "ink", "gouache")


def render_all(scene: dict, out: Path, size: int = 960) -> dict[str, Path]:
    """Develop three plates from one immutable light pass."""
    return _render_styles(scene, out, STYLES, size)


def render(scene: dict, out: Path, style: str, size: int = 960) -> Path:
    """Render a 2.16:1 landscape view, save shared first-surface passes."""
    if style not in STYLES:
        raise ValueError("unknown style " + style)
    return _render_styles(scene, out, [style], size)[style]


def _render_styles(scene, out, styles, size):
    if not 32 <= size <= 4096:
        raise ValueError("width outside 32..4096")
    height = 2 * round(size / 4.32)
    packet = _packet(scene, size, height, 16)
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
    hot = _rgb((linear - 0.43) * 0.92)
    # Two bloom scales keep nearby luminaires legible at small resolutions.
    glow = hot.filter(ImageFilter.GaussianBlur(size / 95))
    core = hot.filter(ImageFilter.GaussianBlur(size / 375))
    color = _display(
        linear
        + np.asarray(glow, dtype=np.float32) * 0.52 / 255
        + np.asarray(core, dtype=np.float32) * 0.24 / 255
    )
    if styles == STYLES:
        _bake(scene, packet, out)
    paths = {}
    for style in styles:
        plate = (
            color
            if style == "physical"
            else _paint(color, frame, style, scene["parts"])
        )
        path = out / (style + ".png")
        _rgb(plate).save(path)
        paths[style] = path
    return paths
