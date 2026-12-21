import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from casa.store import Store, publish


class Cache(unittest.TestCase):
    def test_repair(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            s = Store(root / "cache")

            def run(i, x=1):
                with publish(root / str(i)) as out:
                    return s.stage(
                        "a",
                        x,
                        ["casa/store.py"],
                        lambda d: (d / "file").write_text(str(x)),
                        out,
                    )

            key = run(1)
            self.assertEqual(key, run(2))
            self.assertTrue(s.stages["a"]["hit"])
            (s.path / key / "output/file").write_text("corrupt")
            run(3)
            self.assertFalse(s.stages["a"]["hit"])
            self.assertEqual((root / "3/file").read_text(), "1")
            self.assertNotEqual(key, run(4, 2))
            with self.assertRaises(FileExistsError):
                run(4)
            with self.assertRaises(RuntimeError):
                with publish(root / "partial"):
                    raise RuntimeError()
            self.assertFalse((root / "partial").exists())
