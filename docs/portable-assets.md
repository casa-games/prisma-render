# Portable Studio assets

Use the Casa Games branch `codex/portable-assets`. Build on a Mac with Python 3.10+ and a C++20 compiler. Run from the repository root. Choose fresh destinations. Paths inside the original photo settings resolve from the working directory.

## Generate a complete example

```sh
make build/studio
work=$(mktemp -d)
python3 benchmarks/espresso/photo/takes.py "$work/shots" --prepare-only
python3 studio/package_photo.py "$work/shots/studio.json" \
  --photo "$work/shots/studio-photo.json" --out "$work/kit"
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  -P studio/blender_photo.py -- "$work/kit"
open "$work/kit"
```

Swap both occurrences of studio in the shot filenames for morning or macro to inspect the other cameras. The optional Blender command requires Blender with Cycles and bundled NumPy. It writes blender.png at 512 square. Use trusted kits. The package contains the editable model, photo settings and copies of the explicitly referenced files. Review their redistribution rights before sharing.

- **model.glb** carries geometry, animation, embedded textures and an editable Studio recipe. Import the GLB in a standard viewer for relighting. Studio import recovers the model recipe only.
- **reference.png** shows the original CPU renderer. This is the source look for art review.
- **scene.json**, **photo.json** and the numbered HDR and PPM files form a portable lighting and material recipe. Run Prisma from inside the kit when replaying it. The Blender script reads that recipe for camera, HDR environment, rectangular lamps, floor, backdrop, exposure and display curve. It renders the GLB geometry and materials. Shader models, panel orientation, depth of field, marble, sampling and indirect illumination can differ. There is no baked indirect light map.

To generate just the textured model, run the following from the repository root after preparing shots.

```sh
./studio-reference export "$work/shots/studio.json" --photo "$work/shots/studio-photo.json" --out "$work/model.glb"
```

Omit --photo for the original editable export. A bare GLB never loads an external lighting rig automatically. The CLI reports lighting as external.

## Quality and cost

Pure planar color maps retain their source pixels with repeating local UVs. Other mapped finishes use the C++ Photoreal texture evaluator in object space. Each triangle gets a padded patch in a shared atlas per material. The exporter embeds sRGB base color, linear roughness in green, metallic multiplier in blue and tangent-space normals. Height maps displace existing vertices in millimetres. This cannot add detail between vertices. A changed pose can reuse the baked materials.

Use --tile 10 by default, from 6 to 64 pixels per edge including gutters. Doubling it roughly quadruples texture area. Each atlas side must fit 4096 pixels and the complete GLB must fit 96 MiB. Equal-sized patches undersample large triangles, can bleed at distant mip levels and require split vertices. Tangents follow the atlas and may change brushed highlights. Inspect moving close-ups before using these assets in a game. The three Espresso examples carry 25 images each and occupy about 21–22 MiB on disk. GPU memory, frame rate and native app compatibility have not been measured.

## Existing glTF input

`python3 studio/gltf_export_ir.py input.glb output.glb` preserves secondary UVs, texture coordinate overrides, occlusion strength and static point, spot and directional lights. It flattens light transforms into world space. Animated light parenting and the PRMW v1 runtime transport are outside this GLB path. Unknown required extensions fail early. Optional unknown extensions produce warnings. Supported extension names do not guarantee every material subfield. See [assets](assets-gltf.md).

## Verification

Run `make check-assets check-portable check-photo check-studio check-atelier check`. The portable test relocates the kit, hides the originals, compares bytes on replay, checks material slots, moves a surface by 1 mm and exercises failure paths.

On Apple silicon with Blender 5.3.1, 512 square, 16 Prisma samples and 12 Cycles samples, the mean absolute difference per 8-bit RGB channel against reference.png was 5.75 for studio, 4.88 for morning and 11.70 for macro. The same corrected rigs with Blender's default display transform measured 24.22, 24.66 and 17.92 respectively. These observations depend on the shots and rendering setup. They are neither performance results nor an acceptance threshold. Khronos glTF Validator 2.0.0-dev.3.10 reported zero errors and warnings for all three kits, with informational non-power-of-two notices.
