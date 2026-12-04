#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Builds OSL 1.13.12 as static libraries against the OIIO, Imath and OpenEXR of a Houdini install, so that Cycles can be
# configured with WITH_CYCLES_OSL=ON (see docs/osl.md). Fetches LLVM 17 and the OSL source into third_party/ if missing.
# Usage: build_osl.sh <HFS>        result in third_party/osl-1.13.12-<TAG> (TAG = hfs21, hfs22)
# Houdini ships no Boost and no pugixml. OSL only needs them for flat_map, flat_set, thread_specific_ptr and hash_combine, and
# for an XML reader: the shim below forwards those headers to Houdini's hboost and to the copy of pugixml inside OIIO.
set -euo pipefail
HFS=${1:?HFS}
TAG=$(basename "$HFS"); TAG=${TAG%.0}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
TP=$ROOT/third_party
LLVM_VERSION=17.0.6
OSL_TAG=v1.13.12.0
LLVM=$TP/llvm-$LLVM_VERSION
SRC=$TP/osl-src-1.13.12
PREFIX=$TP/osl-1.13.12-$TAG
BLD=$ROOT/build/osl-$TAG
DEPS=$ROOT/build/osl-deps-$TAG
JOBS=${JOBS:-6}
mkdir -p "$TP"

if [ ! -x "$LLVM/bin/llvm-config" ]; then
  name=clang+llvm-$LLVM_VERSION-x86_64-linux-gnu-ubuntu-22.04
  dl=$(mktemp -d "$TP/llvm-dl.XXXXXX")
  curl -sS -L --fail -o "$dl/$name.tar.xz" \
    "https://github.com/llvm/llvm-project/releases/download/llvmorg-$LLVM_VERSION/$name.tar.xz"
  nice -n 19 ionice -c3 tar -xJf "$dl/$name.tar.xz" -C "$dl"
  mv "$dl/$name" "$LLVM"
  rm -rf "$dl"
fi
[ -d "$SRC" ] || git clone -q --depth 1 --branch "$OSL_TAG" \
  https://github.com/AcademySoftwareFoundation/OpenShadingLanguage.git "$SRC"

# Dependency shim: only the Houdini headers OSL needs, so nothing else in the toolkit (pxr, fmt, ...) gets on the include path.
rm -rf "$DEPS"; mkdir -p "$DEPS/include"
for d in hboost OpenImageIO Imath OpenEXR; do ln -s "$HFS/toolkit/include/$d" "$DEPS/include/$d"; done
for h in container/flat_map container/flat_set thread/tss functional/hash; do
  mkdir -p "$DEPS/include/boost/$(dirname "$h")"
  printf '#pragma once\n#include <hboost/%s.hpp>\nnamespace boost = hboost;\n' "$h" > "$DEPS/include/boost/$h.hpp"
done
printf '#pragma once\n#include <OpenImageIO/detail/pugixml/pugixml.hpp>\n' > "$DEPS/include/pugixml.hpp"

