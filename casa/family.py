"""Compile scene variants and record architectural identities independently of paint."""

import hashlib
import math
from PIL import Image, ImageDraw
from .store import encode, sha
from .vault import generate


def identity(scene):
    structure = [
        [p[k] for k in ("shape", "center", "size", "rotation")]
        for p in scene["parts"]
        if p["role"] in ("rib", "mullion", "plinth")
    ]
    return hashlib.sha256(encode(structure)).hexdigest()


def family(site, out, count, scenario, width):
    if not 1 <= count <= 144:
        raise ValueError("count must be 1..144")
    if width and not 128 <= width <= 640:
        raise ValueError("sheet thumbnail width must be 128..640")
    seen = set()
    manifest = []
    if width:
        from .render import render

        cols = math.ceil(math.sqrt(count))
        height = 2 * round(width / 4.32)
        sheet = Image.new(
            "RGB", (cols * width, math.ceil(count / cols) * (height + 20)), (13, 17, 29)
        )
        labels = ImageDraw.Draw(sheet)
    for i in range(count):
        scene = generate(site, i, scenario)
        key = identity(scene)
        if key in seen:
            raise ValueError(f"duplicate structure {i}")
        seen.add(key)
        folder = out / f"{i:03}"
        folder.mkdir()
        path = folder / "scene.json"
        path.write_bytes(encode(scene))
        entry = dict(index=i, structure=key, scene=sha(path), parts=len(scene["parts"]))
        if width:
            thumb = render(scene, folder, "ink", width)
            x, y = i % cols * width, i // cols * (height + 20)
            with Image.open(thumb) as im:
                sheet.paste(im, (x, y))
            labels.text((x + 6, y + height + 2), f"{i:03}    {key[:8]}", fill="#b6cfda")
            entry["ink"] = sha(thumb)
            (folder / "passes.npz").unlink(missing_ok=True)
        manifest.append(entry)
    if width:
        sheet.save(out / "sheet.png")
    (out / "family.json").write_bytes(encode(manifest))
    return dict(count=count, distinct=len(seen), previews=count if width else 0)
