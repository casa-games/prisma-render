"""Metric primitive charts shared by the reference renderer and GLB compiler."""

import json
import math
import struct
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image


@dataclass
class Chart:
    positions: np.ndarray
    normals: np.ndarray
    tangents: np.ndarray
    indices: np.ndarray
    uv: np.ndarray
    extent: tuple[float, float]
    # Affine projection for planar faces, strip interpolation for cylinder walls.
    plane: tuple | None = None

    def sample_points(self, w, h):
        u = np.linspace(0, 1, w, dtype=np.float32)
        v = np.linspace(0, 1, h, dtype=np.float32)
        if self.plane is not None:
            o, t, b = self.plane
            return o + t * u[None, :, None] + b * v[:, None, None]
        ring = self.positions[::2]
        strip = np.stack(
            [np.interp(u, self.uv[::2, 0], ring[:, axis]) for axis in range(3)], axis=1
        )
        strip = np.broadcast_to(strip, (h, w, 3)).astype(np.float32)
        strip[:, :, 1] += v[:, None] * self.extent[1]
        return strip


def _plane(center, t, b, segments=0):
    width, height = np.linalg.norm(t), np.linalg.norm(b)
    unit = t / width
    normal = np.cross(unit, b / height)
    origin = center - (t + b) * 0.5
    if segments:
        theta = np.arange(segments) * math.tau / segments
        ring = np.stack([np.cos(theta), np.sin(theta)], axis=1) * 0.5 + 0.5
        uv = np.vstack(([0.5, 0.5], ring))
        indices = [(0, i + 1, (i + 1) % segments + 1) for i in range(segments)]
    else:
        uv = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float)
        indices = [(0, 1, 2), (0, 2, 3)]
    pos = origin + uv[:, 0:1] * t + uv[:, 1:2] * b
    return Chart(
        pos,
        np.tile(normal, (len(pos), 1)),
        np.tile(unit, (len(pos), 1)),
        np.array(indices),
        uv,
        (width, height),
        (origin, t, b),
    )


def _charts(shape, size, lod):
    x, y, z = np.diag(size)
    if shape == "box":
        for sign in (1, -1):
            yield _plane(z * sign / 2, x * sign, y)
            yield _plane(x * sign / 2, -z * sign, y)
            yield _plane(y * sign / 2, x, -z * sign)
    elif shape == "cylinder":
        n = 12 if lod else 32
        theta = np.arange(n) * math.tau / n
        ring = (np.sin(theta[:, None]) * x + np.cos(theta[:, None]) * z) / 2
        tangent = np.cos(theta[:, None]) * x - np.sin(theta[:, None]) * z
        tangent /= np.linalg.norm(tangent, axis=1)[:, None]
        ring = np.vstack((ring, ring[:1]))
        tangent = np.repeat(np.vstack((tangent, tangent[:1])), 2, axis=0)
        normal = np.cross(tangent, [0, 1, 0])
        pos = np.repeat(ring, 2, axis=0) + np.tile([-y / 2, y / 2], (n + 1, 1))
        idx = []
        for i in range(0, 2 * n, 2):
            idx.extend([(i, i + 2, i + 3), (i, i + 3, i + 1)])
        arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(ring, axis=0), axis=1))]
        uv = np.stack([np.repeat(arc / arc[-1], 2), np.tile([0, 1], n + 1)], axis=1)
        yield Chart(pos, normal, tangent, np.array(idx), uv, (arc[-1], size[1]))
        for sign in (1, -1):
            yield _plane(y * sign / 2, x, -z * sign, n)
    else:
        raise ValueError(f"unexpected shape {shape}")


def _quaternion(rotation):
    rx, ry, rz = (a / 2 for a in rotation)
    sx, sy, sz = map(math.sin, (rx, ry, rz))
    cx, cy, cz = map(math.cos, (rx, ry, rz))
    return [
        sx * cy * cz - cx * sy * sz,
        cx * sy * cz + sx * cy * sz,
        cx * cy * sz - sx * sy * cz,
        cx * cy * cz + sx * sy * sz,
    ]


