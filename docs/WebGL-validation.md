# WebGL 1 and rendering regression checks

The native WebGL implementation is an opt-in Linux preview. Passing the focused
checks below does not establish full WebGL 1 conformance or pixel equivalence
for arbitrary websites. Keep the limitations in [WebGL-preview.md](WebGL-preview.md)
visible when distributing a build.

## Native WebGL tests

Build the CLI and helper, install bubblewrap, and use the matching graphics
runtime described in the preview instructions. Do not disable the sandbox to
make a test pass. A denied namespace or missing runtime is an environment
failure, not a successful test or a reason to silently skip native coverage.

```bash
CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2 cargo build --locked --release \
  -p obscura-cli --bins --features render,native-webgl
CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2 cargo build --locked --release \
  -p obscura-webgl --bin obscura-webgl-helper

export OBSCURA_WEBGL_ENABLE=1
export OBSCURA_WEBGL_HELPER="$PWD/target/release/obscura-webgl-helper"
export OBSCURA_WEBGL_RUNTIME_DIR=/absolute/path/to/matching/runtime

cargo nextest run --locked --release -p obscura-webgl --no-fail-fast
cargo nextest run --locked --release -p obscura-webgl --test helper \
  --run-ignored only --test-threads 2 --no-fail-fast
cargo nextest run --locked --release -p obscura-js --features native-webgl \
  --test webgl --test webgl_realms \
  --run-ignored only --test-threads 2 --no-fail-fast
```

The normal render suite does not activate these ignored native integration
tests. The `PR / WebGL 1` CI job explicitly enables them and first requires a
working sandboxed context. Its graphics libraries are checked against the
tracked SHA-256 manifest.

Uniform regressions exercise scalar/vector/matrix uploads with actual shader
output, typed-array offsets and intrinsic data access, argument conversions,
invalid lengths, stale and foreign locations, context loss, and borrowed methods
across same-origin realms. Resource tests bound generic uniform iterators and
ensure page changes to array prototypes cannot bypass those limits. Readback
tests cover viewport/scissor conversion, destination views, and pack padding.

## Deterministic pixel tests

```bash
cargo nextest run --locked --release -p obscura-render --features paint \
  --test replaced_content_pixels
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s render-repros -p test_check.py -v
```

The Rust tests inspect image, video-poster, and canvas pixels for padding,
borders, both box-sizing modes, contain letterboxing, shifted object positions,
and rounded clipping under an ancestor's overflow clip. Integer-aligned regions
use exact RGBA comparisons. Rounded edges use a crop of the original shape so
the test checks clipping without assuming a different antialiasing algorithm.

For paired browser evidence, capture `render-repros/replaced-content-boxes.html`
with Obscura and Chromium at 900 by 1000 CSS pixels, device scale 1, and a
two-second settle. Name the files `replaced-content-boxes.obscura.png` and
`replaced-content-boxes.chrome.png` in a disposable directory outside the repo,
then run `python3 render-repros/check.py /absolute/path/to/captures`.
The checker accepts focused fixture subsets, but rejects an empty set,
unreadable screenshots, mismatched dimensions, and failed expected pixels.
Pixel-distance metrics remain diagnostics; inspect the images and semantic
checks before concluding that a rendering change is correct.

Run the full release nextest suite, the release build, and the pinned obstacle
course described in `AGENTS.md` before merging. Run network regressions with
`--features stealth` as well when changing the alternate transport.
