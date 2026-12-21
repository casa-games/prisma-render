"""Exercise the user-facing program with fresh, isolated paths."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import subprocess

from casa.store import ROOT


class CLI(unittest.TestCase):
    def call(self, *args, ok=True):
        p = subprocess.run(
            [ROOT / "prisma", *args], cwd=self.temp, capture_output=True, text=True
        )
        report = json.loads(p.stdout)
        self.assertEqual(
            (p.returncode, report["ok"]),
            (0, True) if ok else (1, False),
            p.stdout + p.stderr,
        )
        return report.get("result", report)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.site = ROOT / "examples/nursery/site.json"

    def test_cli(self):
        self.assertEqual(self.call("doctor")["sceneVersion"], 1)
        self.assertEqual(
            self.call("resolve", self.site, "--out", "resolved"),
            self.call("inspect", "resolved/scene.json"),
        )
        self.call("resolve", self.site, "--out", "resolved", ok=False)
        self.assertEqual(
            self.call("inspect", self.site, "--variant", "201", ok=False)["field"],
            "variant",
        )
        p = self.temp / "resolved/scene.json"
        s = json.loads(p.read_bytes())
        s["parts"][0]["size"][1] = -2
        p.write_text(json.dumps(s))
        self.assertEqual(self.call("validate", p, ok=False)["field"], "parts.0")
        self.assertEqual(
            self.call("vary", self.site, "--count", "4", "--out", "group")["distinct"],
            4,
        )

    def test_camera_does_not_rebuild_mesh(self):
        args = ["--width", "240", "--cache", "cache"]
        first = self.call("build", self.site, *args, "--out", "first")
        self.assertFalse(first["stages"]["geometry"]["hit"])
        self.call("validate", "first")
        self.call("profile", "first")
        self.call("explain", "first")
        source = json.loads((self.temp / "first/scene.json").read_bytes())
        source["camera"]["eye"][0] += 1
        (self.temp / "camera.json").write_text(json.dumps(source))
        second = self.call("build", "camera.json", *args, "--out", "second")
        self.assertTrue(second["stages"]["geometry"]["hit"])
        self.assertFalse(second["stages"]["art"]["hit"])
        result = self.call(
            "compare", "first/ink.png", "second/ink.png", "--out", "difference"
        )
        self.assertGreater(result["changed_pixels"], 0)
        (self.temp / "first/ground.png").write_bytes(b"broken")
        self.assertEqual(self.call("validate", "first", ok=False)["field"], "manifest")