def _basis(rotation):
    x, y, z, w = _quaternion(rotation)
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
        ]
    )


def _key(part):
    return part["shape"], tuple(part["size"]), part["material"]


def _parts(scene, lod):
    for part in scene["parts"]:
        if part["lod"] >= lod:
            yield part


def _flatten(charts):
    offsets = np.cumsum([0] + [len(c.positions) for c in charts[:-1]])
    return (
        np.vstack([c.positions for c in charts]),
        np.vstack([c.normals for c in charts]),
        np.vstack([c.indices + i for c, i in zip(charts, offsets)]).astype(np.int32),
    )


def triangles(scene, lod=0):
    """Yield world positions, world normals, triangle indices, source part and local positions."""
    cache = {}
    for part in _parts(scene, lod):
        shape, size, _ = _key(part)
        if (shape, size) not in cache:
            cache[shape, size] = _flatten(list(_charts(shape, size, lod)))
        pos, nrm, idx = cache[shape, size]
        basis = _basis(part["rotation"])
        yield (
            (pos @ basis.T + part["center"]).astype(np.float32),
            (nrm @ basis.T).astype(np.float32),
            idx,
            part,
            pos.astype(np.float32),
        )


# A chart reserves its own aligned ASTC blocks at both supported mip levels.
# Four replicated edge pixels at full resolution leave two after minification.
PAD = 4
BLOCK = 12


def _pack(charts, materials, lod):
    density = 32 >> lod
    cap = 512 >> lod
    limit = 2048 >> lod
    while density >= 1:
        tiles = []
        for key, group in charts.items():
            varying = materials[key[2]].get("graph")
            for i, c in enumerate(group):
                w, h = [
                    max(2, min(cap, 1 + math.ceil(ext * density))) if varying else 2
                    for ext in c.extent
                ]
                aw, ah = [
                    math.ceil((size + 2 * PAD) / BLOCK) * BLOCK for size in (w, h)
                ]
                tiles.append((key, i, w, h, aw, ah))
        tiles.sort(key=lambda row: (-row[5], -row[4]))
        side = max(64, 1 << (max(max(row[4:]) for row in tiles) - 1).bit_length())
        while side <= limit:
            layout = {}
            x = y = height = 0
            for key, i, w, h, aw, ah in tiles:
                if x + aw > side:
                    y += height
                    x = height = 0
                if y + ah > side:
                    break
                layout[key, i] = (x, y, w, h, aw, ah)
                x += aw
                height = max(height, ah)
            else:
                return side, density, layout
            side *= 2
        density //= 2
    raise ValueError(f"LOD {lod} exceeds the {limit}px atlas budget")


def _srgb(rgb):
    return np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)


def _byte(a):
    return np.rint(np.clip(a, 0, 1) * 255).astype(np.uint8)


def _atlas(charts, materials, side, layout):
    from .materials import sample

    color = np.zeros((side, side, 3), np.uint8)
    mr = np.zeros_like(color)
    mapped = {}
    for key, group in charts.items():
        coords = []
        for i, c in enumerate(group):
            x, y, w, h, aw, ah = layout[key, i]
            rgb, rough, metal = sample(materials[key[2]], c.sample_points(w, h))
            data = np.stack([np.ones_like(rough), rough, metal], axis=-1)
            for atlas, block in ((color, _srgb(rgb)), (mr, data)):
                if not np.isfinite(block).all():
                    raise ValueError(f"non-finite surface: {key[2]}")
                atlas[y : y + ah, x : x + aw] = np.pad(
                    _byte(block),
                    ((PAD, ah - h - PAD), (PAD, aw - w - PAD), (0, 0)),
                    mode="edge",
                )
            coords.append(
                (c.uv * [w - 1, h - 1] + [x + PAD + 0.5, y + PAD + 0.5]) / side
            )
        mapped[key] = np.vstack(coords)
    return color, mr, mapped


