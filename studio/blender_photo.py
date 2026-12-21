"""Run in a fresh background Blender process. Approximate the Studio light rig."""

import json
import math
from pathlib import Path
import sys

import tempfile
import numpy as np
import bpy
from mathutils import Vector


def position(v):
    return Vector((v[0], -v[2], v[1])) * 0.001


def place(name, data, source, target):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = position(source)
    obj.rotation_euler = (
        (position(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    )
    return obj


if not bpy.app.background:
    raise RuntimeError("Run in a new background process")
root = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
dest = root / "blender.png"
if dest.exists():
    raise FileExistsError(dest)
cfg = json.loads((root / "photo.json").read_text())
cam = json.loads((root / "scene.json").read_text())["camera"]
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
assert bpy.ops.import_scene.gltf(filepath=str(root / "model.glb")) == {"FINISHED"}
print(
    "Imported",
    len(bpy.data.meshes),
    "meshes,",
    sum(len(m.uv_layers) > 0 for m in bpy.data.meshes),
    "with UVs,",
    sum(
        n.type == "TEX_IMAGE"
        for m in bpy.data.materials
        if m.node_tree
        for n in m.node_tree.nodes
    ),
    "image nodes",
)
data = bpy.data.cameras.new("Studio")
data.lens = cfg.get("focal_mm", 18 / math.tan(math.radians(cam["fov"]) / 2))
scene.camera = place("Studio", data, cam["eye"], cam["target"])
if "f_stop" in cfg:
    data.dof.use_dof = True
    data.dof.aperture_fstop = cfg["f_stop"]
    data.dof.focus_distance = (
        cfg.get(
            "focus_mm", 1000 * (position(cam["eye"]) - position(cam["target"])).length
        )
        * 0.001
    )
world = bpy.data.worlds.new("Studio")
scene.world = world
world.use_nodes = True
nodes = world.node_tree.nodes
link = world.node_tree.links.new
bg = nodes.get("Background")
bg.inputs["Strength"].default_value = cfg.get("gain", 1)
bg.inputs["Color"].default_value = (0.16, 0.16, 0.16, 1)
if "hdri" in cfg:
    env = nodes.new("ShaderNodeTexEnvironment")
    hdr = (root / cfg["hdri"]).resolve()
    if hdr.parent != root:
        raise ValueError("expected packaged HDR")
    env.image = bpy.data.images.load(str(hdr))
    mapping = nodes.new("ShaderNodeMapping")
    # Convert Prisma azimuth atan2(x,z) to Blender equirectangular longitude.
    mapping.inputs["Scale"].default_value[1] = -1
    mapping.inputs["Rotation"].default_value[2] = math.radians(
        -90 + cfg.get("rotation", 0)
    )
    link(nodes.new("ShaderNodeTexCoord").outputs["Generated"], mapping.inputs["Vector"])
    link(mapping.outputs["Vector"], env.inputs["Vector"])
    link(env.outputs["Color"], bg.inputs["Color"])
lights = cfg.get("lights", [])
if not lights and "hdri" not in cfg:
    lights = [
        dict(
            pos=[-400, 600, 300],
            target=[0, 100, 0],
            radiance=[6, 5.7, 5.4],
            size=[500, 500],
        )
    ]
for i, light in enumerate(lights):
    lamp = bpy.data.lights.new(f"Panel {i}", "AREA")
    lamp.shape = "RECTANGLE"
    lamp.size, lamp.size_y = [x * 0.001 for x in light["size"]]
    peak = max(light["radiance"])
    lamp.color = [v / max(peak, 1e-9) for v in light["radiance"]]
    lamp.energy = math.pi * peak * lamp.size * lamp.size_y
    place(lamp.name, lamp, light["pos"], light["target"])
radius = cfg.get("floor_radius", 10000)
if radius:
    if "sweep" in cfg:
        sweep = cfg["sweep"]
        angle = math.radians(sweep["angle"])
        front = Vector((math.sin(angle), -math.cos(angle), 0))
        side = Vector((-front.y, front.x, 0))
        start = sweep["start"]
        curve = sweep["radius"]
        profile = [(radius, 0)]
        for i in range(33):
            theta = math.pi * i / 64
            profile.append(
                (-start - curve * math.sin(theta), curve * (1 - math.cos(theta)))
            )
        profile.append((-start - curve, 100000))
        vertices = [
            (front * x + side * w + Vector((0, 0, h))) * 0.001
            for x, h in profile
            for w in (-radius, radius)
        ]
        mesh = bpy.data.meshes.new("Sweep")
        mesh.from_pydata(
            vertices,
            [],
            [(i, i + 1, i + 3, i + 2) for i in range(0, len(vertices) - 2, 2)],
        )
        ground = bpy.data.objects.new("Sweep", mesh)
        scene.collection.objects.link(ground)
    else:
        bpy.ops.mesh.primitive_circle_add(
            vertices=128, radius=radius * 0.001, fill_type="NGON"
        )
        ground = bpy.context.object
    floor = bpy.data.materials.new("Ground")
    floor.use_nodes = True
    shader = floor.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*cfg.get("floor", [0.4] * 3), 1)
    shader.inputs["Roughness"].default_value = cfg.get("floor_rough", 0.55)
    ground.data.materials.append(floor)
scene.render.engine = "CYCLES"
scene.cycles.samples = 12
scene.cycles.max_bounces = cfg.get("bounces", 7)
scene.render.resolution_x = scene.render.resolution_y = 512
scene.render.resolution_percentage = 100

# Match the display curve in include/prisma/photoreal.hpp instead of applying
# Blender's default view transform a second time. Blender bundles NumPy.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export import png  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    scene.render.image_settings.file_format = "OPEN_EXR"
    scene.render.filepath = str(Path(tmp) / "linear.exr")
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(scene.render.filepath)
    rgba = np.empty(len(img.pixels), dtype=np.float32)
    img.pixels.foreach_get(rgba)
    x = np.maximum(0, rgba.reshape(512, 512, 4)[::-1, :, :3]) * 2 ** cfg.get("ev", 0)
    a = np.clip(x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14), 0, 1)
    rgb = np.where(a < 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055)
    with dest.open("xb") as f:
        f.write(png(512, (rgb * 255 + 0.5).astype(np.uint8).tobytes()))
