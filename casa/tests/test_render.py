import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from casa.render import render, render_all


def fixture():
    return dict(
        environment=dict(
            sky=[0.01, 0.02, 0.06],
            ambient=[0.02, 0.04, 0.15],
            sun=[1, 1, 1],
            sunlight=[0, 0, 0],
        ),
        camera=dict(eye=[0, 0, 10], target=[0, 0, 0], fov=50),
        lights=[dict(position=[1, 1, 3], power=60, color=[1, 0.5, 0.15], size=0.5)],
        materials={
            "wall": dict(
                color=[0.5, 0.5, 0.5],
                emission=[0, 0, 0],
                roughness=0.75,
                metallic=0,
                opacity=1,
            )
        },
        parts=[
            dict(
                id="panel",
                size=[6, 5, 2],
                shape="box",
                material="wall",
                center=[0, 0, 0],
                rotation=[0, 0, 0],
                lod=1,
            )
        ],
    )


class Lighting(unittest.TestCase):
    def test_light_change_preserves_geometry(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            scene = fixture()
            render(scene, out, "physical", 160)
            with np.load(out / "passes.npz") as data:
                lit = data["linear"]
                depth = data["distance"]
                ids = data["object_id"]
                normal = data["normal"]
                self.assertAlmostEqual(depth[37, 80], 9, places=2)
                np.testing.assert_allclose(normal[37, 80], [0, 0, 1])
                self.assertEqual(ids[37, 80], 1)
                self.assertEqual(ids[0, 0], 0)
            scene["lights"][0]["power"] = 0
            render(scene, out, "physical", 160)
            with np.load(out / "passes.npz") as data:
                np.testing.assert_array_equal(depth, data["distance"])
                self.assertGreater(lit[37, 80, 0], data["linear"][37, 80, 0] + 0.05)
                # The silhouette has mixed coverage even where the centre ray misses.
                np.testing.assert_array_equal(lit[:8], data["linear"][:8])

    def test_artistic_treatments_share_geometry(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            scene = fixture()
            images = []
            for style in ("physical", "ink", "gouache"):
                path = render(scene, out, style, 160)
                images.append(path.read_bytes())
                with np.load(out / "passes.npz") as data:
                    if style == "physical":
                        expected = data["object_id"]
                    np.testing.assert_array_equal(expected, data["object_id"])
            self.assertEqual(len(set(images)), 3)
            plates = render_all(scene, out, 160)
            self.assertEqual([p.read_bytes() for p in plates.values()], images)
            with self.assertRaises(ValueError):
                render(scene, out, "unknown", 160)

    def test_probe_power_and_camera_independence(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            scene = fixture()

            def probe():
                render_all(scene, out, 96)
                with np.load(out / "probes.npz") as d:
                    self.assertEqual(d["irradiance"].shape, (17, 3, 11, 6, 3))
                    self.assertEqual(d["ground_irradiance"].shape, (256, 64, 3))
                    return d["irradiance"], d["ground_irradiance"]

            lit, road = probe()
            scene["camera"]["eye"][0] = 2
            moved, moved_road = probe()
            np.testing.assert_array_equal(lit, moved)
            np.testing.assert_array_equal(road, moved_road)
            scene["lights"][0]["power"] = 0
            dark, dark_road = probe()
            self.assertGreater(lit.max(), dark.max())
            self.assertGreater(road.mean(), dark_road.mean())
