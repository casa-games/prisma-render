"""The native smoke test exercises actual SwiftPM package, Metal, and H.264 together."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from casa import apple, geometry, vault


class Apple(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.out = Path(root.name)
        site = json.loads((apple.ROOT / "casa/examples/nursery/site.json").read_text())
        self.scene = vault.generate(site)

    def test_transforms_and_vertex_layout(self):
        # One rotated, translated box is enough to expose axis or unit errors.
        s = self.scene
        source = next(p for p in s["parts"] if p["shape"] == "box")
        s["parts"] = [
            dict(
                source,
                lod=1,
                center=[2, 4, 7],
                rotation=[0.25, 0.3, 0.6],
                size=[1, 2, 3],
            )
        ]
        geometry.build(s, self.out)
        spans, digest = apple._pack(self.out / "model.glb", self.out)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0]["count"], 36)
        self.assertEqual(len(digest), 64)
        data = np.fromfile(self.out / "world.bin", dtype="<f4").reshape(-1, 12)
        pos, nrm, tri, _, _ = next(geometry.triangles(s))
        flip = [1, 1, -1]
        np.testing.assert_allclose(data[:, :3], pos[tri.ravel()] * flip, atol=1e-6)
        np.testing.assert_allclose(data[:, 3:6], nrm[tri.ravel()] * flip, atol=1e-6)
        self.assertTrue(np.all((data[:, 6:8] >= 0) & (data[:, 6:8] <= 1)))

    def test_invalid_package(self):
        with self.assertRaises(ValueError):
            apple.drive(self.scene, self.out, self.out)

    @unittest.skipUnless(
        os.environ.get("DAWN_ENGINE"), "supply DAWN_ENGINE for native Mac drive"
    )
    def test_mac_drive(self):
        compressed = self.inspect_drive(self.out, "ASTC6x6")
        # Reuse the identical geometry without the optional ASTC companion.
        plain = self.out / "plain"
        plain.mkdir()
        (plain / "model.glb").hardlink_to(self.out / "model.glb")
        uncompressed = self.inspect_drive(plain, "RGBA8")
        self.assertEqual(compressed["glb"], uncompressed["glb"])
        self.assertEqual(
            [s["anchor"] for s in compressed["samples"]],
            [s["anchor"] for s in uncompressed["samples"]],
        )

    def inspect_drive(self, out, format_name):
        video = apple.drive(self.scene, out, size=640)
        stats = json.loads((out / "metal.json").read_text())
        self.assertEqual(
            stats["glb"],
            hashlib.sha256((out / "model.glb").read_bytes()).hexdigest(),
        )
        self.assertEqual(stats["passes"], ["sky", "solid", "glass"])
        self.assertEqual(stats["ticks"], 300)
        self.assertEqual(stats["textures"], format_name)
        poses = stats["samples"]
        self.assertEqual([p["tick"] for p in poses], list(range(2, 301, 2)))
        self.assertTrue(35 < stats["metres"] < 40)
        self.assertTrue(
            all(
                a["station"] < b["station"] and a["anchor"][0] < b["anchor"][0]
                for a, b in zip(poses, poses[1:])
            )
        )
        self.assertAlmostEqual(poses[-1]["station"], stats["metres"])
        self.assertTrue(poses[0]["anchor"][0] < 640 < poses[-1]["anchor"][0])
        decoded = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                video,
                "-vf",
                "scale=128:64",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "gray",
                "pipe:1",
            ]
        )
        frames = np.frombuffer(decoded, dtype=np.uint8).reshape(150, 64, 128)
        self.assertGreater(frames.std(), 10)
        self.assertTrue(
            np.all(
                np.abs(np.diff(frames.astype(float), axis=0)).mean(axis=(1, 2)) > 0.1
            )
        )
        with self.assertRaises(FileExistsError):
            apple.drive(self.scene, out, size=640)
        return stats
