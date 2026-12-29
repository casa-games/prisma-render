"""Visual measurements for opaque sRGB review plates and Casa kit invariants."""

import hashlib
import json
import math
from pathlib import Path
import struct

import numpy as np
from PIL import Image


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _read(path):
    with Image.open(path) as image:
        _check(image.format == "PNG", f"expected PNG: {path}")
        if image.has_transparency_data:
            _check(
                image.convert("RGBA").getchannel("A").getextrema() == (255, 255),
                f"composite transparency before comparing {path}",
            )
        return np.asarray(image.convert("RGB"))


def _lab(rgb):
    # sRGB primaries, standard D65 observer, relative XYZ normalized to white.
    v = rgb / 255
    linear = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    xyz = linear @ np.array(
        [
            [0.4124564, 0.2126729, 0.0193339],
            [0.3575761, 0.7151522, 0.1191920],
            [0.1804375, 0.0721750, 0.9503041],
        ]
    )
    xyz /= [0.95047, 1, 1.08883]
    d = 6 / 29
    f = np.where(xyz > d**3, np.cbrt(xyz), xyz / (3 * d * d) + 4 / 29)
    x, y, z = np.moveaxis(f, -1, 0)
    return np.stack([116 * y - 16, 500 * (x - y), 200 * (y - z)], axis=-1)


