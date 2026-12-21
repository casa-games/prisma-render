"""Field graph in local metres. Color values are linear RGB."""

import numpy as np


def sample(mat, xyz):
    xyz = np.asarray(xyz, dtype=np.float32)
    shape = xyz.shape[:-1]
    color = np.broadcast_to(np.array(mat["color"], np.float32), xyz.shape).copy()
    rough = np.full(shape, mat["roughness"], np.float32)
    metal = np.full(shape, mat["metallic"], np.float32)
    fields = {}
    for node in mat.get("graph", []):
        op = node["op"]
        if op == "noise":
            f = noise(xyz * np.array(node["frequency"], np.float32), node["seed"])
        elif op == "height":
            f = (xyz[..., 1] - node["low"]) / (node["high"] - node["low"])
        elif op == "mix":
            f = (
                fields[node["a"]] * (1 - node["weight"])
                + fields[node["b"]] * node["weight"]
            )
        elif op == "mask":
            t = np.clip(
                (fields[node["source"]] - node["low"]) / (node["high"] - node["low"]),
                0,
                1,
            )
            f = t * t * (3 - 2 * t)
        elif op == "coat":
            w = fields[node["mask"]] * node["amount"]
            color += w[..., None] * (np.asarray(node["color"], np.float32) - color)
            rough += w * (node["roughness"] - rough)
            metal += w * (node["metallic"] - metal)
            continue
        else:
            raise ValueError("Unknown operation " + op)
        fields[node["id"]] = np.clip(f, 0, 1)
    return color, rough, metal


def noise(p, seed):
    """Interpolated value noise. Integer hashes keep neighboring samples coherent."""
    cell = np.floor(p).astype(np.int64)
    t = (p - cell).astype(np.float32)
    t = t * t * (3 - 2 * t)
    out = np.zeros(p.shape[:-1], np.float32)
    for corner in range(8):
        h = np.full(p.shape[:-1], seed, np.int64)
        weight = 1
        for i, k in enumerate((73856093, 19349663, 83492791)):
            bit = (corner >> i) & 1
            h ^= (cell[..., i] + bit) * k
            weight = weight * (t[..., i] if bit else 1 - t[..., i])
        h = ((h ^ (h >> 16)) * 0x45D9F3B) & 0xFFFFFFFF
        h = ((h ^ (h >> 16)) * 0x45D9F3B) & 0xFFFFFFFF
        out += weight * ((h ^ (h >> 16)) / 4294967295)
    return out


def preview(mat, out):
    """One square metre of the finish on the XY plane, independent of lighting."""
    from PIL import Image

    axis = np.linspace(-0.5, 0.5, 512)
    x, y = np.meshgrid(axis, -axis)
    color, rough, metal = sample(mat, np.stack((x, y, x * 0), axis=-1))
    srgb = np.where(
        color <= 0.0031308, color * 12.92, 1.055 * color ** (1 / 2.4) - 0.055
    )
    for name, a in [("color", srgb), ("metallic", metal), ("roughness", rough)]:
        Image.fromarray((np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)).save(
            out / (name + ".png")
        )
    return dict(
        roughness=[float(rough.min()), float(rough.max())],
        metallic=[float(metal.min()), float(metal.max())],
    )