class _GLB:
    def __init__(self):
        self.data = bytearray()
        self.doc = {
            "asset": {"version": "2.0", "generator": "Casa Games"},
            "scene": 0,
            "scenes": [{"nodes": []}],
            "nodes": [],
            "meshes": [],
            "bufferViews": [],
            "accessors": [],
            "images": [],
            "textures": [],
            "materials": [],
            "samplers": [
                dict(magFilter=9729, minFilter=9729, wrapS=33071, wrapT=33071)
            ],
        }

    def view(self, data, **fields):
        self.data.extend(bytes(-len(self.data) % 4))
        views = self.doc["bufferViews"]
        views.append(
            dict(buffer=0, byteOffset=len(self.data), byteLength=len(data), **fields)
        )
        self.data.extend(data)
        return len(views) - 1

    def accessor(self, a, *, position=False, index=False):
        arr = np.asarray(a, dtype="<u2" if index else "<f4")
        view = self.view(arr.tobytes(), target=34963 if index else 34962)
        item = dict(
            bufferView=view,
            componentType=5123 if index else 5126,
            type="SCALAR" if index else f"VEC{arr.shape[1]}",
            count=arr.size if index else len(arr),
        )
        if position:
            lower, upper = np.minmax(arr, axis=0)
            item.update(min=lower.tolist(), max=upper.tolist())
        self.doc["accessors"].append(item)
        return len(self.doc["accessors"]) - 1

    def image(self, rgb, name):
        png = BytesIO()
        Image.fromarray(rgb).save(png, format="PNG")
        self.doc["textures"].append(dict(source=len(self.doc["images"]), sampler=0))
        self.doc["images"].append(
            dict(name=name, mimeType="image/png", bufferView=self.view(png.getvalue()))
        )

    def material(self, name, m):
        pbr = dict(
            baseColorFactor=[1, 1, 1, m["opacity"]],
            baseColorTexture={"index": 0},
            metallicRoughnessTexture={"index": 1},
        )
        item = dict(name=name, pbrMetallicRoughness=pbr)
        if m["opacity"] < 1:
            item.update(alphaMode="BLEND", doubleSided=True)
        strength = max(1, *m["emission"])
        item["emissiveFactor"] = [c / strength for c in m["emission"]]
        if strength > 1:
            ext = "KHR_materials_emissive_strength"
            self.doc["extensionsUsed"] = [ext]
            item["extensions"] = {ext: dict(emissiveStrength=strength)}
        self.doc["materials"].append(item)
        return len(self.doc["materials"]) - 1

    def mesh(self, group, uv, slot):
        pos, nrm, idx = _flatten(group)
        t = np.vstack([c.tangents for c in group])
        attrs = dict(
            POSITION=self.accessor(pos, position=True),
            NORMAL=self.accessor(nrm),
            TEXCOORD_0=self.accessor(uv),
            TANGENT=self.accessor(np.column_stack((t, np.ones(len(t))))),
        )
        prim = dict(
            attributes=attrs,
            indices=self.accessor(idx, index=True),
            material=slot,
            mode=4,
        )
        self.doc["meshes"].append(dict(primitives=[prim]))
        return len(self.doc["meshes"]) - 1

    def node(self, part, mesh):
        self.doc["scenes"][0]["nodes"].append(len(self.doc["nodes"]))
        self.doc["nodes"].append(
            dict(
                name=part["id"],
                mesh=mesh,
                translation=part["center"],
                rotation=_quaternion(part["rotation"]),
                extras={"role": part["role"]},
            )
        )

    def encode(self):
        self.doc["buffers"] = [dict(byteLength=len(self.data))]
        head = json.dumps(self.doc, separators=(",", ":"), allow_nan=False).encode()
        head += b" " * (-len(head) % 4)
        self.data.extend(bytes(-len(self.data) % 4))
        return (
            struct.pack(
                "<4sIII4s",
                b"glTF",
                2,
                28 + len(head) + len(self.data),
                len(head),
                b"JSON",
            )
            + head
            + struct.pack("<I4s", len(self.data), b"BIN\x00")
            + self.data
        )


