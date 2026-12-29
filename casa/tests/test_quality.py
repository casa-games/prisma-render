"""Known plate pairs and deliberate breakage of a compiled kit."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

from casa.geometry import build
from casa.quality import compare, verify


class Quality(unittest.TestCase):
    def test_known_deltas(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a, b = root / "a.png", root / "b.png"
            Image.new("RGB", (9, 13), "black").save(a)
            Image.new("RGB", (9, 13), "white").save(b)
            same = compare(a, a)
            self.assertEqual(same["ssim"], 1)
            self.assertIsNone(same["psnr_db"])
            self.assertEqual(same["delta_e76"], 0)
            report = compare(a, b, root)
            json.dumps(report, allow_nan=False)
            self.assertEqual(report["changed_pixels"], 9 * 13)
            self.assertEqual(report["mae"], 255)
            self.assertEqual(report["psnr_db"], 0)
            self.assertAlmostEqual(report["delta_e76"], 100, places=4)
            self.assertAlmostEqual(report["ssim"], 0.0001 / 1.0001)
            with Image.open(root / "difference.png") as heat:
                self.assertEqual(heat.getpixel((0, 0)), (255, 255, 255))
            Image.new("RGB", (1, 1)).save(b)
            with self.assertRaisesRegex(ValueError, "dimensions"):
                compare(a, b)
            Image.new("RGBA", (9, 13)).save(b)
            with self.assertRaisesRegex(ValueError, "transparency"):
                compare(a, b)

    def test_kit(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene = dict(
                materials=dict(
                    panel=dict(
                        color=[0.2, 0.3, 0.5],
                        metallic=0,
                        roughness=0.7,
                        opacity=1,
                        emission=[0, 0, 0],
                    )
                ),
                parts=[
                    dict(
                        id="pane",
                        shape="box",
                        center=[0, 0, 0],
                        rotation=[0, 0, 0],
                        size=[1, 1, 0.2],
                        material="panel",
                        lod=1,
                        role="window",
                    )
                ],
            )
            (root / "scene.json").write_text(json.dumps(scene))
            build(scene, root)
            for name, tint in [
                ("physical", "blue"),
                ("ink", "green"),
                ("gouache", "red"),
            ]:
                Image.new("RGB", (9, 7), tint).save(root / (name + ".png"))
            passes = dict(
                object_id=np.ones((7, 9), int),
                normal=np.tile([0, 0, 1], (7, 9, 1)),
                linear=np.ones((7, 9, 3)),
                distance=np.ones((7, 9)),
            )
            np.savez(root / "passes.npz", **passes)
            self.assertEqual(verify(root)["visible_parts"], 1)
            for value in (-1, 2, 0.5):
                with self.subTest(object_id=value):
                    bad = dict(passes, object_id=np.full((7, 9), value))
                    np.savez(root / "passes.npz", **bad)
                    with self.assertRaisesRegex(ValueError, "object ID"):
                        verify(root)
            passes["distance"][0, 0] = np.nan
            np.savez(root / "passes.npz", **passes)
            with self.assertRaisesRegex(ValueError, "distance"):
                verify(root)
            scene["parts"][0]["center"][0] = 1
            (root / "scene.json").write_text(json.dumps(scene))
            with self.assertRaisesRegex(ValueError, "placement"):
                verify(root)
