#!/usr/bin/env bash
# Builds a binary RPM from an install tree. Usage: tools/make_rpm.sh <HFS major: 21|22>
# Needs install/hfs<N> (tools/build.sh /opt/hfs<N>.0). The RPM lands in dist/.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); N=${1:?Houdini major version, 21 or 22}
VERSION=${PKG_VERSION:-$(tr -d "[:space:]" < "$ROOT/VERSION")}  # VERSION file is the single source
TREE=$ROOT/install/hfs$N
[ -f "$TREE/houdini/dso/usd_plugins/hdHouCycles.so" ] || { echo "build first: tools/build.sh /opt/hfs$N.0"; exit 1; }
# OptiX compiles NVIDIA's SDK headers into the plugin: a package with it is an explicit choice (docs/licensing.md)
BACKENDS=CUDA
if grep -qs '^WITH_CYCLES_DEVICE_OPTIX:BOOL=ON' "$ROOT/build/cycles-hfs$N/CMakeCache.txt" || ls "$TREE"/houdini/dso/usd_plugins/hdHouCycles/cycles/lib/kernel_optix* >/dev/null 2>&1; then
  if [ "${RPM_OPTIX:-off}" != on ]; then
    echo "make_rpm: this build has OptiX. Rebuild without CYCLES_OPTIX=on for the default CUDA-only package, or set RPM_OPTIX=on to package it (read docs/licensing.md first)" >&2
    exit 1
  fi
  BACKENDS="CUDA, OptiX"
fi
TOP=$(mktemp -d); trap 'rm -rf "$TOP"' EXIT
mkdir -p "$TOP"/{BUILD,RPMS,SOURCES,SPECS,SRPMS,BUILDROOT} "$ROOT/dist"
rpmbuild -bb "$ROOT/packaging/hou-cycles-delegate.spec" --define "_topdir $TOP" \
  --define "hver $N" --define "hfs_dir /opt/hfs$N.0" --define "src_tree $TREE" \
  --define "pkg_version $VERSION" --define "gpu_backends $BACKENDS" --define "repo_dir $ROOT"
cp "$TOP"/RPMS/x86_64/*.rpm "$ROOT/dist/"
ls -l "$ROOT"/dist/*houdini$N*.rpm
