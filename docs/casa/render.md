# Casa lighting and render passes

From the fork root, call `casa.render.render(scene, output_directory, "physical", 960)` with a compiled scene. Width sets the landscape camera resolution, with an even height near 2.16 to 1. Output contains a PNG and shared linear passes. Use a fresh directory per scene.

The Python front end samples each material graph in local metres into a 40³ field over its largest use. A constant finish needs a single entry. The C++20 worker reuses Prisma's triangle BVH, Smith GGX BSDF and deterministic samples. It shares part geometry with the GLB compiler. A graph with very fine detail can look softer here than in the UV bake.

The direct-light preview traces sixteen camera samples per pixel, including opaque shadows, short-range ambient occlusion, a distant key and local lights. Light power is total isotropic radiant power in watts before RGB tint. Size in metres jitters the light position within a cube to approximate soft shadows. Place actual lights beside the luminous surfaces they represent. Emissive pixels contribute their own color. Emissive objects and glass let local shadow rays through. No indirect bounce solver runs. The sky, annulus and distant ridges are a procedural directional background. The glass model approximates surface transmission and atmospheric reflection, limited to ten intersections. The first pane traces a reflection ray to the nearest opaque geometry or the distant sky. Deeper layers use sky only. There is no volumetric refraction.

For each image, `passes.npz` contains unclipped display inputs in linear RGB after sample outlier suppression (`linear`), first-hit range along the view ray in metres (`distance`), camera-facing world normals (`normal`) and one-based part indices (`object_id`). The sky has zero for distance, normal and ID. The center ray owns the geometry channels. Antialiased edge colors can cover several surfaces. The PNG adds a soft highlight halo and a film response.

Run `build/venv/bin/python -m unittest discover -s casa/tests -p test_render.py` to verify camera range, first hits and illumination on a controlled panel. The C++ compiler runs on demand after a source/header change. The one-entry in-memory cache includes the serialized scene and camera.

## Compare the three treatments

Call `render_all(scene, output_directory, 960)` to generate physical.png, ink.png and gouache.png using the same visibility, light and camera samples. The returned mapping names each PNG. The single-style function accepts any of those three names.

* **Physical** uses the direct-light output with a shared display curve and two spatial scales of bloom.
* **Ink** quantizes luminance into seven value groups blended with continuous detail. Contours are strongest at normal and depth breaks, thinner at adjacent material changes and lighter in highlights. The sky retains its painted continuous color.
* **Gouache** combines local wash and pigment texture. The low-frequency tooth and directional marks are evaluated at world hit positions. A camera orbit keeps pigment on static surfaces. The wash and soft edges are screen-space effects and can change with resolution.

For a lighting comparison, author alternate lamp power and emission in the scene while keeping mesh geometry and camera identical. Check first-hit IDs and depth before interpreting brightness. A bright silhouette can belong to a glass surface even when its color comes from plants deeper inside the building.

## Baked diffuse lighting

Only `render_all` bakes the extra lighting data. The two exports below are independent of camera position. They are available to downstream tools. The PNGs of the scene still use direct lighting.

* `probes.npz` contains `positions[z,y,x,xyz]` and `irradiance[z,y,x,axis,rgb]`. The grid has 17 × 3 × 11 receivers at heights 0.5, 2.5 and 6.5 m. The `axes` array lists +X, −X, +Y, −Y, +Z, −Z. Each record integrates a spherical Fibonacci set of 128 directions into six cosine-weighted hemispheres. Add explicit shadow-tested lamp and key terms. To shade a diffuse receiver, interpolate neighboring probes, combine the three axes facing the normal with squared normal components, and multiply by albedo divided by π.
* In the same file, `ground_positions[z,x,xyz]` and `ground_irradiance[z,x,rgb]` sample a virtual horizontal receiver 25 mm above y=0 over the central 64 m of the road or its full length if shorter. The map uses 256 rows along +Z and 64 columns along +X. Each point combines direct light with 64 cosine-distributed directions. `ground.png` is a display preview with white diffuse albedo.

Irradiance is linear. The indirect estimate uses sky and illuminated opaque surfaces, passes through glass and limits extreme incoming highlights to 4 per channel for probes and 2 for the ground. Direct lamp contributions remain unclamped. The grid has no interior masking, so placements inside walls and leakage across thin geometry need review. This ground map assumes a flat road. It cannot follow a bank or hill.
