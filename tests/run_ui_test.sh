#!/usr/bin/env bash
# Checks the Render Settings UI (the .ds files) and the native Cycles shader nodes (M4b) with hython. Usage: run_ui_test.sh [HFS=/opt/hfs21.0] [INSTALL=install/hfs21]
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
HFS=${1:-/opt/hfs21.0}; INSTALL=${2:-$ROOT/install/$(basename "$HFS" .0)}
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
export LD_LIBRARY_PATH="$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export HOUDINI_PATH="$INSTALL/houdini;&" HOUDINI_PACKAGE_SKIP=1  # an installed RPM (a package in $HFS/packages) would register its delegate first
export OCIO=${OCIO:-$(ls "$HFS"/packages/ocio/houdini-config-*.ocio | head -1)}  # what the skipped stock package sets
hython "$ROOT/tests/ui/check_render_settings_ui.py"
hython "$ROOT/tests/ui/check_cycles_nodes_ui.py"
