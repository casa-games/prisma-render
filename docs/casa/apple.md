# Mac Metal drive

The inspection camera rides along the street centerline, looking 37 degrees forward from broadside. Watch the copper ribs separate from the plants, the housing slip behind them and the lamp move faster than the roof against the fixed planet. The review has no controls, school, HUD or visible driver. It tests relative motion and asset transfer. Gameplay and a human review remain separate.

## Reproduce

Use a Mac with Metal, Swift 6.4, macOS 27.3, ffmpeg including libx264 and a separate checkout of Dawn Engine 7. Set `DAWN_ENGINE` to the absolute path of its Swift package. The fork contains no Dawn code or game assets. After the main setup, run these commands from the fork root with a fresh output path.

```sh
export DAWN_ENGINE="/path/to/Dawn/MVP/Engine"
./casa-prisma build casa/examples/nursery/site.json --out build/review --engine "$DAWN_ENGINE" --drive --astc
build/venv/bin/python -m unittest -v casa.tests.test_apple
```

The native test runs only with DAWN_ENGINE set. It validates the projection and monotonic station on every sample and compares every decoded frame to its predecessor. The independent packing test verifies the transform, units, normal, coordinate sign and UV bounds of a rotated box without requiring Metal.

## What the measurement covers

Read drive.mp4 beside metal.json. The file records the input GLB digest, actual device, near triangle count, selected texture format, memory allocation and 150 samples. Each anchor tracks the same four-metre-high point over the origin, even after it exits the camera. The five seconds contain 300 offline physics ticks. A standard Dawn vehicle initially coasts at 8 m/s along the straight centerline with the standard road model. The camera starts 25 m before the origin, 1.62 m high. Each 30 Hz frame follows two 60 Hz ticks. The final distance includes drag. Frame timing covers the main Metal command on the GPU alone. It excludes the one-time sun shadow, CPU work, file reads, readback and movie encoding. The bytes field totals the vertex and lamp buffers, both atlases, framebuffer, depth and shadow map. Neither figure predicts sustained phone performance.

## Handoff

The Python adapter reads the compiler's indexed near GLB subset, expands rigid instances into a temporary triangle buffer and maps glTF negative Z forward into Dawn positive Z forward. The SwiftPM host links the supplied DawnEngine package. It uses DriveSession, CameraFrame and RenderGraph. The GPU samples ASTC 6x6 blocks directly on compatible hardware, or embedded PNG textures via MetalKit when the companion is absent. A static 2048-square directional shadow pass covers the central 48 m. Sky, opaque surfaces and distance-sorted panes share one depth attachment. Transparent objects sort by center. The approximation can fail for intersecting panels. Shading uses the authored environment, lamp intensities, roughness, metal and emission. Sky noise, glass and shadows differ from the CPU tracer. This proof uses the near asset throughout. There is no automatic LOD transition, live steering or installation in the game.