def _blocks(rgb):
    y = rgb @ np.array([0.2126, 0.7152, 0.0722])
    h, w = y.shape
    y = np.pad(y, ((0, -h % 8), (0, -w % 8)), mode="edge")
    return y.reshape(len(y) // 8, 8, -1, 8).transpose(0, 2, 1, 3).reshape(-1, 64)


def _ssim(a, b):
    x, y = _blocks(a), _blocks(b)
    u, v = x.mean(axis=1), y.mean(axis=1)
    x -= u[:, None]
    y -= v[:, None]
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    return (
        (2 * u * v + c1)
        / (u * u + v * v + c1)
        * (2 * (x * y).mean(axis=1) + c2)
        / ((x * x + y * y).mean(axis=1) + c2)
    )


def _metrics(a, b):
    _check(a.shape == b.shape, "plate dimensions must match")
    h, w, _ = a.shape
    total = squared = de = sim = 0.0
    changed = blocks = 0
    for row in range(0, h, 64):
        first = a[row : row + 64].astype(np.float64)
        second = b[row : row + 64].astype(np.float64)
        diff = first - second
        total += np.abs(diff).sum()
        squared += (diff * diff).sum()
        changed += np.count_nonzero(diff.any(axis=2))
        de += np.linalg.norm(_lab(first) - _lab(second), axis=-1).sum()
        scores = _ssim(first, second)
        sim += scores.sum()
        blocks += len(scores)
    rmse = math.sqrt(squared / a.size)
    return dict(
        width=w,
        height=h,
        mae=float(total / a.size),
        rmse=rmse,
        psnr_db=20 * math.log10(255 / rmse) if rmse else None,
        ssim=float(sim / blocks),
        delta_e76=float(de / (w * h)),
        changed_pixels=int(changed),
    )


def compare(a: Path, b: Path, out: Path | None = None):
    x, y = _read(a), _read(b)
    result = _metrics(x, y)
    if out is not None:
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        intensity = np.abs(x.astype(np.int16) - y).max(axis=-1)
        # Fixed gain across runs. Black at 0, red by 32, yellow by 96, white at 255.
        rgb = np.stack(
            [8 * intensity, 4 * (intensity - 32), 1.61 * (intensity - 96)], axis=-1
        )
        target = out / "difference.png"
        _check(
            target.resolve() not in {Path(a).resolve(), Path(b).resolve()},
            "heatmap would replace input",
        )
        Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(target)
    return result


def _model(path, scene, lod):
    from .geometry import _quaternion

    blob = path.read_bytes()
    magic, version, total, n, tag = struct.unpack_from("<4sIII4s", blob)
    _check(
        (magic, version, total, tag) == (b"glTF", 2, len(blob), b"JSON"),
        f"bad GLB: {path}",
    )
    doc = json.loads(blob[20 : 20 + n])
    _check(
        struct.unpack_from("<I4s", blob, 20 + n) == (total - 28 - n, b"BIN\0"),
        "invalid binary chunk",
    )
    expected = [p for p in scene["parts"] if p["lod"] >= lod]
    _check(
        doc["scenes"][0]["nodes"] == list(range(len(expected))),
        "GLB scene membership mismatch",
    )
    triangles = 0
    for p, node in zip(expected, doc["nodes"], strict=True):
        _check(
            node["name"] == p["id"]
            and node["translation"] == p["center"]
            and node["rotation"] == _quaternion(p["rotation"]),
            f"placement mismatch: {p['id']}",
        )
        prim = doc["meshes"][node["mesh"]]["primitives"][0]
        mat = doc["materials"][prim["material"]]
        _check(mat["name"] == p["material"], f"material mismatch: {p['id']}")
        _check(
            {"POSITION", "NORMAL", "TANGENT", "TEXCOORD_0"}
            <= prim["attributes"].keys(),
            f"missing GLB attributes: {p['id']}",
        )
        count = doc["accessors"][prim["indices"]]["count"]
        _check(count > 0 and count % 3 == 0, "invalid index count")
        triangles += count // 3
    _check(len(doc["images"]) == 2, "expected two atlas images")
    for image in doc["images"]:
        view = doc["bufferViews"][image["bufferView"]]
        pos = 28 + n + view["byteOffset"]
        _check(blob[pos : pos + 8] == b"\x89PNG\r\n\x1a\n", "missing atlas payload")
    return dict(
        instances=len(expected),
        triangles=triangles,
        sha256=hashlib.sha256(blob).hexdigest(),
    )


def _video_samples(path):
    """Walk the single-track, 32-bit box layout emitted by Casa's FFmpeg job."""

    def scan(stream, end, chain):
        while stream.tell() < end:
            start = stream.tell()
            raw = stream.read(8)
            _check(len(raw) == 8, "truncated MP4 header")
            size, kind = struct.unpack(">I4s", raw)
            _check(8 <= size <= end - start, "invalid MP4 box bounds")
            if kind == chain[0]:
                if len(chain) == 1:
                    _check(size >= 20, "truncated MP4 sample count")
                    yield struct.unpack(">III", stream.read(12))[2]
                else:
                    yield from scan(stream, start + size, chain[1:])
            stream.seek(start + size)

    with path.open("rb") as stream:
        _check(stream.read(12)[4:8] == b"ftyp", "missing MP4 header")
        stream.seek(0)
        counts = list(
            scan(
                stream,
                path.stat().st_size,
                (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"stsz"),
            )
        )
    _check(len(counts) == 1, "expected a single MP4 track")
    return counts[0]


def _drive(out, model):
    stats = json.loads((out / "metal.json").read_text())
    _check(
        stats["glb"] == model["sha256"] and stats["triangles"] == model["triangles"],
        "Metal capture belongs to another model",
    )
    samples = stats["samples"]
    _check(
        _video_samples(out / "drive.mp4") == len(samples),
        "frame count disagrees with Metal capture",
    )
    stations = np.array([s["station"] for s in samples])
    _check(
        len(samples) > 1 and np.all(np.diff(stations) > 0),
        "drive station failed to advance",
    )
    _check(
        [s["tick"] for s in samples] == list(range(2, stats["ticks"] + 1, 2)),
        "missing simulation tick",
    )
    gpu = np.array([s["gpuMS"] for s in samples])
    _check(np.isfinite(gpu).all() and (gpu >= 0).all(), "invalid GPU timing")
    return dict(
        samples=len(samples),
        gpu_p95_ms=float(np.percentile(gpu, 95)),
        metres=float(stations[-1]),
    )


def verify(out: Path):
    """Check a complete local kit. Raise on an incomplete or inconsistent stage."""
    out = Path(out)
    scene = json.loads((out / "scene.json").read_text())
    near = _model(out / "model.glb", scene, 0)
    far = _model(out / "model-lod1.glb", scene, 1)
    _check(0 < far["triangles"] <= near["triangles"], "invalid LOD reduction")
    first = _read(out / "physical.png")
    h, w = first.shape[:2]
    with np.load(out / "passes.npz", allow_pickle=False) as data:
        ids = data["object_id"]
        distance = data["distance"]
        normal = data["normal"]
        linear = data["linear"]
        _check(
            ids.shape == distance.shape == (h, w)
            and normal.shape == linear.shape == first.shape,
            "pass dimensions differ from the developed image",
        )
        _check(np.issubdtype(ids.dtype, np.integer), "object ID must be an integer")
        lowest, highest = np.minmax(ids)
        _check(lowest >= 0 and highest <= len(scene["parts"]), "object ID outside scene")
        mask = ids != 0
        _check(mask.any(), "no visible geometry")
        _check(
            np.isfinite(distance).all()
            and (distance[mask] > 0).all()
            and (distance[~mask] == 0).all(),
            "distance disagrees with object mask",
        )
        _check(
            np.isfinite(normal).all()
            and np.allclose(np.linalg.norm(normal[mask], axis=1), 1, atol=0.001),
            "invalid surface normals",
        )
        _check(
            np.isfinite(linear).all() and linear.min() >= 0, "invalid scene radiance"
        )
    seen = {first.tobytes()}
    styles = {}
    for style in ["ink", "gouache"]:
        other = _read(out / (style + ".png"))
        _check(other.tobytes() not in seen, f"duplicate treatment: {style}")
        seen.add(other.tobytes())
        styles[style] = _metrics(first, other)
    result = dict(
        near=near,
        far=far,
        visible_parts=len(np.unique(ids[mask])),
        coverage=float(mask.mean()),
        relative_to_physical=styles,
    )
    if (out / "metal.json").exists() or (out / "drive.mp4").exists():
        result["drive"] = _drive(out, near)
    return result
