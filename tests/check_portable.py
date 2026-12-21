"""Check a relocated kit, material slots, replay, and fail-closed cases."""

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

cli = Path("studio-reference").resolve()


def run(*args, cwd=None, success=True):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    assert (result.returncode == 0) == success, (result.stdout, result.stderr)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    shots = root / "shots"
    run(sys.executable, "benchmarks/espresso/photo/takes.py", shots, "--prepare-only")
    kit = root / "kit"
    run(
        sys.executable,
        "studio/package_photo.py",
        shots / "studio.json",
        "--photo",
        shots / "studio-photo.json",
        "--out",
        kit,
        "--width",
        "80",
        "--spp",
        "4",
    )
    run(
        sys.executable,
        "studio/package_photo.py",
        shots / "studio.json",
        "--photo",
        shots / "studio-photo.json",
        "--out",
        kit,
        success=False,
    )
    moved = kit.rename(root / "relocated kit")
    shots.rename(root / "unavailable")
    run(
        cli,
        "render",
        "scene.json",
        "--photo",
        "photo.json",
        "--width",
        "80",
        "--spp",
        "4",
        "--out",
        "repeat.png",
        cwd=moved,
    )
    assert (moved / "reference.png").read_bytes() == (moved / "repeat.png").read_bytes()
    run(
        cli,
        "export",
        "scene.json",
        "--photo",
        "photo.json",
        "--out",
        "repeat.glb",
        cwd=moved,
    )
    b = (moved / "model.glb").read_bytes()
    assert (moved / "repeat.glb").read_bytes() == b
    doc = json.loads(b[20 : 20 + struct.unpack_from("<I", b, 12)[0]])
    assert len(doc["images"]) == 25 and doc["animations"]
    assert all("bufferView" in x and "uri" not in x for x in doc["images"])
    assert str(root).encode() not in b
    mats = {m["name"]: m for m in doc["materials"]}
    assert "baseColorTexture" in mats["ivory"]["pbrMetallicRoughness"]
    for name in ("walnut", "chrome", "crema", "extract", "porcelain"):
        mat = mats[name]
        assert (
            "normalTexture" in mat
            and "metallicRoughnessTexture" in mat["pbrMetallicRoughness"]
        )
    for mesh in doc["meshes"]:
        p = mesh["primitives"][0]
        if "normalTexture" in doc["materials"][p["material"]]:
            assert {"TEXCOORD_0", "TANGENT"} <= p["attributes"].keys()
    run(cli, "import", "model.glb", "--out", "source.json", cwd=moved)
    assert json.loads((moved / "source.json").read_text()) == json.loads(
        (moved / "scene.json").read_text()
    )
    # A constant white map moves every ivory point one millimetre up.
    (moved / "white.ppm").write_bytes(b"P6\n1 1\n255\n" + bytes([255] * 3))
    (moved / "height.json").write_text(
        json.dumps(
            dict(textures=dict(ivory=dict(height="white.ppm", displacement_mm=2)))
        )
    )
    run(
        cli,
        "export",
        "scene.json",
        "--photo",
        "height.json",
        "--out",
        "relief.glb",
        cwd=moved,
    )
    relief = (moved / "relief.glb").read_bytes()
    changed = json.loads(relief[20 : 20 + struct.unpack_from("<I", relief, 12)[0]])

    def ivory_min(d):
        prim = next(
            m["primitives"][0]
            for m in d["meshes"]
            if d["materials"][m["primitives"][0]["material"]]["name"] == "ivory"
        )
        return d["accessors"][prim["attributes"]["POSITION"]]["min"][1]

    assert abs(ivory_min(changed) - ivory_min(doc) - 0.001) < 1e-6
    for bad in [
        {"color": "missing.ppm"},
        {"height": "white.ppm"},
    ]:
        (moved / "bad.json").write_text(json.dumps(dict(textures=dict(ivory=bad))))
        run(
            cli,
            "export",
            "scene.json",
            "--photo",
            "bad.json",
            "--out",
            "bad.glb",
            cwd=moved,
            success=False,
        )
        assert not (moved / "bad.glb").exists()
print("PASS portable textured GLB, reimport, moved kit replay, output and map guards")
