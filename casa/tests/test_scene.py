from copy import deepcopy
import unittest
import numpy as np
from casa.scene import graph, Invalid
from casa.materials import sample


class Materials(unittest.TestCase):
    def test_lattice(self):
        xyz = np.random.default_rng(9).random((3, 9, 3))
        m = dict(
            color=[0, 0.2, 0.8],
            roughness=0.9,
            metallic=0.5,
            graph=[
                dict(id="a", op="noise", seed=3, frequency=[2, 4, 6]),
                dict(
                    op="coat",
                    mask="a",
                    amount=1,
                    color=[1, 0, 0],
                    roughness=0.9,
                    metallic=1,
                ),
            ],
        )
        graph(m["graph"], "m")
        c, r, t = sample(m, xyz)
        self.assertEqual(c.shape, xyz.shape)
        self.assertTrue(np.allclose(t, 0.5 + c[..., 0] * 0.5))
        self.assertTrue(np.allclose(r, 0.9))
        self.assertTrue(np.array_equal(c, sample(m, xyz.copy())[0]))
        self.assertGreater(c.std(), 0.01)
        bad = deepcopy(m["graph"])
        bad[1]["mask"] = "missing"
        for case in [
            bad,
            m["graph"][::-1],
            m["graph"] * 2,
            [dict(id="a", op="height", low=1, high=1)],
        ]:
            with self.assertRaises(Invalid):
                graph(case, "m")
