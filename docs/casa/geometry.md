# Casa geometry and textures

The scene compiler and the CPU reference renderer share [one primitive implementation](../../casa/geometry.py). A part uses full dimensions in metres, local axes with Y up, local X then Y then Z rotations in radians, and a centre in world space. Only rigid transforms are emitted. A box or Y-axis cylinder of the same size and material reuses one indexed mesh at every placement. This saves storage. A runtime still decides how to batch draws.

## Which files belong together?

| Resource | Contents |
| --- | --- |
| `model.glb` | Full detail with 32-sided cylinders and all parts |
| `model-lod1.glb` | Distant detail with 12-sided cylinders and only parts marked `lod: 1` |
| `model.astc.json`, `model.astc.bin` | Optional Metal texture metadata and compressed blocks paired with the full model |
| `model-lod1.astc.json`, `model-lod1.astc.bin` | Optional compressed pair for the distant model |

Each GLB carries two PNG images and the matching UV layout. Textures and meshes must change together across levels of detail. Cameras, light rigs and artistic processing belong to the scene and renderer. These meshes are for shading under new lights. A source recipe should travel with the GLBs if it must remain editable.

The first atlas is sRGB base color. The second is linear, with roughness in green and metallic in blue. Opacity and emission remain material properties. Radiance above one uses `KHR_materials_emissive_strength`. Opaque surfaces are single sided. The tangents are analytic, with handedness +1. A validator can report unused tangents because the current graph has no normal-map output.

## Where does resolution go?

A **chart** is one continuous surface unrolled onto a rectangle. Each box face gets a chart. Cylinder walls unwrap by accumulated chord length with one seam, and each cap has its own planar chart. The surface field is sampled in local metres, including on the wrap seam. Baking preserves the pattern when a part is moved. Boundaries get four duplicate edge pixels. UVs land on texel centres.

A **texel** is a pixel in a texture. The target for a varying material is 32 texels per metre near and 16 far, measured along each chart axis. A constant material uses a 2 × 2 patch. A very long surface such as the road is capped at 512 samples per axis near or 256 far. This keeps large ground planes from consuming the entire atlas. It also means that fine road markings need distinct authored geometry or a separate tiling material. Inspect the actual result at the driving camera.

Charts pack in decreasing height order into a power-of-two square. The compiler halves the density when necessary, down to one texel per metre. If the atlas would still exceed 2048 pixels per side near or 1024 far, the stage fails. Split the scene into smaller sections. The reported density is a target before per-axis caps. Compare chart pixels against allocated pixels to understand the cost of gutters. Triangle counts include repeated placements. Vertex counts represent stored vertices.

## Reading compressed output

The optional sidecar holds ASTC 6 × 6 blocks. Read each texture's format, dimensions, byte offset, row stride and length from its JSON. Use the sRGB format for base color and linear LDR for metallic and roughness. Each texture has exactly two levels. Origins and padded extents align to 12 pixels, keeping 6 × 6 blocks separate even after halving. Minification runs in linear light. Generating further whole-atlas levels can mix neighbouring patches. Consumers should clamp sampling to these levels. The GLB sampler uses bilinear filtering without generated mipmaps.

The report compares raw ASTC bytes to equivalent unpacked RGBA8 bytes at both levels. This comparison excludes the companion PNGs and device allocation overhead. Device sampling and timing require a separate measurement.

## Checks

Run `make -f casa/Makefile setup`, then `build/venv/bin/python -m unittest discover -s casa/tests -p test_geometry.py`. The [tests](../../casa/tests/test_geometry.py) check triangle winding, UV orientation, tangent bases, the cylinder seam, a known world rotation, non-overlapping allocations, metre scale, material samples in the emitted PNGs, mesh reuse, detail reduction, stable bytes and ASTC decoding. The unit fixture is synthetic. Run the actual application scene through a GLB validator and inspect it in motion as an additional check.
