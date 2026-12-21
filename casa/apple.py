"""Cook the Casa GLB into an ephemeral vertex buffer for the Mac projection proof."""

import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def _pack(path, work):
    """Only accepts the tightly packed TRS subset emitted by casa.geometry."""
    blob = path.read_bytes()
    length = struct.unpack_from("<I", blob, 12)[0]
    doc = json.loads(blob[20 : 20 + length])
    data = memoryview(blob)[28 + length :]

    def view(index):
        buf = doc["bufferViews"][index]
        if "byteStride" in buf:
            raise ValueError("unexpected interleaved geometry")
        start = buf.get("byteOffset", 0)
        return data[start : start + buf["byteLength"]]

    def values(accessor):
        a = doc["accessors"][accessor]
        columns = {"VEC2": 2, "VEC3": 3, "SCALAR": 1}[a["type"]]
        dtype = {5126: "<f4", 5123: "<u2", 5125: "<u4"}[a["componentType"]]
        return np.frombuffer(
            view(a["bufferView"]), dtype, a["count"] * columns, a.get("byteOffset", 0)
        ).reshape(-1, columns)

    for i, label in enumerate(("color", "surface")):
        image = doc["images"][doc["textures"][i]["source"]]
        (work / f"{label}.png").write_bytes(view(image["bufferView"]))

    spans = []
    with (work / "world.bin").open("wb") as stream:
        for index in doc["scenes"][doc.get("scene", 0)]["nodes"]:
            node = doc["nodes"][index]
            if "matrix" in node or "children" in node or "scale" in node:
                raise ValueError("expected flat placement with rigid transforms")
            x, y, z, w = node.get("rotation", [0, 0, 0, 1])
            skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
            rotate = (np.eye(3) + 2 * (w * skew + skew @ skew)).T
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                mat = doc["materials"][prim["material"]]
                alpha = mat["pbrMetallicRoughness"].get("baseColorFactor", [1] * 4)[3]
                strength = (
                    mat.get("extensions", {})
                    .get("KHR_materials_emissive_strength", {})
                    .get("emissiveStrength", 1)
                )
                glow = np.array(mat.get("emissiveFactor", [0] * 3)) * strength
                attr = prim["attributes"]
                indices = values(prim["indices"]).ravel()
                pos = values(attr["POSITION"]) @ rotate + node.get(
                    "translation", [0, 0, 0]
                )
                n = values(attr["NORMAL"]) @ rotate
                uv = values(attr["TEXCOORD_0"])
                # Dawn's forward axis reverses glTF Z. Faces are double-sided in this proof.
                pos[:, 2] *= -1
                n[:, 2] *= -1
                spans.append(
                    dict(
                        first=stream.tell() // 48,
                        count=len(indices),
                        center=pos.mean(axis=0).tolist(),
                        glass=alpha < 1,
                    )
                )
                np.column_stack(
                    [pos, n, uv, np.tile(glow, (len(pos), 1)), np.full(len(pos), alpha)]
                )[indices].astype("<f4").tofile(stream)
    return spans, hashlib.sha256(blob).hexdigest()


def drive(scene, out, engine=None, size=960):
    """Run an offline Dawn simulation at 60 Hz and deliver 150 independently drawn views."""
    engine = engine or os.environ.get("DAWN_ENGINE")
    if not engine or not (Path(engine) / "Package.swift").is_file():
        raise ValueError("provide --engine pointing to the local DawnEngine package")
    if not 320 <= size <= 3840 or size % 2:
        raise ValueError("expected even width from 320 to 3840")
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    video = out / "drive.mp4"
    if video.exists() or (out / "metal.json").exists():
        raise FileExistsError("choose a fresh drive destination")
    model = out / "model.glb"
    if not model.exists():
        from .geometry import build

        build(scene, out, astc=True)
    scratch = ROOT / "build/casa-native"
    native = Path(__file__).with_name("native")
    subprocess.run(
        ["swift", "build", "--package-path", native, "--scratch-path", scratch],
        env=dict(os.environ, DAWN_ENGINE=str(Path(engine).resolve())),
        check=True,
        stdout=subprocess.DEVNULL,
    )
    height = round(size / 4) * 2
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        spans, digest = _pack(model, work)
        if (out / "model.astc.json").is_file():
            for ext in ["json", "bin"]:
                (work / f"atlas.{ext}").symlink_to(out / f"model.astc.{ext}")
        lights = [
            {**lamp, "position": [*lamp["position"][:2], -lamp["position"][2]]}
            for lamp in scene["lights"]
        ]
        meta = dict(
            width=size,
            height=height,
            roadX=scene["road"]["x"],
            **scene["environment"],
            spans=spans,
            glb=digest,
            lights=lights,
        )
        (work / "drive.json").write_text(json.dumps(meta))
        with subprocess.Popen(
            [scratch / "debug/Drive", work, native / "Drive.metal"],
            stdout=subprocess.PIPE,
        ) as proc:
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "bgra",
                    "-s",
                    f"{size}x{height}",
                    "-framerate",
                    "30",
                    "-i",
                    "pipe:0",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "15",
                    "-movflags",
                    "+faststart",
                    work / "drive.mp4",
                ],
                stdin=proc.stdout,
                check=True,
            )
            if proc.wait():
                raise RuntimeError("DawnEngine Metal drive failed")
        (work / "drive.mp4").rename(video)
        (work / "metal.json").rename(out / "metal.json")
    return video
