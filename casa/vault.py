"""A parametric nursery block. Keep the generator outside all rendering backends."""

from copy import deepcopy
from math import atan2, cos, hypot, pi, sin
from random import Random

from .scene import common, keys, number, require, validate, vec


def generate(site, index=0, scenario="rationed"):
    """Enumerate a bounded family of distinct elevations and bay plans."""
    keys(
        site,
        "version id seed camera environment road scenarios building materials",
        "site",
    )
    common(site)
    keys(site["building"], "width depth eaves rise bays", "building")
    for k, lo, hi in (
        ("width", 7.6, 8.5),
        ("depth", 6, 7),
        ("eaves", 7.9, 9),
        ("rise", 3, 4),
        ("bays", 4, 7),
    ):
        number(site["building"][k], lo, hi, "building." + k)
    require(type(site["building"]["bays"]) is int, "building.bays", "expected integer")
    road = site["road"]
    edge = road["x"] + road["width"] / 2
    require(
        -9 <= edge <= -7 and road["length"] >= 160,
        "road",
        "insufficient service clearance or road length",
    )
    require(
        type(site["seed"]) is int and 0 <= site["seed"] < 2**31,
        "seed",
        "expected 31-bit seed",
    )
    require(type(index) is int and 0 <= index < 144, "variant", "expected 0..143")
    keys(site["scenarios"], "rationed restored emergency", "scenarios")
    require(scenario in site["scenarios"], "scenario", "unknown scenario")
    for name, levels in site["scenarios"].items():
        keys(levels, "street nursery homes", name)
        for key, value in levels.items():
            number(value, 0, 1, name + "." + key)
    for key, m in site["materials"].items():
        keys(m, "color", key, "graph circuit roughness metallic opacity emission")
        if "circuit" in m:
            require(
                m["circuit"] in ("nursery", "street", "homes"), key, "unknown circuit"
            )
        if "emission" in m:
            vec(m["emission"], 0, 128, key + ".emission")

    r = Random(site["seed"] * 1000003 + index)
    scene = {
        k: deepcopy(site[k])
        for k in ("version", "id", "road", "camera", "environment", "materials")
    }
    parts = scene["parts"] = []
    lights = scene["lights"] = []
    circuit = site["scenarios"][scenario]
    for m in scene["materials"].values():
        m.setdefault("roughness", 0.64)
        m.setdefault("opacity", 1)
        m.setdefault("metallic", 0)
        power = circuit[m.pop("circuit")] if "circuit" in m else 1
        m["emission"] = [round(v * power, 5) for v in m.get("emission", [0] * 3)]

    def add(role, mat, p, s, rz=0, *, rx=0, ry=0, fine=False, tube=False):
        parts.append(
            dict(
                id=f"{role}-{len(parts):04}",
                role=role,
                material=mat,
                center=[round(v, 6) for v in p],
                size=[round(v, 6) for v in s],
                rotation=[rx, ry, rz],
                shape="cylinder" if tube else "box",
                lod=0 if fine else 1,
            )
        )

    def bulb(key, p, power, size=0.52):
        lights.append(
            dict(
                id=f"{key}-{len(lights)}",
                position=list(p),
                size=size,
                power=power * circuit[key],
                color=[1, 0.52, 0.173] if key != "street" else [1, 0.67, 0.35],
            )
        )

    b = site["building"]
    w, h, d = b["width"] / 2, b["eaves"], b["depth"] / 2
    rise = b["rise"]
    bays = b["bays"]
    if index:
        # 47 and 144 are coprime. Walk every combination once, independent
        # of choices about lighting, window occupancy and plant growth.
        plan = (index * 47) % 144
        bays += (0, -1, 1, 2)[plan % 4]
        d *= (1, 0.88, 1.12, 1.22)[plan // 4 % 4]
        h += (0, -0.55, 0.55)[plan // 16 % 3]
        rise *= (1, 0.88, 1.12)[plan // 48]
    road = site["road"]
    x, L, half = road["x"], road["length"], road["width"] / 2
    edge = x + half
    add("yard", "ground", [0, -0.16, 0], [120, 0.24, L])
    add("road", "asphalt", [x, -0.055, 0], [half * 2, 0.11, L])
    for sign in (-1, 1):
        add("kerb", "edge", [x + sign * (half + 0.13), 0.056, 0], [0.26, 0.188, L])
        add("stripe", "paint", [x + sign * (half - 0.28), 0.003, 0], [0.094, 0.005, L])
    for z in range(-int(L / 2) + 4, int(L / 2) - 3, 7):
        add("lane", "paint", [x, 0.003, z], [0.11, 0.005, 2.6])
    add("apron", "slate", [(edge + 7) / 2, 0.03, 0], [7 - edge - 0.52, 0.2, 2 * d + 9])
    for j in range(3):
        add(
            "plinth",
            "slate",
            [0, 0.24 + 0.19 * j, 0],
            [2 * w + 1.48 - j * 0.48, 0.19, 2 * d + 1.72 - j * 0.6],
        )
    for sign in (-1, 1):
        add("side", "glass", [sign * w, h / 2 + 0.33, 0], [0.048, h - 0.66, 2 * d])
        for j in range(bays + 1):
            z = -d + 2 * d * j / bays
            add(
                "mullion",
                "copper",
                [sign * w, h / 2 + 0.33, z],
                [0.14, h - 0.66, 0.128],
            )
        for level in (1.02, h * 0.55, h):
            add("rail", "frame", [sign * w, level, 0], [0.22, 0.133, 2 * d + 0.29])
        # Salvaged circulation pipe and a return loop on a shared riser.
        for level in (1.35, 1.62):
            add(
                "pipe",
                "copper",
                [sign * (w + 0.18), level, 0],
                [0.135, 2 * d, 0.135],
                rx=pi / 2,
                tube=True,
            )
        add(
            "riser",
            "copper",
            [sign * (w + 0.18), h / 2 + 0.6, -d],
            [0.24, h - 1, 0.24],
            tube=True,
        )
    add("base", "frame", [0, 0.78, 0], [w * 2 + 0.1, 0.184, d * 2 + 0.11])
    for j in range(-4, 5):
        add("rearpost", "copper", [j * w / 4, h / 2, -d - 0.12], [0.09, h, 0.16])
    add("back", "frame", [0, h / 2 + 0.34, -d], [2 * w, h - 0.68, 0.17])
    for level in (0.78, h * 0.55, h):
        add("rail", "copper", [0, level, d + 0.06], [2 * w + 0.26, 0.136, 0.22])
    for j in range(-4, 5):
        add(
            "jamb", "frame", [j * w / 4, h / 2 + 0.35, d + 0.03], [0.093, h - 0.7, 0.14]
        )
    add("face", "glass", [0, (h + 0.72) / 2, d], [2 * w, h - 0.72, 0.052])
    # Fanlight, geared hub, long vault seams and the transverse roof ribs.
    count = 20
    for j in range(count):
        a = pi * j / count
        b1 = pi * (j + 1) / count
        px, py = w * cos(a), rise * sin(a)
        qx, qy = w * cos(b1), rise * sin(b1)
        cx, cy = (px + qx) / 2, h + (py + qy) / 2
        angle = atan2(qy - py, qx - px)
        span = hypot(qx - px, qy - py)
        add("vault", "vault", [cx, cy, 0], [span + 0.01, 0.067, 2 * d], angle)
        add("seam", "copper", [px, h + py, 0], [0.094, 0.09, 2 * d + 0.11], angle)
        for z in (-d, 0, d):
            add(
                "rib",
                "copper",
                [cx, cy, z],
                [span + 0.036, 0.16, 0.16],
                angle,
                fine=z == 0,
            )
        add(
            "spoke",
            "frame",
            [px * 0.5, h + py * 0.5, d + 0.085],
            [hypot(px, py), 0.075, 0.09],
            atan2(py, px),
        )
        add(
            "fret",
            "copper",
            [cx * 0.67, h + (cy - h) * 0.67, d + 0.091],
            [span * 0.68, 0.084, 0.08],
            angle,
            fine=True,
        )
    # Vertical amber glass strips stay behind the radial bronze frame.
    for j in range(40):
        px = w * ((j + 0.5) / 20 - 1)
        dy = rise * (1 - (px / w) ** 2) ** 0.5
        add("pane", "fan", [px, h + dy / 2, d - 0.05], [w / 20 + 0.001, dy, 0.06])
    add("hub", "copper", [0, h, d + 0.18], [1.18, 0.21, 1.18], rx=pi / 2, tube=True)
    add("core", "grow", [0, h, d + 0.30], [0.69, 0.06, 0.69], rx=pi / 2, tube=True)
    for tier in range(3):
        floor = 1.28 + tier * (h - 1.45) / 3
        for row in (-1, 1):
            z = row * (d - 1.0)
            add("bench", "timber", [0, floor, z], [2 * w - 0.63, 0.28, 0.92])
            add("growbar", "grow", [0, floor + 1.6, z], [2 * w - 0.89, 0.07, 0.16])
            for j in range(-5, 6):
                px = j * (w - 0.85) / 5
                for sign in (-1, 1):
                    add(
                        "crop",
                        r.choice(["leaf", "sprout"]),
                        [px + sign * 0.119, floor + 0.44, z],
                        [0.267, r.uniform(0.5, 0.93), 0.32],
                        -sign * r.uniform(0.2, 0.83),
                        ry=r.uniform(-0.4, 0.4),
                        fine=sign == 1,
                    )
        bulb("nursery", [0, floor + 1.43, d - 1.1], 113, 1.75)
    for x1 in (-w + 0.6, w - 0.6):
        add("support", "frame", [x1, h / 2, 0], [0.12, h, 0.15])
    # A working loading door, shared heat main and service crates.
    for j in range(2):
        add("door", "timber", [w - 1.6 + j * 0.84, 1.86, d + 0.16], [0.81, 2.25, 0.135])
        add("port", "window", [w - 1.6 + j * 0.84, 2.36, d + 0.24], [0.55, 0.76, 0.037])
    add("hood", "copper", [w - 1.2, 3.13, d + 0.62], [2.37, 0.14, 1.22], rx=0.11)
    for j in range(3 + r.randint(0, 2)):
        for k in range(3):
            add(
                "crate",
                "timber",
                [-2.6 + j * 0.78, 0.84 + k * 0.123, d + 0.31],
                [0.71, 0.097, 0.55],
                fine=True,
            )
    # Rear heat exchanger and service manifold. The road edge stays clear.
    for j in range(3):
        x2 = -w + 1.15 + j * 1.33
        add("exchanger", "copper", [x2, 1.57, -d - 1.24], [1.07, 2.85, 1.07], tube=True)
        for y in (0.41, 2.75):
            add("collar", "frame", [x2, y, -d - 1.24], [1.12, 0.12, 1.12], tube=True)
        add(
            "feed",
            "copper",
            [x2, 3.03, -d - 0.63],
            [0.23, 1.52, 0.23],
            tube=True,
            rx=pi / 2,
        )
    add(
        "return", "copper", [2, 0.36, -d - 1.86], [0.38, 12, 0.38], rz=pi / 2, tube=True
    )
    for z in range(-64, 75, 23):
        xp = edge + 0.58
        add("foot", "slate", [xp, 0.16, z], [0.49, 0.42, 0.49], tube=True)
        add("socket", "copper", [xp, 0.54, z], [0.24, 0.45, 0.24], tube=True)
        add("shade", "frame", [xp - 1.14, 5.69, z], [0.78, 0.15, 0.36])
        add("lamppost", "frame", [xp, 2.87, z], [0.13, 5.8, 0.13], tube=True)
        add("arm", "copper", [xp - 0.61, 5.7, z], [1.48, 0.104, 0.15])
        add("lamp", "bulb", [xp - 1.14, 5.58, z], [0.63, 0.13, 0.26])
        bulb("street", [xp - 1.14, 5.39, z], 285)
    # Workers' housing beyond the loading apron. No plots in the approach sightline.
    add("walk", "slate", [8, 0.02, -4], [6, 0.19, 65])
    for j in range(12):
        px = 9.2 + (j % 2) * 4.25
        z = -32 + j * 5.95
        top = r.choice([4.8, 7.3, 9.8])
        finish = r.choice(["plaster", "brick", "plaster"])
        add("home", finish, [px, top / 2 - 0.04, z], [5.9, top + 0.08, 5.4])
        add("coping", "frame", [px, top, z], [6.26, 0.29, 5.71])
        add("foundation", "slate", [px, 0.29, z], [6.1, 0.64, 5.54])
        add(
            "drain",
            "copper",
            [px - 3.05, top / 2, z - 2.28],
            [0.14, top, 0.14],
            tube=True,
        )
        add("flue", "frame", [px + 1, top + 0.72, z], [0.52, 1.44, 0.52], tube=True)
        add("cap", "copper", [px + 1, top + 1.4, z], [0.68, 0.17, 0.68], tube=True)
        if j % 3:
            add(
                "cistern",
                "slate",
                [px - 0.86, top + 0.74, z + 0.41],
                [1.72, 1.48, 1.72],
                tube=True,
            )
            for y in (0.28, 1.38):
                add(
                    "band",
                    "copper",
                    [px - 0.86, top + y, z + 0.41],
                    [1.78, 0.11, 1.78],
                    tube=True,
                )
        for level in range(1, int(top / 2.5) + 2):
            y = level * 2.5 - 0.96
            if y + 0.63 >= top:
                continue
            for sign in (1, -1):
                add("lintel", "slate", [px, y - 0.69, z + sign * 2.75], [6, 0.135, 0.3])
                for j1 in (-1, 0, 1):
                    xw = px + j1 * 1.5
                    add("reveal", "frame", [xw, y, z + sign * 2.708], [1, 1.26, 0.06])
                    add(
                        "window",
                        r.choice(["frame", "window"]),
                        [xw, y, z + sign * 2.752],
                        [0.86, 1.1, 0.046],
                    )
                    add(
                        "sash",
                        "frame",
                        [xw, y + 0.18, z + sign * 2.8],
                        [0.9, 0.063, 0.063],
                        fine=True,
                    )
                    add(
                        "sash",
                        "frame",
                        [xw - 0.09, y, z + sign * 2.8],
                        [0.051, 1.13, 0.063],
                        fine=True,
                    )
            add("ledge", "slate", [px - 3, y - 0.71, z], [0.42, 0.115, 5.5])
            for j1 in (-1, 0, 1):
                zw = z + j1 * 1.47
                if level == 1 and not j1:
                    add("entry", "timber", [px - 3.07, 1.21, z], [0.15, 2.32, 1.17])
                    add("transom", "window", [px - 3.16, 1.94, z], [0.06, 0.52, 0.92])
                    add(
                        "lintel",
                        "copper",
                        [px - 3.39, 2.54, z],
                        [0.91, 0.128, 1.8],
                        rz=0.14,
                    )
                else:
                    add("reveal", "frame", [px - 2.96, y, zw], [0.12, 1.26, 1.01])
                    add(
                        "window",
                        r.choice(["frame", "window", "window"]),
                        [px - 3.04, y, zw],
                        [0.08, 1.1, 0.88],
                    )
                    add(
                        "sash",
                        "frame",
                        [px - 3.099, y + 0.22, zw],
                        [0.06, 0.054, 0.9],
                        fine=True,
                    )
            if level > 1 and j % 2 == 0:
                add("balcony", "slate", [px - 3.48, y - 0.79, z], [1.21, 0.14, 4.21])
                for k in range(-4, 5):
                    add(
                        "post",
                        "frame",
                        [px - 4.04, y - 0.25, z + k * 0.51],
                        [0.053, 1.02, 0.053],
                        fine=True,
                    )
                add("rail", "copper", [px - 4.04, y + 0.25, z], [0.078, 0.084, 4.2])
                for k in (-1, 0, 1):
                    add(
                        "wash",
                        r.choice(["linen", "timber", "leaf"]),
                        [px - 4.09, y - 0.08, z + k * 0.74],
                        [0.044, 0.72, 0.58],
                        rz=-0.08,
                        fine=True,
                    )
    # Lower service frontage behind the turn. Repeated vents share the heating circuit.
    for j in range(5):
        z = -13 - j * 11
        add("depot", "brick", [0.5, 1.96, z], [10, 4, 9.8])
        add("cornice", "frame", [0.5, 4, z], [10.52, 0.31, 10.22])
        add("canopy", "copper", [-5.29, 3.22, z], [1.92, 0.11, 7], rz=0.13)
        for k in (-1, 0, 1):
            add("bay", "frame", [-4.54, 1.42, z + k * 2.29], [0.14, 2.91, 2.17])
            add("port", "window", [-4.62, 2.16, z + k * 2.29], [0.045, 0.42, 1.96])
        for k in (-1, 1):
            add(
                "vent",
                "copper",
                [-1.7, 4.44, z + k * 2.29],
                [1.11, 0.91, 1.11],
                tube=True,
            )
    return validate(scene)