def _build_level(scene, out, lod, astc):
    parts = list(_parts(scene, lod))
    if not parts:
        raise ValueError(f"LOD {lod} has no parts")
    charts = {
        key: list(_charts(key[0], key[1], lod))
        for key in dict.fromkeys(map(_key, parts))
    }
    side, density, layout = _pack(charts, scene["materials"], lod)
    color, mr, mapped = _atlas(charts, scene["materials"], side, layout)
    writer = _GLB()
    writer.image(color, "baseColor")
    writer.image(mr, "metallicRoughness")
    slots = {}
    meshes = {}
    for key, group in charts.items():
        name = key[2]
        if name not in slots:
            slots[name] = writer.material(name, scene["materials"][name])
        meshes[key] = writer.mesh(group, mapped[key], slots[name])
    for part in parts:
        writer.node(part, meshes[_key(part)])
    stem = "model-lod1" if lod else "model"
    target = out / (stem + ".glb")
    body = writer.encode()
    target.write_bytes(body)
    result = dict(
        file=target.name,
        bytes=len(body),
        triangles=sum(len(c.indices) for p in parts for c in charts[_key(p)]),
        meshes=len(meshes),
        instances=len(parts),
        vertices=sum(len(c.positions) for group in charts.values() for c in group),
        charts=len(layout),
        atlas_size=side,
        texels_per_metre=density,
        chart_pixels=sum(w * h for _, _, w, h, _, _ in layout.values()),
        allocated_pixels=sum(aw * ah for *_, aw, ah in layout.values()),
    )
    if astc:
        result["astc"] = _compress(color, mr, out, stem)
    return result


def build(scene: dict, out: Path, astc=False):
    out.mkdir(parents=True, exist_ok=True)
    return {
        name: _build_level(scene, out, lod, astc)
        for lod, name in enumerate(("near", "far"))
    }


def _half(img, srgb):
    """Box filter in linear light. Aligned padded charts isolate this level."""
    a = img.astype(np.float32) / 255
    if srgb:
        a = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    n = len(img) // 2
    a = a.reshape(n, 2, n, 2, 3).mean(axis=(1, 3))
    return _byte(_srgb(a) if srgb else a)


def _compress(color, mr, out, stem):
    # Contiguous raw blocks for direct GPU upload. No GLB vendor extension.
    import astc_encoder as ac

    blob = bytearray()
    manifest = {"version": 1, "file": stem + ".astc.bin", "textures": []}
    swizzle = ac.ASTCSwizzle.from_str("RGBA")
    for name, img, srgb in [
        ("baseColor", color, True),
        ("metallicRoughness", mr, False),
    ]:
        profile = ac.ASTCProfile.LDR_SRGB if srgb else ac.ASTCProfile.LDR
        ctx = ac.ASTCContext(
            ac.ASTCConfig(profile, 6, 6, quality=ac.ASTCQualityPreset.FAST)
        )
        spec = dict(
            slot=name, format="astc_6x6_srgb" if srgb else "astc_6x6_ldr", levels=[]
        )
        for level, a in enumerate((img, _half(img, srgb))):
            side = len(a)
            rgba = Image.fromarray(a).convert("RGBA").tobytes()
            source = ac.ASTCImage(ac.ASTCType.U8, side, side, data=rgba)
            encoded = ctx.compress(source, swizzle)
            stride = 16 * math.ceil(side / 6)
            if len(encoded) != stride * math.ceil(side / 6):
                raise ValueError("ASTC payload length mismatch")
            spec["levels"].append(
                dict(
                    level=level,
                    width=side,
                    height=side,
                    offset=len(blob),
                    bytes=len(encoded),
                    bytes_per_row=stride,
                )
            )
            blob.extend(encoded)
        manifest["textures"].append(spec)
    (out / manifest["file"]).write_bytes(blob)
    path = out / (stem + ".astc.json")
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    return dict(manifest=path.name, bytes=len(blob), rgba8_bytes=10 * len(color) ** 2)
