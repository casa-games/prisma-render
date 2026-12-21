# Casa lighting and render passes

From the fork root, call `casa.render.render(scene, output_directory, "physical", 960)` with a compiled scene. Width sets the landscape camera resolution, with an even height near 2.16 to 1. Output contains a PNG and shared linear passes. Use a fresh directory per scene.

The Python front end samples each material graph in local metres into a 40³ field over its largest use. A constant finish needs a single entry. The C++20 worker reuses Prisma's triangle BVH, Smith GGX BSDF and deterministic samples. It shares part geometry with the GLB compiler. A graph with very fine detail can look softer here than in the UV bake.

The direct-light preview traces eight camera samples per pixel, including opaque shadows, short-range ambient occlusion, a distant key and local lights. Light power is total isotropic radiant power in watts before RGB tint. Size in metres jitters the light position within a cube to approximate soft shadows. Place actual lights beside the luminous surfaces they represent. Emissive pixels contribute their own color. Emissive objects and glass let local shadow rays through. No indirect bounce solver runs. The sky, annulus and distant ridges are a procedural directional background. The glass model approximates surface transmission and atmospheric reflection, limited to ten intersections. It does not trace refraction through a volume or reflect local geometry.

For each image, `passes.npz` contains unclipped display inputs in linear RGB after sample outlier suppression (`linear`), first-hit range along the view ray in metres (`distance`), camera-facing world normals (`normal`) and one-based part indices (`object_id`). The sky has zero for distance, normal and ID. The center ray owns the geometry channels. Antialiased edge colors can cover several surfaces. The PNG adds a soft highlight halo and a film response.

Run `build/venv/bin/python -m unittest discover -s tests -p test_render.py` to verify camera range, first hits and illumination on a controlled panel. The C++ compiler runs on demand after a source/header change. The one-entry in-memory cache includes the serialized scene and camera.
