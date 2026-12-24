#!/usr/bin/env bash
# Install the 2.5D depth model (Depth Anything V2 Small, int8 ONNX, Apache-2.0) at a pinned revision and checksum.
# Keep the URL and checksum in step with src/foliocase/video/motion/depth.py.
set -euo pipefail

dir="${FOLIOCASE_MOTION_MODELS:-$HOME/.cache/foliocase/motion-models}"
file="$dir/depth-anything-v2-small-int8.onnx"
sha=fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d
url="https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/4472b7362082ad9968fee890ca0f1e5aca36b93d/onnx/model_quantized.onnx"

mkdir -p "$dir"
if ! printf '%s  %s\n' "$sha" "$file" | sha256sum --check --status 2>/dev/null; then
  curl --fail --silent --show-error --location --retry 2 --output "$file.part" "$url"
  printf '%s  %s\n' "$sha" "$file.part" | sha256sum --check
  mv "$file.part" "$file"
fi
if [ -n "${GITHUB_ENV:-}" ]; then
  printf 'FOLIOCASE_MOTION_MODELS=%s\n' "$dir" >> "$GITHUB_ENV"
fi
echo "Depth model ready."
