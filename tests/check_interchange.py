"""Compare selected glTF semantics before and after SceneIR conversion."""

from pathlib import Path
import sys
import json
import struct
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "studio"))
from gltf_import import load_gltf, GltfError
from gltf_export_ir import export_scene_glb


def split(b):
    end = 20 + struct.unpack_from("<I", b, 12)[0]
    return json.loads(b[20:end]), b[end:]


def pack(j, tail):
    data = json.dumps(j).encode()
    data += b" " * (-len(data) % 4)
    return (
        struct.pack(
            "<4sIII4s", b"glTF", 2, 20 + len(data) + len(tail), len(data), b"JSON"
        )
        + data
        + tail
    )


with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "fixture.glb"
    j, tail = split(Path("tests/fixtures/gltf/BoxTextured.glb").read_bytes())
    k = "KHR_lights_punctual"
    tr = "KHR_texture_transform"
    j["extensionsUsed"] = [k, tr]
    j["extensionsRequired"] = [k]
    lights = [
        dict(type=t, intensity=42, color=[0.2, 0.4, 0.8])
        for t in ("point", "spot", "directional")
    ]
    lights[1]["spot"] = {"outerConeAngle": 0.5}
    lights[0]["range"] = 8
    j["extensions"] = {k: dict(lights=lights)}
    for i in range(3):
        j["scenes"][0]["nodes"].append(len(j["nodes"]))
        j["nodes"].append(dict(translation=[i, 2, 3], extensions={k: dict(light=i)}))
    attrs = j["meshes"][0]["primitives"][0]["attributes"]
    attrs["TEXCOORD_1"] = attrs["TEXCOORD_0"]
    m = j["materials"][0]
    m["occlusionTexture"] = dict(index=0, strength=0.25, texCoord=1)
    m["emissiveFactor"] = [1, 1, 1]
    m["emissiveTexture"] = dict(index=0)
    base = m["pbrMetallicRoughness"]["baseColorTexture"]
    base["extensions"] = {tr: dict(texCoord=1, rotation=0.25)}
    path.write_bytes(pack(j, tail))
    doc, _ = split(export_scene_glb(load_gltf(path)))
    assert doc["extensions"][k]["lights"] == lights and doc["extensionsRequired"] == [k]
    assert [
        n["matrix"][12:15] for n in doc["nodes"] if k in n.get("extensions", {})
    ] == [[i, 2, 3] for i in range(3)]
    assert "TEXCOORD_1" in doc["meshes"][0]["primitives"][0]["attributes"]
    mat = doc["materials"][0]
    assert (
        mat["occlusionTexture"]["strength"] == 0.25
        and mat["occlusionTexture"]["texCoord"] == 1
    )
    assert mat["emissiveTexture"].get("texCoord", 0) == 0
    assert (
        mat["pbrMetallicRoughness"]["baseColorTexture"]["extensions"][tr]["texCoord"]
        == 1
    )
    j["extensionsUsed"].append("TEST_unknown")
    path.write_bytes(pack(j, tail))
    assert load_gltf(path).warnings
    j["extensionsRequired"].append("TEST_unknown")
    path.write_bytes(pack(j, tail))
    try:
        load_gltf(path)
    except GltfError as e:
        assert "unsupported required" in str(e)
    else:
        raise AssertionError("required extension silently dropped")
print("PASS GLB light, UV, occlusion and extension round trip")
