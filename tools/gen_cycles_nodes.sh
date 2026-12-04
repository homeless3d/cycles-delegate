#!/usr/bin/env bash
# Regenerates the native Cycles shader nodes from the Cycles registry (M4b).
#   1. build/hou-hfsNN/cyclesDumpNodes writes src/houdini/cycles_nodes.json (every ccl::NodeType::SHADER, sockets, defaults, enums)
#   2. hython tools/gen_cycles_hda.py turns it into src/houdini/otls/HdHouCycles.hda (shader VOP types, render mask "cycles")
# Usage: tools/gen_cycles_nodes.sh [HFS=/opt/hfs21.0]   (needs a configured build/hou-hfsNN, see tools/build.sh)
set -euo pipefail
HFS=${1:-/opt/hfs21.0}; ROOT=$(cd "$(dirname "$0")/.." && pwd); TAG=$(basename "$HFS" .0)
nice -n 19 ninja -C "$ROOT/build/hou-$TAG" cyclesDumpNodes
LD_LIBRARY_PATH="$HFS/dsolib" "$ROOT/build/hou-$TAG/cyclesDumpNodes" "$ROOT/src/houdini/cycles_nodes.json"
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
rm -f src/houdini/otls/HdHouCycles.hda
mkdir -p src/houdini/otls
hython tools/gen_cycles_hda.py src/houdini/cycles_nodes.json src/houdini/otls/HdHouCycles.hda --table docs/cycles_native_nodes.md
