# Casa asset compiler · Mac workflow

The compiler answers one question. Can one authored place produce re-lightable geometry, physically shaded reference frames, different illustrations and a moving Metal inspection without hand-rebuilding the scene for each tool?

The public fixture is a vaulted nursery block. The approach camera sees the kerb first and a warm fanlight beyond. The vehicle passes the front at a fixed road offset. Foreground lamp standards should move across the glazing faster than the plants behind it. This controlled experiment omits gameplay, people, chapter rules and private art. The default source uses an 8 × 6.65 m footprint, 8 m eaves, 3.52 m vault rise and an 11.37 m offset. A straight 180 m test road isolates motion from steering. Visual quality remains a human decision.

## Start in the fork

The [contribution checklist](contributions.md) explains the separate entry points and how to audit a fix before sharing it.

Use a Mac with Xcode command-line tools and uv. Setup recreates the dedicated `build/venv` with CPython 3.15.3 and synchronizes the exact wheel set in [requirements](../../casa/requirements.txt). The compiler uses [NumPy 2.6](https://github.com/numpy/numpy/releases/tag/v2.6.0) for material fields and single-pass minima and maxima across vertices, material channels and object IDs, Pillow for PNG development and astc-encoder-py plus archspec for native block compression. The original C++ library and Studio controls remain independently testable.

```sh
make -f casa/Makefile setup
./casa-prisma doctor
site=casa/examples/nursery/site.json
./casa-prisma inspect "$site"
./casa-prisma build "$site" --out build/review --astc --width 1440
./casa-prisma validate build/review
./casa-prisma profile build/review
./casa-prisma explain build/review
make -f casa/Makefile check
```

Each write uses a new output directory. Each command emits a JSON result with an exit code. For argument and scene errors read code, field and message. Keep build products in build/ or outside the repository. Use `./prisma` for [Studio recipes](../studio.md) and `./casa-prisma` for [site recipes](../../casa/examples/nursery/site.json). Each command has its own parser and input format. The optional [photographic export](../portable-assets.md) runs separately.

## Seven working boundaries

1. [CLI](../../casa/cli.py) and [stage store](../../casa/store.py). Writes land in a temporary sibling and publish on success. Cache keys include resolved inputs, backend source hashes, host and package versions. The art stage also keys on the compiler version. Every cache hit verifies the file inventory. Camera edits invalidate art alone. Geometry includes material emission, so circuit edits rebuild GLB materials. A native measurement always reruns. Cache entries remain in build/casa-cache until removed. Choose --cache for an isolated replay.
2. [One scene](../../casa/scene.py) and [one material evaluator](../../casa/materials.py). A site resolves to a version 1 scene. Every backend sees the same placed parts, light positions, environment and camera description. The motion proof substitutes a simulation camera. Units are metres, local X then Y then Z rotations in radians, Y up, positive Z toward the viewer. FOV uses vertical degrees. Values for colors are linear RGB. Parts are rigid boxes or circular Y-axis cylinders. Each occurrence has its own ID and role. A lod value of 0 limits it to near views. A value of 1 retains it at either detail level.
3. [Geometry compiler](geometry.md). Both GLBs contain geometry, placements, material factors and two PNG atlases. Scene lights, camera and art direction live in scene.json. GLB alone cannot recover the entire lighting setup. The compiler uses metric charts and custom tangents for the two supported primitives. It does not perform automatic arbitrary-mesh unwrapping. The Metal adapter can read the optional ASTC companions.
4. [Lighting](render.md). Direct lighting, ambient occlusion, glass and local reflected opaque surfaces share the CPU tracer. Probe and ground data are separate outputs for downstream use. The current Metal proof does not sample those files.
5. [Art treatments](render.md#compare-the-three-treatments) and [visual measurements](quality.md). Physical, ink and gouache develop the same trace. Inspect passes.npz before attributing an apparent difference to geometry. The looks are provisional treatments. No numeric score certifies artistic success.
6. [Assembly rules](../../casa/vault.py) and [family checks](../../casa/family.py). The nursery recipe is one bounded architectural grammar. A deterministic permutation covers 144 combinations of bay count, depth, eaves and rise. Seeded crops and housing can change separately. Structural identity hashes only the dimensions, placements and rotations of ribs, mullions and plinths. Distinct hashes cannot prove that a person recognizes 100 different buildings.
7. [Mac Metal proof](apple.md). A separate Swift package links an explicitly selected local Dawn Engine. The CLI hands it the same near model validated in the kit. It uses a simulated coasting pass, native texture uploads, shadows, sky, opaque surfaces and glass. It produces an offline movie and trace. It does not change or install an iPhone app.

## Exercises

```sh
site=casa/examples/nursery/site.json
./casa-prisma resolve "$site" --variant 8 --out build/plan
./casa-prisma render build/plan/scene.json --style ink --out build/ink
./casa-prisma material "$site" copper --out build/swatch
./casa-prisma vary "$site" --count 100 --width 256 --out build/variations
./casa-prisma render "$site" --scenario emergency --out build/dark
./casa-prisma render "$site" --scenario restored --out build/lit
./casa-prisma compare build/dark/physical.png build/lit/physical.png --out build/change
```

Use --width 0 with vary to omit previews. A family produces scene descriptions and optional thumbnails. Build individual members from their scene.json for complete kits. A resolved scene already has one circuit state and one plan. Change the site to request another. Use validate on a source file or a complete build directory. The latter verifies the manifest before checking GLB data, the CPU passes, treatments and any optional movie.

A material graph is ordered. The noise node takes an integer seed and positive XYZ frequencies per metre. Height maps local Y between low and high. Mix blends fields a and b by weight. Mask smooths a source over low to high. Coat blends color, roughness and metallic by a mask multiplied by amount. Scalar nodes must have a unique id and precede consumers. See the streaks and oxidation in [the site](../../casa/examples/nursery/site.json). The swatch samples a square metre at local z=0. The CPU preview uses a finite volume grid. GLB sampling depends on chart density, so the two can differ in fine grain.

## Repeat the Mac proof

Set DAWN_ENGINE to the absolute path of a local DawnEngine Swift package with typed camera projection. See [Apple prerequisites and timing scope](apple.md). To test the reference controls, use the [upstream procedures](../testing.md) and the binary wheel requirements in studio/requirements-csg.txt in a separate environment. The optional live WebGPU check needs the pinned examples/compute dependencies.

```sh
export DAWN_ENGINE="/path/to/DawnEngine"
make -f casa/Makefile check
./casa-prisma build casa/examples/nursery/site.json --out build/drive --astc --drive --width 1440
./casa-prisma validate build/drive
```

One M2 Max run produced 2,095 placements and 275 reusable near meshes. Near and distant models contained 38,132 and 19,944 triangles respectively. Both passed Khronos GLB validation and Blender import. The near color and surface atlases at two mip levels used 4,678,560 bytes in ASTC 6×6 versus 41,943,040 bytes in raw RGBA8. This ratio only concerns texture payload. The measured Metal resources totaled 37,486,928 bytes. The inspection covered 38.1235 m in 300 simulation ticks and 150 output frames. Main command GPU median was 1.22 ms and p95 was 1.87 ms. This excludes initial shadow rendering, CPU preparation, readback and encoding. It cannot predict phone frame rates.

The three power states produced identical first-hit distances, IDs and normals at 1440 × 666. Emergency to restored changed 619,688 RGB pixels. The 100-plan sweep produced 100 distinct structure digests and 100 distinct thumbnail files. It exercised one architectural family. Additional families, automatic distance transitions, sustained hardware tests, art approval and asset rights review remain separate work.

## Compare a Studio photo in Blender

A [portable Studio kit](../portable-assets.md) contains a model, camera, photo settings and any referenced assets. Pass the entire directory to the [Blender replay](../../casa/blender_photo.py). Blender 5.3.1 supplies its own NumPy. A new background process writes a 512-square Cycles image named `blender.png` and refuses to overwrite an existing result.

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P casa/blender_photo.py -- /path/to/kit
```

Blender approximates the Studio light rig. Inspect placement, occlusion and reflections separately from pixel differences. Keep the original kit for future comparisons.

## Synchronize upstream

The shared files match [Prisma dev](https://github.com/Mdx2025/prisma-render/commit/364cf25e349f0ce5886e7b2b65adbe1838d40636). [Upstream PR 28](https://github.com/Mdx2025/prisma-render/pull/28) incorporates [Michael Giraldo’s Mac and GLB work](https://github.com/Mdx2025/prisma-render/pull/21). Run `make check-assets` to cover occlusion, UV transforms and punctual lights. [PR 33](https://github.com/Mdx2025/prisma-render/pull/33) records warnings for unknown extensions and converts the readable content. Inspect the import warnings before accepting an asset.

On macOS, resolve the temporary directory before the upstream source identity test. The default path may include a symbolic link.

```sh
TMPDIR="$(cd "$TMPDIR" && pwd -P)" make check-advance
make -f casa/Makefile audit
```

### December 29, 2026 verification

The Python 3.13.15 and NumPy 2.5.5 fixture and its Python 3.15.3 and NumPy 2.6.0 rebuild produced nine byte-identical files. These were the near and distant GLBs, their two ASTC payloads and two manifests, and the three material preview PNGs. The measured roughness and metallic ranges also matched. The geometry tests now compare bounds to decoded vertices and the kit verifier rejects fractional or out-of-range object IDs.

On macOS 27.3 with Xcode 27.3 and Swift 6.4.4, all 23 compiler tests passed with Python warnings treated as errors. Each texture path delivered 150 decoded frames over 300 simulation ticks with matching camera tracks. A separate Blender 5.3.1 replay of the Espresso studio kit imported 349 meshes and produced an identical PNG after the deprecated world and material node switches were removed. These checks cover offline rendering and make no claim about in-game frame rates.
