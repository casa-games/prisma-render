"""Verified stage store. Publish only complete builds, never mutate a previous kit."""

import hashlib
import json
import os
import platform
import shutil
import tempfile
import time
from pathlib import Path
from contextlib import contextmanager
from importlib.metadata import version
import fcntl

ROOT = Path(__file__).resolve().parents[1]


def encode(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def files(path):
    return {
        p.relative_to(path).as_posix(): sha(p)
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


@contextmanager
def publish(dest):
    dest = dest.absolute()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".casa-") as tmp:
        out = Path(tmp) / "kit"
        out.mkdir()
        yield out
        lock = os.open(dest.parent, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if os.path.lexists(dest):
                raise FileExistsError(f"Choose a fresh destination: {dest}")
            out.rename(dest)
        finally:
            os.close(lock)


class Store:
    def __init__(self, path):
        self.path = path
        self.path.mkdir(parents=True, exist_ok=True)
        self.stages = {}

    def stage(self, name, inputs, deps, build, out):
        start = time.perf_counter()
        sources = {
            str(p.relative_to(ROOT)): sha(p)
            for pat in deps
            for p in ROOT.glob(pat)
            if p.is_file()
        }
        identity = dict(
            stage=name,
            inputs=inputs,
            sources=sources,
            host=[platform.machine(), platform.system(), platform.python_version()],
            packages={p: version(p) for p in ("numpy", "Pillow", "astc-encoder-py")},
        )
        key = hashlib.sha256(encode(identity)).hexdigest()
        folder = self.path / key
        with (self.path / (key + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            hit = False
            try:
                meta = json.loads((folder / "manifest.json").read_text())
                hit = (
                    meta["key"] == key
                    and files(folder / "output") == meta["files"]
                    and bool(meta["files"])
                )
            except (OSError, ValueError, KeyError, TypeError):
                pass
            if not hit:
                if folder.exists():
                    shutil.rmtree(folder)
                with publish(folder) as tmp:
                    target = tmp / "output"
                    target.mkdir()
                    build(target)
                    data = files(target)
                    if not data:
                        raise ValueError("Empty stage " + name)
                    meta = dict(files=data, key=key, sources=sources)
                    (tmp / "manifest.json").write_bytes(encode(meta))
            for rel in meta["files"]:
                target = out / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    raise ValueError("Stage output collision: " + rel)
                shutil.copyfile(folder / "output" / rel, target)
        self.stages[name] = dict(
            key=key,
            hit=hit,
            elapsed_ms=round((time.perf_counter() - start) * 1000, 2),
            files=list(meta["files"]),
            sources=sources,
        )
        return key