ver() { sed -n "s/^#define $2 \"\(.*\)\"/\1/p" "$HFS/toolkit/include/$1" | head -1; }
OIIO_VER=$(basename "$(readlink -f "$HFS/dsolib/libOpenImageIO_sidefx.so")"); OIIO_VER=${OIIO_VER##*.so.}
IMATH_VER=$(ver Imath/ImathConfig.h IMATH_VERSION_STRING)
EXR_VER=$(ver OpenEXR/OpenEXRConfig.h OPENEXR_VERSION_STRING)

# config <package> <version> <cmake lines>: a minimal <Package>Config.cmake, Houdini ships none of these.
config() {
  local dir=$DEPS/cmake/$1; mkdir -p "$dir"
  printf 'set(PACKAGE_VERSION %s)\nset(PACKAGE_VERSION_COMPATIBLE TRUE)\n' "$2" > "$dir/$1ConfigVersion.cmake"
  printf 'set(%s_VERSION %s)\n%s\n' "$1" "$2" "$3" > "$dir/$1Config.cmake"
}
# target <name> <libraries...>: an interface target for Houdini's libraries, with the shim's headers. Not SHARED IMPORTED because
# OSL's FindOpenEXR.cmake reads the libraries from INTERFACE_LINK_LIBRARIES.
target() {
  local name=$1 libs=() l; shift
  for l in "$@"; do libs+=("$HFS/dsolib/$l"); done
  local IFS=';'
  cat <<EOF
if(NOT TARGET $name)
  add_library($name INTERFACE IMPORTED)
  set_target_properties($name PROPERTIES
    INTERFACE_INCLUDE_DIRECTORIES "$DEPS/include;$DEPS/include/Imath"
    INTERFACE_LINK_LIBRARIES "${libs[*]}")
endif()
EOF
}
config Imath "$IMATH_VER" "$(target Imath::Imath libImath_sidefx.so)
$(target Imath::Half libImath_sidefx.so)"
config OpenEXR "$EXR_VER" "$(target OpenEXR::OpenEXR libOpenEXR_sidefx.so libOpenEXRCore_sidefx.so)
$(target OpenEXR::Iex libIex_sidefx.so)
$(target OpenEXR::IlmThread libIlmThread_sidefx.so)"
config OpenImageIO "$OIIO_VER" "$(target OpenImageIO::OpenImageIO libOpenImageIO_sidefx.so libOpenImageIO_Util_sidefx.so)
$(target OpenImageIO::OpenImageIO_Util libOpenImageIO_Util_sidefx.so)
set(OPENIMAGEIO_INCLUDES \"$DEPS/include\")
set(OPENIMAGEIO_INCLUDE_DIR \"$DEPS/include\")
set(OPENIMAGEIO_LIBRARIES OpenImageIO::OpenImageIO)"
config pugixml 1.14 "add_library(pugixml::pugixml INTERFACE IMPORTED)
set_target_properties(pugixml::pugixml PROPERTIES INTERFACE_INCLUDE_DIRECTORIES \"$DEPS/include\")"

# OSL compiles its shadeops to bitcode with LLVM's clang. Clang 17 cannot parse the libstdc++ of GCC 16, and libc++ would give a
# std::__1 mangling for ustring::make_unique that Houdini's OIIO does not export, so it needs the libstdc++ of a GCC up to 15.
GCC_DIR=
for d in $(ls -d /usr/lib/gcc/x86_64-*/* 2>/dev/null | sort -t/ -k6 -V -r); do
  v=$(basename "$d"); v=${v%%.*}
  if [ "$v" -le 15 ] && [ -d "/usr/include/c++/$(basename "$d")" ]; then GCC_DIR=$d; break; fi
done
[ -n "$GCC_DIR" ] || { echo "build_osl.sh: need the C++ headers of a GCC up to 15 for clang 17 (libstdc++ of GCC 16 fails)" >&2; exit 1; }
cat > "$DEPS/bc-clang++" <<EOF
#!/bin/sh
exec "$LLVM/bin/clang++" --gcc-install-dir="$GCC_DIR" -include cstdint "\$@"
EOF
chmod +x "$DEPS/bc-clang++"

# LLVM's -ltinfo is only for coloured messages on a terminal. A stub says there is no terminal, which also spares the plugin a
# runtime dependency on the system's ncurses; hidden, so it cannot replace the real functions for anything else in the process.
mkdir -p "$DEPS/lib"
cat > "$DEPS/tinfo_stub.c" <<'EOF'
#define HIDDEN __attribute__((visibility("hidden")))
struct term;
HIDDEN int setupterm(const char *t, int fd, int *err) { (void)t; (void)fd; if (err) *err = -1; return -1; }
HIDDEN int tigetnum(const char *c) { (void)c; return -2; }
HIDDEN struct term *set_curterm(struct term *t) { (void)t; return 0; }
HIDDEN int del_curterm(struct term *t) { (void)t; return 0; }
EOF
cc -O2 -fPIC -c "$DEPS/tinfo_stub.c" -o "$DEPS/tinfo_stub.o"
ar rcs "$DEPS/lib/libtinfo.a" "$DEPS/tinfo_stub.o"

# oslc runs during the build to compile the standard shaders, and it links Houdini's OIIO.
export LD_LIBRARY_PATH=$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
cmake -S "$SRC" -B "$BLD" -G Ninja --fresh \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_INSTALL_LIBDIR=lib \
  -DCMAKE_CXX_STANDARD=17 \
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
  -DCMAKE_PREFIX_PATH="$DEPS/cmake" \
  -DCMAKE_EXE_LINKER_FLAGS="-L$DEPS/lib" \
  -DBUILD_SHARED_LIBS=OFF \
  -DLLVM_ROOT="$LLVM" -DLLVM_DIRECTORY="$LLVM" -DLLVM_STATIC=ON -DLLVM_BC_GENERATOR="$DEPS/bc-clang++" \
  -DBOOST_CUSTOM=ON -DBoost_FOUND=ON -DBoost_VERSION=108500 \
  -DBoost_INCLUDE_DIRS="$DEPS/include" -DBoost_LIBRARY_DIRS="$HFS/dsolib" \
  -DBoost_LIBRARIES="$HFS/dsolib/libhboost_thread.so;$HFS/dsolib/libhboost_system.so" \
  -DUSE_PYTHON=OFF -DUSE_QT=OFF -DUSE_PARTIO=OFF -DUSE_CCACHE=OFF \
  -DOSL_BUILD_TESTS=OFF -DOSL_BUILD_PLUGINS=OFF -DOSL_BUILD_SHADERS=ON -DINSTALL_DOCS=OFF \
  -DOSL_SHADER_INSTALL_DIR="$PREFIX/share/OSL/shaders" \
  -DSTOP_ON_WARNING=OFF
nice -n 19 ionice -c3 ninja -C "$BLD" -j"$JOBS" install
cp "$DEPS/lib/libtinfo.a" "$PREFIX/lib/"
echo "OSL installed in $PREFIX"
