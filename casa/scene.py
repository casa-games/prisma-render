"""The only input to Casa backends is a validated, resolved scene in metres."""

import json
import math
import re
from pathlib import Path


class Invalid(ValueError):
    def __init__(self, field, why):
        self.field = field
        super().__init__(f"{field}: {why}")


def require(test, field, why):
    if not test:
        raise Invalid(field, why)


def keys(obj, fields, path, optional=""):
    require(type(obj) is dict, path, "expected object")
    missing = set(fields.split()) - obj.keys()
    extra = obj.keys() - set((fields + " " + optional).split())
    require(not missing, path, "missing " + str(sorted(missing)))
    require(not extra, path, "unknown " + str(sorted(extra)))


def number(v, lo, hi, path):
    require(
        type(v) in (int, float) and lo <= v <= hi and math.isfinite(v),
        path,
        f"expected {lo}..{hi}",
    )


def vec(v, lo, hi, path):
    require(isinstance(v, list) and len(v) == 3, path, "expected three components")
    for x in v:
        number(x, lo, hi, path)


def identifier(v, path):
    require(
        isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,96}", v),
        path,
        "invalid identifier",
    )


def items(arr, lo, hi, path):
    require(
        type(arr) is list and lo <= len(arr) <= hi, path, f"expected {lo}..{hi} entries"
    )
    return enumerate(arr)


def graph(nodes, path):
    fields = set()
    ops = dict(
        noise="id frequency seed",
        height="id low high",
        mix="id a b weight",
        mask="id source low high",
        coat="mask amount color roughness metallic",
    )
    for i, n in items(nodes, 0, 64, path):
        p = f"{path}.{i}"
        require(
            type(n) is dict and isinstance(n.get("op"), str) and n["op"] in ops,
            p,
            "unknown operation",
        )
        op = n["op"]
        keys(n, "op " + ops[op], p)
        for k in ("a", "b", "mask", "source"):
            if k in n:
                require(
                    type(n[k]) is str and n[k] in fields,
                    p + "." + k,
                    "reference an earlier scalar node",
                )
        if "id" in n:
            identifier(n["id"], p)
            require(n["id"] not in fields, p, "duplicate node")
            fields.add(n["id"])
        if op == "noise":
            vec(n["frequency"], 0.0001, 10000, p)
            require(
                type(n["seed"]) is int and 0 <= n["seed"] < 2**31,
                p,
                "expected 31-bit seed",
            )
        if op in ("height", "mask"):
            for k in ("low", "high"):
                number(n[k], -1e5, 1e5, p)
            require(n["high"] - n["low"] >= 1e-6, p, "empty transition")
        if op == "coat":
            vec(n["color"], 0, 1, p)
        for k in ("weight", "amount", "roughness", "metallic"):
            if k in n:
                number(n[k], 0, 1, p + "." + k)


def common(d):
    require(
        type(d["version"]) is int and d["version"] == 1, "version", "expected Casa 1"
    )
    identifier(d["id"], "id")
    c = d["camera"]
    keys(c, "eye target fov", "camera")
    for k in ("eye", "target"):
        vec(c[k], -10000, 10000, "camera." + k)
    require(
        math.hypot(*(c["eye"][i] - c["target"][i] for i in (0, 2))) > 0.001,
        "camera",
        "vertical or coincident aim",
    )
    number(c["fov"], 5, 140, "camera.fov")
    env = d["environment"]
    keys(env, "ambient sky sun sunlight", "environment")
    for k, v in env.items():
        vec(v, -1 if k == "sun" else 0, 32, "environment." + k)
    require(math.hypot(*env["sun"]) > 0.01, "environment.sun", "zero direction")
    road = d["road"]
    keys(road, "x width length", "road")
    number(road["x"], -10000, 10000, "road.x")
    for k in ("width", "length"):
        number(road[k], 0.1, 10000, "road." + k)
    require(
        type(d["materials"]) is dict and 1 <= len(d["materials"]) <= 256,
        "materials",
        "expect 1..256 materials",
    )


def validate(d):
    keys(d, "version id camera environment materials parts lights road", "scene")
    common(d)
    for k, m in d["materials"].items():
        p = "materials." + k
        identifier(k, p)
        keys(m, "color roughness metallic opacity emission", p, "graph")
        vec(m["color"], 0, 1, p + ".color")
        vec(m["emission"], 0, 128, p + ".emission")
        for field in ("roughness", "metallic", "opacity"):
            number(m[field], 0, 1, p + "." + field)
        graph(m.get("graph", []), p + ".graph")
    for key in ["parts", "lights"]:
        ids = set()
        for i, obj in items(
            d[key], int(key == "parts"), 10000 if key == "parts" else 256, key
        ):
            p = f"{key}.{i}"
            keys(
                obj,
                "id shape size center rotation material role lod"
                if key == "parts"
                else "id position power color size",
                p,
            )
            identifier(obj["id"], p)
            require(obj["id"] not in ids, p, "duplicate id")
            ids.add(obj["id"])
            if key == "lights":
                vec(obj["position"], -10000, 10000, p)
                vec(obj["color"], 0, 1, p)
                number(obj["power"], 0, 1e6, p)
                number(obj["size"], 0.001, 1000, p)
            else:
                require(
                    obj["shape"] in ("box", "cylinder"), p, "expected box or cylinder"
                )
                vec(obj["center"], -10000, 10000, p)
                vec(obj["rotation"], -100, 100, p)
                vec(obj["size"], 0.0001, 10000, p)
                if obj["shape"] == "cylinder":
                    require(
                        obj["size"][0] == obj["size"][2],
                        p,
                        "cylinder needs a circular base",
                    )
                identifier(obj["material"], p)
                identifier(obj["role"], p)
                require(
                    obj["material"] in d["materials"], p + ".material", "unknown finish"
                )
                require(
                    type(obj["lod"]) is int and obj["lod"] in (0, 1),
                    p,
                    "expected lod 0 or 1",
                )
    require(any(p["lod"] for p in d["parts"]), "parts", "empty distant model")
    return d


def read(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, key, "duplicate JSON key")
            result[key] = value
        return result

    with Path(path).open("rb") as f:
        data = f.read(16 * 1024 * 1024 + 1)
    require(len(data) <= 16 * 1024 * 1024, "input", "scene too large")
    return json.loads(data, object_pairs_hook=unique)
