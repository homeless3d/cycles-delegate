#!/usr/bin/env bash
# Configure Cycles (third_party) against a Houdini install using the shim.
# Usage: configure_cycles.sh <HFS> <build_dir> [cmake args...]
# CUDA device code is on unless CYCLES_GPU=off; it needs no toolkit, CUDA is loaded with cuew. OptiX is opt-in, CYCLES_OPTIX=on, because
# it compiles NVIDIA's SDK headers into the plugin (see docs/licensing.md); they are fetched by tools/fetch_optix_headers.sh and the
# runtime comes from the driver. The kernels are built by tools/build_gpu_kernels.sh.
set -euo pipefail
HFS=${1:?HFS}; BLD=${2:?build dir}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SHIM=$ROOT/build/shim-$(basename "$HFS")
[ -d "$SHIM" ] || "$ROOT/tools/make_houdini_shim.sh" "$HFS" "$SHIM"
[ -e "$SHIM/lib/libopenvdb.so" ] || ln -sf "$HFS/dsolib/libopenvdb_sesi.so" "$SHIM/lib/libopenvdb.so"
"$ROOT/tools/patch_cycles.sh"
GPU=(-DWITH_CYCLES_DEVICE_CUDA=OFF -DWITH_CYCLES_DEVICE_OPTIX=OFF)
if [ "${CYCLES_GPU:-on}" != off ]; then
  GPU=(-DWITH_CYCLES_DEVICE_CUDA=ON -DWITH_CYCLES_DEVICE_OPTIX=OFF)
  if [ "${CYCLES_OPTIX:-off}" = on ]; then
    OPTIX=${OPTIX_ROOT_DIR:-$ROOT/third_party/optix-dev-8.0.0}
    [ -f "$OPTIX/include/optix.h" ] || "$ROOT/tools/fetch_optix_headers.sh" "$OPTIX"
    GPU=(-DWITH_CYCLES_DEVICE_CUDA=ON -DWITH_CYCLES_DEVICE_OPTIX=ON -DOPTIX_ROOT_DIR="$OPTIX")
  fi
fi
# OSL (docs/osl.md) is built by tools/build_osl.sh if it is not there yet; CYCLES_OSL=off gives the core without it.
OSL=(-DWITH_CYCLES_OSL=OFF)
if [ "${CYCLES_OSL:-on}" = on ]; then
  TAG=$(basename "$HFS" .0)
  OSL_DIR=$ROOT/third_party/osl-1.13.12-$TAG
  [ -f "$OSL_DIR/lib/liboslexec.a" ] || "$ROOT/tools/build_osl.sh" "$HFS"
  OSL=(-DWITH_CYCLES_OSL=ON -DOSL_ROOT_DIR="$OSL_DIR" -DOSL_COMPILER="$OSL_DIR/bin/oslc")
  export LD_LIBRARY_PATH=$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}  # oslc links Houdini's OIIO
fi
# Host code flags (docs/building.md "Compiler flags"): x86-64-v3 (AVX2, BMI2, FMA: any x86 CPU since 2013) with the scheduling tuned
# for the build machine, so RPMs built here still run elsewhere. HOU_CYCLES_CPU_FLAGS="-O3 -march=native" for this machine only.
CPU_FLAGS=${HOU_CYCLES_CPU_FLAGS:--O3 -march=x86-64-v3 -mtune=native}
cmake -S "$ROOT/third_party/cycles-v4.4.0" -B "$BLD" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release "-DCMAKE_CXX_FLAGS_RELEASE=$CPU_FLAGS -DNDEBUG" "-DCMAKE_C_FLAGS_RELEASE=$CPU_FLAGS -DNDEBUG" \
  -DHOUDINI_ROOT="$HFS" \
  -DWITH_LIBS_PRECOMPILED=OFF \
  -DWITH_CYCLES_HYDRA_RENDER_DELEGATE=OFF -DWITH_CYCLES_USD=ON \
  -DWITH_CYCLES_STANDALONE=OFF -DWITH_CYCLES_STANDALONE_GUI=OFF \
  -DWITH_CYCLES_BLENDER=OFF \
  "${OSL[@]}" -DWITH_CYCLES_ALEMBIC=OFF -DWITH_CYCLES_PUGIXML=OFF \
  -DWITH_CYCLES_PATH_GUIDING=OFF -DWITH_CYCLES_NANOVDB=OFF \
  "${GPU[@]}" \
  -DWITH_CYCLES_DEVICE_HIP=OFF -DWITH_CYCLES_DEVICE_ONEAPI=OFF \
  -DWITH_CYCLES_CUDA_BINARIES=OFF -DWITH_CYCLES_HIP_BINARIES=OFF \
  -DCMAKE_PREFIX_PATH="$SHIM" \
  -DOPENIMAGEIO_ROOT_DIR="$SHIM" -DOPENEXR_ROOT_DIR="$SHIM" -DIMATH_ROOT_DIR="$SHIM" \
  -DEMBREE_ROOT_DIR="$SHIM" -DOPENIMAGEDENOISE_ROOT_DIR="$SHIM" \
  -DJPEG_ROOT="$SHIM" -DTIFF_ROOT="$SHIM" -DPNG_ROOT="$SHIM" \
  -DOPENJPEG_INCLUDE_DIR="$SHIM/include" -DOPENJPEG_LIBRARY="$SHIM/lib/libz.so" `# required by cmake only; unused in Cycles sources` \
  "${@:3}"
