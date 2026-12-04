#!/usr/bin/env bash
# Fetches the OptiX SDK headers (NVIDIA/optix-dev). They are only needed to build; the runtime comes with the NVIDIA
# driver (libnvoptix.so.1). They stay under third_party/, which git ignores: their licence is NVIDIA's, see docs/gpu.md.
# Usage: fetch_optix_headers.sh [dest_dir]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEST=${1:-$ROOT/third_party/optix-dev-8.0.0}
git clone --depth 1 --branch v8.0.0 https://github.com/NVIDIA/optix-dev "$DEST"
