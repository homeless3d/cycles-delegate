#!/usr/bin/env bash
# Builds the Cycles GPU kernels (CUDA cubins, OptiX PTX) into one directory shared by the Houdini 21 and 22 builds: they
# are compiled for the GPU from Cycles' sources alone, so they do not depend on the Houdini version.
# Usage: build_gpu_kernels.sh <HFS>   Result: build/cycles-kernels/src/kernel/*.zst
# CYCLES_OPTIX=on also builds the OptiX kernels (see configure_cycles.sh).
# Environment: CUDA_TOOLKIT (default /usr/local/cuda-13.5), CUDA_HOST_COMPILER (default g++-15 when it exists),
#              CYCLES_CUDA_ARCHS (default "sm_75;sm_86;sm_89;sm_120;compute_75": RTX 20, 30, 40 and 50, PTX for cards newer than these), JOBS (default 2: each nvcc takes several GB)
set -euo pipefail
HFS=${1:?HFS}; ROOT=$(cd "$(dirname "$0")/.." && pwd)
BLD=$ROOT/build/cycles-kernels
TOOLKIT=${CUDA_TOOLKIT:-/usr/local/cuda-13.5}
HOSTCC=${CUDA_HOST_COMPILER:-$(command -v g++-15 || command -v g++)}
ARCHS=${CYCLES_CUDA_ARCHS:-sm_75;sm_86;sm_89;sm_120;compute_75}
PATH=$TOOLKIT/bin:$PATH "$ROOT/tools/configure_cycles.sh" "$HFS" "$BLD" \
  -DWITH_CYCLES_CUDA_BINARIES=ON "-DCYCLES_CUDA_BINARIES_ARCH=$ARCHS" \
  -DCUDA_TOOLKIT_ROOT="$TOOLKIT" -DCUDA_TOOLKIT_ROOT_DIR="$TOOLKIT" -DCUDA_HOST_COMPILER="$HOSTCC" \
  -DCUDA_NVCC_EXECUTABLE="$TOOLKIT/bin/nvcc"
targets=(cycles_kernel_cuda)
[ "${CYCLES_OPTIX:-off}" = on ] || rm -f "$BLD"/src/kernel/kernel_optix*  # left over from a build with it
[ "$(ninja -C "$BLD" -t targets all | grep -c 'cycles_kernel_optix: phony')" = 0 ] || targets+=(cycles_kernel_optix)
PATH=$TOOLKIT/bin:$PATH nice -n 19 ionice -c3 ninja -C "$BLD" -j"${JOBS:-2}" "${targets[@]}"
# What they were built with, for the RPM and for docs/gpu.md
{ "$TOOLKIT/bin/nvcc" --version | grep -m1 'release'; "$HOSTCC" --version | head -1;
  [ "${CYCLES_OPTIX:-off}" != on ] || grep -m1 'define OPTIX_VERSION' "${OPTIX_ROOT_DIR:-$ROOT/third_party/optix-dev-8.0.0}/include/optix.h"
  echo "architectures: $ARCHS"
  } > "$BLD/src/kernel/BUILD_INFO.txt"
ls -l "$BLD"/src/kernel/*.zst
