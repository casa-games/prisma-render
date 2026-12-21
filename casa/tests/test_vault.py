import unittest
from casa.scene import Invalid, read
from casa.vault import generate
from casa.family import identity
from casa.store import ROOT


class Assembly(unittest.TestCase):
    def setUp(self):
        self.site = read(ROOT / "casa/examples/nursery/site.json")

    def test_power(self):
        a, b, c = (
            generate(self.site, 0, s) for s in ("emergency", "rationed", "restored")
        )
        self.assertEqual(a["parts"], b["parts"])
        self.assertEqual(c["parts"], b["parts"])
        self.assertEqual(a["materials"]["fan"]["emission"], [0] * 3)
        self.assertLess(b["lights"][0]["power"], c["lights"][0]["power"])
        self.assertEqual(a, generate(self.site, 0, "emergency"))

    def test_plans(self):
        seen = set()
        for idx in (0, 1, 2, 5, 8, 12, 17, 53, 70, 98, 99, 143):
            s = generate(self.site, idx)
            seen.add(identity(s))
            road = s["road"]
            kerb = road["x"] + road["width"] / 2
            for p in s["parts"]:
                if p["role"] in (
                    "vault",
                    "depots",
                    "home",
                    "plinth",
                    "loading",
                    "lamppost",
                    "depot",
                    "foot",
                    "canopy",
                ):
                    self.assertGreater(p["center"][0] - p["size"][0] / 2, kerb)
            self.assertTrue(
                any(p["role"] == "crop" and p["lod"] == 1 for p in s["parts"])
            )
        self.assertEqual(len(seen), 12)
        with self.assertRaises(Invalid):
            generate(self.site, 144)
        self.site["road"]["x"] = -6
        with self.assertRaises(Invalid):
            generate(self.site)
