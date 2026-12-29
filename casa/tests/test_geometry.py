"""Metric chart, GLB layout and independent ASTC decode checks."""

import io
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest

import astc_encoder as ac
import numpy as np
from PIL import Image

from casa import geometry as g


def fixture():
    mat = dict(
        color=[0.15, 0.2, 0.45],
        roughness=0.35,
        metallic=0.8,
        opacity=0.9,
        emission=[3, 1, 0.25],
        graph=[
            dict(op="height", id="gradient", low=-1, high=1),
            dict(
                op="coat",
                id="paint",
                mask="gradient",
                amount=1,
                color=[1, 0.5, 0.25],
                roughness=0.7,
                metallic=0,
            ),
        ],
    )
    p = dict(
        id="rail",
        role="rib",
        shape="box",
        size=[1, 2, 1],
        center=[0, 2, 0],
        rotation=[0, 0, 0],
        material="metal",
        lod=1,
    )
    return dict(
        materials=dict(metal=mat),
        parts=[
            p,
            dict(p, id="rail2", center=[4, 0, 0], rotation=[0, 0, math.pi / 2]),
            dict(p, id="pipe", shape="cylinder", size=[0.4, 3, 0.2]),
            dict(p, id="bolt", lod=0, size=[0.01, 0.01, 0.01]),
        ],
    )


def open_glb(path):
    data = path.read_bytes()
    magic, version, total, n, tag = struct.unpack_from("<4sIII4s", data)
    assert (magic, version, total, tag) == (b"glTF", 2, len(data), b"JSON")
    doc = json.loads(data[20 : 20 + n])

    def view(idx):
        d = doc["bufferViews"][idx]
        start = 28 + n + d["byteOffset"]
        return data[start : start + d["byteLength"]]

    return doc, view


class GeometryTests(unittest.TestCase):
    def test_winding_tangent_and_uv(self):
        for shape in ["box", "cylinder"]:
            for c in g._charts(shape, [0.4, 3, 0.2], 0):
                tri = c.positions[c.indices]
                normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
                self.assertTrue(
                    ((normal * c.normals[c.indices[:, 0]]).sum(axis=1) > 0).all()
                )
                np.testing.assert_allclose(np.linalg.norm(c.tangents, axis=1), 1)
                np.testing.assert_allclose(
                    (c.normals * c.tangents).sum(axis=1), 0, atol=1e-6
                )
                uv = c.uv[c.indices]
                self.assertTrue((np.linalg.det(uv[:, 1:] - uv[:, :1]) > 0).all())
        ring = next(g._charts("cylinder", [0.4, 3, 0.2], 0))
        tex = ring.sample_points(129, 16)
        np.testing.assert_allclose(tex[:, 0], tex[:, -1])
        second = list(g.triangles(fixture()))[1]
        x, y, z = second[4].T
        np.testing.assert_allclose(second[0], np.column_stack((4 - y, x, z)))

    def test_chart_spacing_and_scale(self):
        box = ("box", (1, 2, 1), "metal")
        charts = {box: list(g._charts("box", box[1], 0))}
        side, density, tiles = g._pack(charts, fixture()["materials"], 0)
        self.assertEqual(density, 32)
        self.assertEqual(tiles[box, 0][2:4], (33, 65))
        occupied = np.zeros((side, side), bool)
        for x, y, w, h, aw, ah in tiles.values():
            self.assertFalse(occupied[y : y + ah, x : x + aw].any())
            self.assertTrue(w + 2 * g.PAD <= aw and h + 2 * g.PAD <= ah)
            self.assertTrue(all(v % 12 == 0 for v in (x, y, aw, ah)))
            occupied[y : y + ah, x : x + aw] = True

    def test_glb_and_compression(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            recipe = fixture()
            results = g.build(recipe, root, astc=True)
            self.assertEqual(results["near"]["meshes"], 3)
            self.assertEqual(results["far"]["instances"], 3)
            self.assertLess(results["far"]["triangles"], results["near"]["triangles"])
            model = root / "model.glb"
            expected = model.read_bytes()
            g.build(recipe, root)
            self.assertEqual(model.read_bytes(), expected)
            doc, view = open_glb(model)
            self.assertEqual(doc["nodes"][0]["mesh"], doc["nodes"][1]["mesh"])
            self.assertEqual(doc["materials"][0]["alphaMode"], "BLEND")
            self.assertEqual(doc["extensionsUsed"], ["KHR_materials_emissive_strength"])
            attrs = doc["meshes"][0]["primitives"][0]["attributes"]
            position = doc["accessors"][attrs["POSITION"]]
            xyz = np.frombuffer(view(position["bufferView"]), "<f4").reshape(-1, 3)
            self.assertEqual(position["min"], xyz.min(axis=0).tolist())
            self.assertEqual(position["max"], xyz.max(axis=0).tolist())
            uv = np.frombuffer(
                view(doc["accessors"][attrs["TEXCOORD_0"]]["bufferView"]), "<f4"
            ).reshape(-1, 2)
            self.assertTrue(((uv > 0) & (uv < 1)).all())
            manifest = json.loads((root / "model.astc.json").read_text())
            payload = (root / manifest["file"]).read_bytes()
            for i, spec in enumerate(manifest["textures"]):
                rgba = Image.open(
                    io.BytesIO(view(doc["images"][i]["bufferView"]))
                ).convert("RGBA")
                d = np.array(rgba)
                # Verify the actual packed front-face samples at y=-1 and y=1.
                a, b = (uv[[0, 2]] * len(d)).astype(int)
                expected = (
                    [
                        g._byte(g._srgb(np.array([0.15, 0.2, 0.45]))),
                        g._byte(g._srgb(np.array([1, 0.5, 0.25]))),
                    ]
                    if i == 0
                    else [[255, 89, 204], [255, 178, 0]]
                )
                np.testing.assert_allclose(
                    [d[y, x, :3] for x, y in (a, b)], expected, atol=1
                )
                profile = ac.ASTCProfile.LDR_SRGB if i == 0 else ac.ASTCProfile.LDR
                decoder = ac.ASTCContext(ac.ASTCConfig(profile, 6, 6))
                for level in spec["levels"]:
                    w = level["width"]
                    j = level["offset"]
                    img = ac.ASTCImage(ac.ASTCType.U8, w, w)
                    decoder.decompress(
                        payload[j : j + level["bytes"]],
                        img,
                        ac.ASTCSwizzle.from_str("RGBA"),
                    )
                    pixels = np.frombuffer(img.data, np.uint8).reshape(w, w, 4)
                    ref = (
                        g._half(d[:, :, :3], i == 0) if level["level"] else d[:, :, :3]
                    )
                    mask = ref.any(axis=2)
                    self.assertLess(
                        np.abs(pixels[:, :, :3].astype(float) - ref)[mask].mean(), 4
                    )
