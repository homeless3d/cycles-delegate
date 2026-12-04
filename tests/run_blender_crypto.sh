#!/usr/bin/env bash
# Reads the Cryptomatte EXR of M07_cryptomatte with Blender's own Cryptomatte node (needs `blender` 4.x or newer, headless).
# Usage: run_blender_crypto.sh [HFS=/opt/hfs21.0]   (renders the scene with tests/run_test.sh first)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); HFS=${1:-/opt/hfs21.0}
command -v blender > /dev/null || { echo "blender is not installed: skipped"; exit 0; }
"$ROOT/tests/run_test.sh" M07_cryptomatte "$HFS" > /dev/null
blender -b --factory-startup --python "$ROOT/tests/blender/cryptomatte_matte.py" -- "$ROOT/tests/out/$(basename "$HFS" .0)/M07_cryptomatte/M07_cryptomatte.exr" 2>&1 | grep -E "^Crypto|Error|Traceback" 
exit "${PIPESTATUS[0]}"
