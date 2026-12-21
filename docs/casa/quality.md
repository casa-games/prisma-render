# Reading the visual checks

[Quality code](../../casa/quality.py) and [known image pairs](../../casa/tests/test_quality.py) distinguish numerical differences from production decisions. Use two opaque RGB PNGs of the same dimensions and sRGB encoding. Render the same view, sample count and lighting when checking a regression. No resampling, registration, ICC conversion or alpha compositing occurs.

From the fork root after `make -f casa/Makefile setup`, substitute an existing kit path for `build/kit`.

```sh
build/venv/bin/python - <<'PY'
from pathlib import Path
from casa.quality import compare, verify
kit = Path("build/kit")
print(verify(kit))
print(compare(kit/"physical.png", kit/"ink.png", Path("build/review")))
PY
```

The optional heatmap uses maximum absolute RGB difference per pixel. Black means identical. Red saturates at 32 values of change and yellow at 96. White means a full channel reversal. The scale stays fixed across comparisons.

| Measurement | Interpretation |
| --- | --- |
| MAE | Average absolute change across 8-bit RGB channels |
| RMSE | Root mean square change, with extra weight on large discrepancies |
| PSNR | Peak signal to noise ratio in dB relative to 255. Identical images report null for infinite PSNR |
| SSIM | Mean luminance structure score over non-overlapping 8 × 8 blocks. Uses Rec. 709 weights on encoded RGB, population moments, replicated edges and constants 0.01 and 0.03. Identical images score one. Other window conventions differ |
| Delta E 76 | Mean Euclidean distance in CIELAB after sRGB decoding with D65 white |
| Changed pixels | Number with any exact change in RGB |

The kit check compares ink and gouache separately with physical shading. Their differences are intentional. Approval needs review at actual presentation size and in motion. A high SSIM can hide a disappearing reflection in a small window.

The checker verifies placement and material references in both detail levels, required GLB attributes, atlas signatures, detail reduction, pass alignment, finite radiance, surface normals, visible IDs, positive hit distances and distinct treatments. Coverage is the fraction of pixels with a first hit. A glass pane can hide additional contributors from that count. For the optional Metal drive it checks the near GLB digest, indexed triangle count, single-track MP4 sample count, simulation tick sequence, increasing station and finite GPU times. It does not decode the film or infer iPhone performance. Run Khronos validation separately for format conformance.
