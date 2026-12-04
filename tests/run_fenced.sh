#!/usr/bin/env bash
# Like run_test.sh, but husk runs with tools/heap_fence.cpp preloaded: a write outside a heap block, or an
# access to a freed one, faults at the offending instruction instead of corrupting tcmalloc's free lists
# (which crashes later, inside tcmalloc or in an unrelated function). Slower and larger than a plain run.
# Houdini 22 (tcmalloc) only: husk 21 allocates with jemalloc and aborts in its host-name lookup with the preload.
# Usage: run_fenced.sh <name> [HFS=/opt/hfs21.0] [INSTALL=...]    (FENCE_MIN=<bytes>: smallest block fenced)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
FENCE=$ROOT/build/heap_fence.so
[ "$FENCE" -nt "$ROOT/tools/heap_fence.cpp" ] || g++ -O1 -g -shared -fPIC -std=c++17 -o "$FENCE" "$ROOT/tools/heap_fence.cpp"
HUSK_PRELOAD=$FENCE exec "$ROOT/tests/run_test.sh" "$@"
