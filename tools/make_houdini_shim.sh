#!/usr/bin/env bash
# Builds a "sysroot" of symlinks over a Houdini install so that find_package()
# modules written for stock library names (libImath.so, libOpenImageIO.so, ...)
# resolve to Houdini's own *_sidefx libraries. Nothing is copied.
# Usage: make_houdini_shim.sh <HFS> <shim_dir>
set -euo pipefail
HFS=${1:?HFS}; SHIM=${2:?shim dir}
rm -rf "$SHIM"; mkdir -p "$SHIM/lib"
# include/ is a real dir of symlinks so OpenImageIO/ can be extended below
mkdir -p "$SHIM/include"
for e in "$HFS"/toolkit/include/*; do ln -s "$e" "$SHIM/include/$(basename "$e")"; done
# Houdini keeps OIIO's bundled pugixml under detail/; Cycles looks for OpenImageIO/pugixml.hpp
rm "$SHIM/include/OpenImageIO"; mkdir "$SHIM/include/OpenImageIO"
for e in "$HFS"/toolkit/include/OpenImageIO/*; do ln -s "$e" "$SHIM/include/OpenImageIO/$(basename "$e")"; done
for h in pugixml.hpp pugiconfig.hpp; do ln -s "$HFS/toolkit/include/OpenImageIO/detail/pugixml/$h" "$SHIM/include/OpenImageIO/$h"; done
for f in "$HFS"/dsolib/lib*.so; do
  b=$(basename "$f")
  ln -sf "$f" "$SHIM/lib/$b"
  case "$b" in *_sidefx.so) ln -sf "$f" "$SHIM/lib/${b%_sidefx.so}.so";; esac
done
# Houdini's Embree is namespaced (embree_3_x_sidefx); Cycles expects global RTC* names.
# Wrapper headers include the real ones and then pull the namespace into scope.
rm "$SHIM/include/embree3"; mkdir "$SHIM/include/embree3"
for e in "$HFS"/toolkit/include/embree3/*; do ln -s "$e" "$SHIM/include/embree3/$(basename "$e")"; done
for h in rtcore.h rtcore_scene.h; do
  rm "$SHIM/include/embree3/$h"
  printf '#pragma once\n#include "%s/toolkit/include/embree3/%s"\nRTC_NAMESPACE_USE\n' "$HFS" "$h" > "$SHIM/include/embree3/$h"
done
# Houdini ships a single Embree 3 shared library
[ -e "$HFS/dsolib/libembree_sidefx.so" ] && ln -sf "$HFS/dsolib/libembree_sidefx.so" "$SHIM/lib/libembree3.so"
echo "shim at $SHIM ($(ls "$SHIM/lib" | wc -l) libs)"
