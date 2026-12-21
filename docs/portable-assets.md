# Portable Studio assets

[Studio](studio.md) exports editable models with `./prisma export`. The optional `studio/export_photo.py` tool also embeds textures from explicit [Photoreal settings](photoreal.md). Use `studio/package_photo.py` to include the lighting recipe and a reference render alongside the GLB.

Use Python 3.10+ and a C++20 compiler. Run from the repository root and choose fresh destinations. The original photo settings resolve asset paths from the working directory.

## Generate a complete example

```sh
make build/studio
work=$(mktemp -d)
python3 benchmarks/espresso/photo/takes.py "$work/shots" --prepare-only
python3 studio/package_photo.py "$work/shots/studio.json" \
  --photo "$work/shots/studio-photo.json" --out "$work/kit"
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  -P studio/blender_photo.py -- "$work/kit"
```

Replace `studio` in both shot filenames with `morning` or `macro` to inspect the other cameras. Use a fresh kit directory for each shot. The optional Blender command requires Blender with Cycles and bundled NumPy. It writes a 512 × 512 image named `blender.png`. Use trusted kits. The package contains the editable model, photo settings and copies of the explicitly referenced files. Review their redistribution rights before sharing.

- **model.glb** carries geometry, animation, embedded textures and an editable Studio recipe. Import the GLB in a standard viewer for relighting. Studio import recovers the model recipe only.
- **reference.png** shows the original CPU renderer. This is the source look for art review.
- **scene.json**, **photo.json** and the numbered HDR and PPM files form a portable lighting and material recipe. Run Prisma from inside the kit when replaying it. The Blender script reads that recipe for camera, HDR environment, rectangular lamps, floor, backdrop, exposure and display curve. It renders the GLB geometry and materials. Shader models, panel orientation, depth of field, marble, sampling and indirect illumination can differ. There is no baked indirect light map.

## Export a single model

After preparing the shots, compare an ordinary editable export with a textured one.

```sh
./prisma export "$work/shots/studio.json" --out "$work/plain.glb"
python3 studio/export_photo.py "$work/shots/studio.json" \
  --photo "$work/shots/studio-photo.json" --out "$work/model.glb"
./prisma import "$work/model.glb" --out "$work/recovered.json"
```

Both exports accept `--time` in seconds and preserve the editable scene. Only the texture exporter takes `--photo` and `--tile`. Its JSON result includes the embedded image count and reports `"lighting":"external"`. Load the lighting separately or use the kit.

From the repository root, switch into the kit in a subshell to replay the reference render with the copied assets.

```sh
prisma="$PWD/prisma"
(cd "$work/kit" && "$prisma" render scene.json --photo photo.json \
  --width 512 --spp 16 --out repeat.png)
```

## Quality and cost

Pure planar color maps retain their source pixels with repeating local UVs. Other mapped finishes use the C++ Photoreal texture evaluator in object space. Each triangle gets a padded patch in a shared atlas per material. The exporter embeds sRGB base color, linear roughness in green, metallic multiplier in blue and tangent-space normals. Height maps displace existing vertices in millimetres. This cannot add detail between vertices. A changed pose can reuse the baked materials.

The default is `--tile 10`. Choose 6 to 64 pixels per edge including gutters. Doubling it roughly quadruples texture area. Each atlas side must fit 4096 pixels and the complete GLB must fit 96 MiB. Equal-sized patches undersample large triangles, can bleed at distant mip levels and require split vertices. Tangents follow the atlas and may change brushed highlights. Inspect moving close-ups for seams. The three Espresso examples carry 25 images each and occupy about 21–22 MiB on disk. GPU memory, frame rate and native app compatibility have not been measured.

## Existing glTF input

`python3 studio/gltf_export_ir.py input.glb output.glb` preserves secondary UVs, texture coordinate overrides, occlusion strength and static point, spot and directional lights. It flattens light transforms into world space. Animated light parenting and the PRMW v1 runtime transport are outside this GLB path. Unknown required extensions fail early. Optional unknown extensions produce warnings. Supported extension names do not guarantee every material subfield. See [assets](assets-gltf.md).

## Verification

Run `make check-assets check-portable check-photo check-studio check-atelier check`. The portable test checks the two export interfaces, relocates a kit, hides the originals and compares both outputs byte for byte on replay. It also checks material slots, pose recovery, 1 mm of displacement and rejection of invalid maps, tile sizes and occupied destinations.

On Apple silicon with Blender 5.3.1, 512 square, 16 Prisma samples and 12 Cycles samples, the mean absolute difference per 8-bit RGB channel against reference.png was 5.75 for studio, 4.88 for morning and 11.70 for macro. The same corrected rigs with Blender's default display transform measured 24.22, 24.66 and 17.92 respectively. These observations depend on the shots and rendering setup. They are neither performance results nor an acceptance threshold. Khronos glTF Validator 2.0.0-dev.3.10 reported zero errors and warnings for all three kits, with informational non-power-of-two notices.
